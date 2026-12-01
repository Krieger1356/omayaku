"""Persistent configuration for OmaYaku (~/.config/omayaku/config.json)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

VALID_BACKENDS = ("google", "lingva", "deepl", "ollama", "libretranslate")

BACKEND_LABELS = {
    "google": "Google Translate (Free)",
    "lingva": "Lingva (Privacy Proxy)",
    "deepl": "DeepL API",
    "ollama": "Ollama (Local LLM)",
    "libretranslate": "LibreTranslate (Local)",
}

BACKEND_SHORT_LABELS = {
    "google": "Google",
    "lingva": "Lingva",
    "deepl": "DeepL",
    "ollama": "Ollama",
    "libretranslate": "LibreTranslate",
}


def get_config_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "omayaku"


def get_config_path() -> Path:
    return get_config_dir() / "config.json"


@dataclass
class Config:
    backend: str = "google"
    deepl_api_key: str = ""
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    libretranslate_url: str = "http://localhost:5000"
    libretranslate_api_key: str = ""
    lingva_url: str = "https://lingva.ml"
    auto_translate: bool = True
    debounce_ms: int = 450
    theme_override: str = ""
    window_width: int = 780
    window_height: int = 580

    @classmethod
    def load(cls, path: Path | None = None) -> Config:
        cfg_path = path or get_config_path()
        data: dict[str, Any] = {}
        if cfg_path.exists():
            try:
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}

        defaults = asdict(cls())
        merged = {k: data.get(k, v) for k, v in defaults.items()}

        # Environment overrides
        if os.environ.get("OMAYAKU_BACKEND") in VALID_BACKENDS:
            merged["backend"] = os.environ["OMAYAKU_BACKEND"]
        if not merged["deepl_api_key"] and os.environ.get("DEEPL_API_KEY"):
            merged["deepl_api_key"] = os.environ["DEEPL_API_KEY"]
        if os.environ.get("OLLAMA_HOST"):
            host = os.environ["OLLAMA_HOST"]
            if not host.startswith(("http://", "https://")):
                host = f"http://{host}"
            merged["ollama_url"] = host
        if os.environ.get("LIBRETRANSLATE_URL"):
            merged["libretranslate_url"] = os.environ["LIBRETRANSLATE_URL"]

        if merged["backend"] not in VALID_BACKENDS:
            merged["backend"] = "google"

        return cls(**merged)

    def save(self, path: Path | None = None) -> Path:
        cfg_path = path or get_config_path()
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        try:
            os.chmod(cfg_path, 0o600)
        except OSError:
            pass
        return cfg_path

    def to_dict(self, mask_secrets: bool = False) -> dict[str, Any]:
        d = asdict(self)
        if mask_secrets:
            if d["deepl_api_key"]:
                d["deepl_api_key_set"] = True
                d["deepl_api_key"] = "••••" + d["deepl_api_key"][-4:] if len(d["deepl_api_key"]) > 4 else "••••"
            else:
                d["deepl_api_key_set"] = False
            if d["libretranslate_api_key"]:
                d["libretranslate_api_key"] = "••••"
        return d

    def set_field(self, key: str, value: Any) -> None:
        if not hasattr(self, key):
            raise KeyError(f"Unknown config key: {key}")
        current = getattr(self, key)
        if isinstance(current, bool):
            if isinstance(value, str):
                value = value.strip().lower() in ("1", "true", "yes", "on")
            else:
                value = bool(value)
        elif isinstance(current, int):
            value = int(value)
        else:
            value = str(value)

        if key == "backend" and value not in VALID_BACKENDS:
            raise ValueError(f"Invalid backend '{value}'. Choose from: {', '.join(VALID_BACKENDS)}")
        setattr(self, key, value)
