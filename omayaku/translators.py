"""Multi-backend English <-> Japanese text translation engine.

Supported backends:
  - google: Free unofficial Google Translate endpoint (default, zero-config, auto-falls back to Lingva)
  - lingva: Privacy-friendly Lingva Translate proxy
  - deepl: Official DeepL API (Free & Pro, auto-detected by ':fx' key suffix)
  - ollama: Local LLM via Ollama HTTP API (100% offline)
  - libretranslate: Local or self-hosted LibreTranslate API (100% offline capable)
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Any

from .config import Config
from .kanji import KanjiDictionary
from .language import contains_japanese, resolve_direction

USER_AGENT = "OmaYaku/0.1 (+https://omarchy.org)"
DEFAULT_TIMEOUT = 12
LINGVA_MIRRORS = (
    "https://lingva.ml",
    "https://lingva.lunar.icu",
    "https://translate.plausibility.cloud",
)


class TranslationError(RuntimeError):
    """Raised when a translation backend cannot complete the request."""


@dataclass
class TranslationResult:
    source_text: str
    translated_text: str
    source_lang: str
    target_lang: str
    backend: str
    elapsed_ms: int
    japanese_text: str = ""
    kanji: list[dict[str, Any]] = field(default_factory=list)
    tokens: list[dict[str, Any]] = field(default_factory=list)
    fallback_used: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    form_data: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> Any:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json; charset=utf-8")
    elif form_data is not None:
        data = urllib.parse.urlencode(form_data).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded; charset=utf-8")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace").strip()[:200]
        except OSError:
            pass
        raise TranslationError(f"HTTP {exc.code}: {body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise TranslationError(f"Network error: {exc.reason}") from exc
    except (TimeoutError, json.JSONDecodeError) as exc:
        raise TranslationError(f"Backend error: {exc}") from exc


def translate_google(text: str, source: str, target: str) -> str:
    params = urllib.parse.urlencode(
        {
            "client": "gtx",
            "sl": source,
            "tl": target,
            "dt": "t",
            "q": text,
        }
    )
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    data = _http_json(url)
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise TranslationError("Unexpected Google Translate response format")
    parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]]
    result = "".join(parts).strip()
    if not result:
        raise TranslationError("Google Translate returned an empty translation")
    return result


def translate_lingva(text: str, source: str, target: str, base_url: str = "") -> str:
    mirrors: list[str] = []
    if base_url:
        mirrors.append(base_url.rstrip("/"))
    for m in LINGVA_MIRRORS:
        if m not in mirrors:
            mirrors.append(m)

    encoded = urllib.parse.quote(text, safe="")
    last_err: Exception | None = None
    for mirror in mirrors:
        url = f"{mirror}/api/v1/{source}/{target}/{encoded}"
        try:
            data = _http_json(url, timeout=8)
            translated = data.get("translation", "").strip() if isinstance(data, dict) else ""
            if translated:
                return translated
        except TranslationError as exc:
            last_err = exc
    raise TranslationError(f"Lingva failed on all instances ({last_err})")


def translate_deepl(text: str, source: str, target: str, api_key: str) -> str:
    key = api_key.strip()
    if not key:
        raise TranslationError(
            "DeepL API key is not configured. Open Settings or set DEEPL_API_KEY."
        )
    host = "https://api-free.deepl.com" if key.endswith(":fx") else "https://api.deepl.com"
    url = f"{host}/v2/translate"
    payload = {
        "text": [text],
        "source_lang": source.upper(),
        "target_lang": "EN-US" if target == "en" else "JA",
    }
    data = _http_json(
        url,
        method="POST",
        payload=payload,
        headers={"Authorization": f"DeepL-Auth-Key {key}"},
    )
    translations = data.get("translations") if isinstance(data, dict) else None
    if not translations or not isinstance(translations, list):
        raise TranslationError("Unexpected DeepL response format")
    return str(translations[0].get("text", "")).strip()


def translate_ollama(
    text: str,
    source: str,
    target: str,
    *,
    base_url: str = "http://localhost:11434",
    model: str = "qwen2.5:7b",
) -> str:
    src_name = "Japanese" if source == "ja" else "English"
    tgt_name = "English" if target == "en" else "Japanese"
    system_prompt = (
        f"You are a precise, natural {src_name}-to-{tgt_name} translator. "
        f"Translate the user's text into natural {tgt_name}. "
        "Output ONLY the translation itself with no explanations, notes, romaji, or quotation marks."
    )
    url = f"{base_url.rstrip('/')}/api/chat"
    payload = {
        "model": model,
        "stream": False,
        "options": {"temperature": 0.1},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
    }
    data = _http_json(url, method="POST", payload=payload, timeout=45)
    msg = data.get("message", {}) if isinstance(data, dict) else {}
    content = str(msg.get("content", "")).strip()
    if not content:
        raise TranslationError(f"Ollama ({model}) returned an empty response")
    return content


def translate_libretranslate(
    text: str,
    source: str,
    target: str,
    *,
    base_url: str = "http://localhost:5000",
    api_key: str = "",
) -> str:
    url = f"{base_url.rstrip('/')}/translate"
    payload: dict[str, Any] = {
        "q": text,
        "source": source,
        "target": target,
        "format": "text",
    }
    if api_key.strip():
        payload["api_key"] = api_key.strip()
    data = _http_json(url, method="POST", payload=payload, timeout=20)
    translated = str(data.get("translatedText", "")).strip() if isinstance(data, dict) else ""
    if not translated:
        raise TranslationError("LibreTranslate returned an empty response")
    return translated


class TranslationService:
    """High-level EN <-> JA translator with integrated offline KANJIDIC2 analysis."""

    def __init__(
        self,
        config: Config | None = None,
        kanji_dict: KanjiDictionary | None = None,
    ) -> None:
        self.config = config or Config.load()
        self.kanji_dict = kanji_dict or KanjiDictionary()

    def translate(
        self,
        text: str,
        *,
        source: str = "auto",
        target: str = "auto",
        backend: str | None = None,
    ) -> TranslationResult:
        cleaned = text.strip()
        src, tgt = resolve_direction(cleaned, source, target)
        active_backend = (backend or self.config.backend or "google").lower()

        if not cleaned:
            return TranslationResult(
                source_text="",
                translated_text="",
                source_lang=src,
                target_lang=tgt,
                backend=active_backend,
                elapsed_ms=0,
            )

        t0 = time.monotonic()
        fallback_used = ""

        if active_backend == "google":
            try:
                translated = translate_google(cleaned, src, tgt)
            except TranslationError as google_err:
                try:
                    translated = translate_lingva(cleaned, src, tgt, self.config.lingva_url)
                    fallback_used = "lingva"
                except TranslationError:
                    raise google_err
        elif active_backend == "lingva":
            translated = translate_lingva(cleaned, src, tgt, self.config.lingva_url)
        elif active_backend == "deepl":
            translated = translate_deepl(cleaned, src, tgt, self.config.deepl_api_key)
        elif active_backend == "ollama":
            translated = translate_ollama(
                cleaned,
                src,
                tgt,
                base_url=self.config.ollama_url,
                model=self.config.ollama_model,
            )
        elif active_backend == "libretranslate":
            translated = translate_libretranslate(
                cleaned,
                src,
                tgt,
                base_url=self.config.libretranslate_url,
                api_key=self.config.libretranslate_api_key,
            )
        else:
            raise TranslationError(f"Unsupported translation backend: {active_backend}")

        elapsed_ms = int((time.monotonic() - t0) * 1000)

        # Determine which side contains Japanese for kanji breakdown & inline clicking
        if tgt == "ja":
            jp_text = translated
        elif src == "ja":
            jp_text = cleaned
        elif contains_japanese(translated):
            jp_text = translated
        elif contains_japanese(cleaned):
            jp_text = cleaned
        else:
            jp_text = ""

        kanji_entries = [e.to_dict() for e in self.kanji_dict.extract_kanji(jp_text)] if jp_text else []
        tokens = self.kanji_dict.tokenize_text(jp_text) if jp_text else []

        return TranslationResult(
            source_text=cleaned,
            translated_text=translated,
            source_lang=src,
            target_lang=tgt,
            backend=active_backend,
            elapsed_ms=elapsed_ms,
            japanese_text=jp_text,
            kanji=kanji_entries,
            tokens=tokens,
            fallback_used=fallback_used,
        )
