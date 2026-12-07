"""Multi-backend English <-> Japanese text translation engine.

Supported backends:
  - google: Free unofficial Google Translate endpoint (default, zero-config, auto-falls back to Lingva)
  - lingva: Privacy-friendly Lingva Translate proxy
  - deepl: Official DeepL API (Free & Pro, auto-detected by ':fx' key suffix)
  - ollama: Local LLM via Ollama HTTP API (100% offline)
  - libretranslate: Local or self-hosted LibreTranslate API (100% offline capable)
"""

from __future__ import annotations

import http.client
import io
import json
import selectors
import socket
import ssl
import threading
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
DEFAULT_TIMEOUT = 12.0
DEFAULT_TOTAL_TIMEOUT = 18.0
LINGVA_MIRROR_TIMEOUT = 8.0
LINGVA_TOTAL_TIMEOUT = 15.0
OLLAMA_TIMEOUT = 45.0
LIBRETRANSLATE_TIMEOUT = 20.0
MAX_RESPONSE_BYTES = 1024 * 1024  # 1 MiB strict cap on translation JSON responses
MAX_HEADER_BYTES = 64 * 1024  # 64 KiB strict cap on status line + response headers
MAX_ERROR_BYTES = 4096  # 4 KiB strict cap on HTTP error body snippets
READ_CHUNK_SIZE = 16384  # 16 KiB per read iteration
MAX_REDIRECTS = 5
MAX_CONTINUE_RESPONSES = 5
MAX_CONCURRENT_DNS_LOOKUPS = 8
ERROR_BODY_EXTRA_TIMEOUT = 2.0
_DNS_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_DNS_LOOKUPS)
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


def _validate_http_url(url: str) -> None:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise TranslationError(f"Unsupported or invalid endpoint URL scheme: {parsed.scheme or '<empty>'}")


def _remaining_timeout(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("overall request deadline exceeded")
    return remaining


def _wait_socket(sock: socket.socket, *, want_write: bool, deadline: float) -> None:
    """Wait until sock is readable/writable, strictly bounded by wall-clock deadline."""
    remaining = _remaining_timeout(deadline)
    event = selectors.EVENT_WRITE if want_write else selectors.EVENT_READ
    with selectors.DefaultSelector() as sel:
        sel.register(sock, event)
        if not sel.select(timeout=remaining):
            raise TimeoutError("overall request deadline exceeded")


def _resolve_address_with_deadline(
    host: str,
    port: int,
    deadline: float,
) -> list[Any]:
    """Resolve host:port via getaddrinfo while enforcing a wall-clock deadline.

    Runs the blocking C resolver in a bounded daemon thread so a stalled DNS
    server cannot hold a request past its deadline or block CLI exit.
    """
    remaining = _remaining_timeout(deadline)
    if not _DNS_SEMAPHORE.acquire(timeout=remaining):
        raise TimeoutError("overall request deadline exceeded")

    done = threading.Event()
    result: list[Any] = []
    error: list[BaseException] = []

    def _worker() -> None:
        try:
            result.extend(socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM))
        except BaseException as exc:
            error.append(exc)
        finally:
            _DNS_SEMAPHORE.release()
            done.set()

    try:
        thread = threading.Thread(target=_worker, name="omayaku-dns", daemon=True)
        thread.start()
    except BaseException:
        _DNS_SEMAPHORE.release()
        raise

    remaining = _remaining_timeout(deadline)
    if not done.wait(timeout=remaining):
        raise TimeoutError("overall request deadline exceeded")

    if error:
        raise error[0]
    return result


def _create_deadline_connection(
    address: tuple[str, int],
    deadline: float,
    source_address: tuple[str, int] | None = None,
) -> socket.socket:
    """Connect to host:port while sharing one monotonic deadline across DNS and all resolved IPs."""
    host, port = address
    _remaining_timeout(deadline)
    err: OSError | None = None
    for res in _resolve_address_with_deadline(host, port, deadline):
        af, socktype, proto, _canonname, sa = res
        sock: socket.socket | None = None
        try:
            remaining = _remaining_timeout(deadline)
            sock = socket.socket(af, socktype, proto)
            sock.settimeout(remaining)
            if source_address:
                sock.bind(source_address)
            sock.connect(sa)
            err = None
            return sock
        except OSError as exc:
            err = exc
            if sock is not None:
                sock.close()
            if isinstance(exc, (TimeoutError, socket.timeout)) or time.monotonic() >= deadline:
                raise TimeoutError("overall request deadline exceeded") from exc
    if err is not None:
        raise err
    raise OSError("getaddrinfo returns an empty list")


def _do_tls_handshake_with_deadline(sock: ssl.SSLSocket, deadline: float) -> None:
    """Perform a TLS handshake strictly bounded by one wall-clock deadline."""
    sock.setblocking(False)
    while True:
        _remaining_timeout(deadline)
        try:
            sock.do_handshake()
            return
        except ssl.SSLWantReadError:
            _wait_socket(sock, want_write=False, deadline=deadline)
        except ssl.SSLWantWriteError:
            _wait_socket(sock, want_write=True, deadline=deadline)
        except BlockingIOError:
            _wait_socket(sock, want_write=False, deadline=deadline)


def _send_all_with_deadline(sock: socket.socket, data: bytes | bytearray | memoryview, deadline: float) -> None:
    """Send all bytes in data while strictly enforcing one wall-clock deadline."""
    view = memoryview(data)
    if view.ndim != 1 or view.format != "B":
        view = view.cast("B")
    total = len(view)
    sent = 0
    sock.setblocking(False)
    while sent < total:
        _remaining_timeout(deadline)
        try:
            n = sock.send(view[sent:])
            if n == 0:
                raise ConnectionResetError("socket connection broken during send")
            sent += n
        except ssl.SSLWantReadError:
            _wait_socket(sock, want_write=False, deadline=deadline)
        except ssl.SSLWantWriteError:
            _wait_socket(sock, want_write=True, deadline=deadline)
        except BlockingIOError:
            _wait_socket(sock, want_write=True, deadline=deadline)


class _DeadlineRawStream(io.RawIOBase):
    """Raw socket reader enforcing one monotonic wall-clock deadline on every read.

    Holds a SocketIO reference via ``sock.makefile('rb', buffering=0)`` so CPython's
    socket ``_io_refs`` reference counting stays exact when urllib closes ``h.sock``.
    """

    def __init__(self, sock: socket.socket, *, deadline: float) -> None:
        super().__init__()
        self._raw = sock.makefile("rb", buffering=0)
        self._sock = sock
        self._deadline = deadline

    def readable(self) -> bool:
        return True

    def set_deadline(self, deadline: float) -> None:
        self._deadline = min(self._deadline, deadline)

    def readinto(self, b: bytearray | memoryview) -> int:
        if self.closed:
            raise ValueError("I/O operation on closed file")
        self._sock.setblocking(False)
        while True:
            _remaining_timeout(self._deadline)
            try:
                return self._sock.recv_into(b)
            except ssl.SSLWantReadError:
                _wait_socket(self._sock, want_write=False, deadline=self._deadline)
            except ssl.SSLWantWriteError:
                _wait_socket(self._sock, want_write=True, deadline=self._deadline)
            except BlockingIOError:
                _wait_socket(self._sock, want_write=False, deadline=self._deadline)
            except (TimeoutError, socket.timeout) as exc:
                raise TimeoutError("overall request deadline exceeded") from exc

    def close(self) -> None:
        if not self.closed:
            try:
                self._raw.close()
            finally:
                super().close()


class _DeadlineBufferedReader(io.BufferedReader):
    """BufferedReader that enforces a strict byte cap while reading HTTP headers."""

    def __init__(self, raw: _DeadlineRawStream, *, max_header_bytes: int) -> None:
        super().__init__(raw)
        self._header_limit_active = False
        self._header_bytes_read = 0
        self._max_header_bytes = max_header_bytes

    def readline(self, size: int | None = -1) -> bytes:
        line = super().readline(size)
        if self._header_limit_active:
            self._header_bytes_read += len(line)
            if self._header_bytes_read > self._max_header_bytes:
                raise TranslationError(
                    f"Response headers exceeded maximum size of {self._max_header_bytes} bytes"
                )
        return line


class _DeadlineHTTPResponse(http.client.HTTPResponse):
    """HTTPResponse whose status, headers, 1xx responses, and body obey one deadline."""

    def __init__(
        self,
        sock: socket.socket,
        debuglevel: int = 0,
        method: str | None = None,
        url: str | None = None,
        *,
        deadline: float,
        max_header_bytes: int = MAX_HEADER_BYTES,
    ) -> None:
        super().__init__(sock, debuglevel=debuglevel, method=method, url=url)
        old_fp = self.fp
        raw = _DeadlineRawStream(sock, deadline=deadline)
        self._deadline = deadline
        self._deadline_raw = raw
        self._continue_count = 0
        self.fp = _DeadlineBufferedReader(raw, max_header_bytes=max_header_bytes)
        if old_fp is not None:
            old_fp.close()

    def _read_status(self):
        version, status, reason = super()._read_status()
        if status == http.client.CONTINUE:
            self._continue_count += 1
            if self._continue_count > MAX_CONTINUE_RESPONSES:
                raise TranslationError("Too many 100 Continue responses")
        return version, status, reason

    def begin(self) -> None:
        fp = self.fp
        if isinstance(fp, _DeadlineBufferedReader):
            fp._header_limit_active = True
        try:
            super().begin()
        finally:
            if isinstance(fp, _DeadlineBufferedReader):
                fp._header_limit_active = False


class _DeadlineConnectionMixin:
    """Shared connect/send/response deadline enforcement for HTTP and HTTPS connections."""

    _deadline: float
    host: str
    port: int
    source_address: tuple[str, int] | None
    sock: Any
    auto_open: int
    blocksize: int
    _tunnel_host: str | None

    def _make_response(self, sock: socket.socket, *args: Any, **kwargs: Any) -> _DeadlineHTTPResponse:
        return _DeadlineHTTPResponse(sock, *args, deadline=self._deadline, **kwargs)

    def _connect_tcp(self) -> None:
        self.sock = _create_deadline_connection(
            (self.host, self.port),
            self._deadline,
            self.source_address,
        )
        try:
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        if self._tunnel_host:
            self._tunnel()

    def send(self, data: Any) -> None:
        if self.sock is None:
            if self.auto_open:
                self.connect()
            else:
                raise http.client.NotConnected()

        if hasattr(data, "read"):
            encode = self._is_textIO(data)
            while datablock := data.read(self.blocksize):
                if encode:
                    datablock = datablock.encode("iso-8859-1")
                _send_all_with_deadline(self.sock, datablock, self._deadline)
            return

        if isinstance(data, (bytes, bytearray, memoryview)):
            _send_all_with_deadline(self.sock, data, self._deadline)
            return

        if hasattr(data, "__iter__"):
            for part in data:
                _send_all_with_deadline(self.sock, part, self._deadline)
            return

        raise TypeError(f"data should be a bytes-like object or an iterable, got {type(data)!r}")


class _DeadlineHTTPConnection(_DeadlineConnectionMixin, http.client.HTTPConnection):
    def __init__(self, *args: Any, deadline: float, **kwargs: Any) -> None:
        self._deadline = deadline
        super().__init__(*args, **kwargs)
        self.response_class = self._make_response

    def connect(self) -> None:
        self._connect_tcp()


class _DeadlineHTTPSConnection(_DeadlineConnectionMixin, http.client.HTTPSConnection):
    def __init__(self, *args: Any, deadline: float, **kwargs: Any) -> None:
        self._deadline = deadline
        super().__init__(*args, **kwargs)
        self.response_class = self._make_response

    def connect(self) -> None:
        self._connect_tcp()
        server_hostname = self._tunnel_host if self._tunnel_host else self.host
        ssl_sock = self._context.wrap_socket(
            self.sock,
            server_hostname=server_hostname,
            do_handshake_on_connect=False,
        )
        self.sock = ssl_sock
        _do_tls_handshake_with_deadline(ssl_sock, self._deadline)


class _DeadlineHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, deadline: float) -> None:
        super().__init__()
        self._deadline = deadline

    def http_open(self, req: urllib.request.Request):
        req.timeout = _remaining_timeout(self._deadline)
        return self.do_open(
            lambda host, **kw: _DeadlineHTTPConnection(host, deadline=self._deadline, **kw),
            req,
        )


class _DeadlineHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, deadline: float, context: ssl.SSLContext | None = None) -> None:
        super().__init__(context=context)
        self._deadline = deadline

    def https_open(self, req: urllib.request.Request):
        req.timeout = _remaining_timeout(self._deadline)
        return self.do_open(
            lambda host, **kw: _DeadlineHTTPSConnection(host, deadline=self._deadline, **kw),
            req,
            context=self._context,
        )


def _extract_socket(stream: Any) -> Any:
    """Return the underlying socket for an HTTPResponse / HTTPError if accessible."""
    obj = stream
    for _ in range(5):
        if obj is None:
            return None
        sock = getattr(obj, "_sock", None)
        if sock is not None and hasattr(sock, "settimeout"):
            return sock
        if hasattr(obj, "settimeout"):
            return obj
        nxt = getattr(obj, "raw", None)
        if nxt is None:
            nxt = getattr(obj, "fp", None)
        obj = nxt
    return None


def _tighten_stream_deadline(stream: Any, deadline: float) -> None:
    """Propagate a tighter deadline to any underlying _DeadlineRawStream."""
    obj = stream
    for _ in range(5):
        if obj is None:
            return
        raw = getattr(obj, "_deadline_raw", None)
        if isinstance(raw, _DeadlineRawStream):
            raw.set_deadline(deadline)
            return
        if isinstance(obj, _DeadlineRawStream):
            obj.set_deadline(deadline)
            return
        nxt = getattr(obj, "fp", None)
        if nxt is None:
            nxt = getattr(obj, "raw", None)
        obj = nxt


def _read_bounded(
    stream: Any,
    *,
    max_bytes: int,
    deadline: float,
    raise_on_limit: bool = True,
) -> bytes:
    """Read from an HTTP response/error stream with a strict byte cap and wall-clock deadline.

    Uses ``read1`` when available so each iteration performs at most one underlying
    socket receive, preventing a slow-drip server from bypassing the overall deadline.
    """
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")

    if raise_on_limit:
        headers = getattr(stream, "headers", None)
        raw_cl = headers.get("Content-Length") if headers is not None else None
        if raw_cl is not None:
            try:
                declared_len = int(str(raw_cl).strip())
            except ValueError:
                declared_len = -1
            if declared_len > max_bytes:
                raise TranslationError(
                    f"Response too large ({declared_len} bytes exceeds {max_bytes}-byte limit)"
                )

    _tighten_stream_deadline(stream, deadline)
    sock = _extract_socket(stream)
    reader = getattr(stream, "read1", None)
    if not callable(reader):
        reader = stream.read

    buf = bytearray()
    while True:
        remaining_time = deadline - time.monotonic()
        if remaining_time <= 0:
            if raise_on_limit:
                raise TranslationError("Request timed out (overall deadline exceeded)")
            break

        if sock is not None and getattr(stream, "_deadline_raw", None) is None:
            try:
                sock.settimeout(remaining_time)
            except OSError:
                pass

        remaining_bytes = max_bytes - len(buf)
        to_read = min(READ_CHUNK_SIZE, remaining_bytes + (1 if raise_on_limit else 0))
        if to_read <= 0:
            break

        try:
            chunk = reader(to_read)
        except (TimeoutError, socket.timeout) as exc:
            if raise_on_limit:
                raise TranslationError("Request timed out (overall deadline exceeded)") from exc
            break

        if not chunk:
            break

        buf.extend(chunk)
        if len(buf) > max_bytes:
            if raise_on_limit:
                raise TranslationError(f"Response exceeded maximum size of {max_bytes} bytes")
            del buf[max_bytes:]
            break

    return bytes(buf)


class _DeadlineRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler that enforces HTTP(S) schemes, total redirect count, and one deadline.

    Also avoids stdlib ``HTTPRedirectHandler``'s unbounded ``fp.read()`` on redirect bodies.
    """

    max_redirections = MAX_REDIRECTS

    def __init__(self, deadline: float) -> None:
        super().__init__()
        self._deadline = deadline

    def http_error_302(self, req, fp, code, msg, headers):
        if "location" in headers:
            newurl = headers["location"]
        elif "uri" in headers:
            newurl = headers["uri"]
        else:
            return None

        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            try:
                fp.close()
            except OSError:
                pass
            raise TimeoutError("overall request deadline exceeded during redirect")

        newurl = urllib.parse.urljoin(req.full_url, newurl)
        try:
            _validate_http_url(newurl)
        except TranslationError:
            try:
                fp.close()
            except OSError:
                pass
            raise

        new = self.redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None

        total_hops = getattr(req, "_omayaku_redirect_count", 0) + 1
        new._omayaku_redirect_count = total_hops  # type: ignore[attr-defined]
        if hasattr(req, "redirect_dict"):
            visited = new.redirect_dict = req.redirect_dict
        else:
            visited = new.redirect_dict = req.redirect_dict = {}

        if total_hops > self.max_redirections or visited.get(newurl, 0) >= self.max_repeats:
            try:
                fp.close()
            except OSError:
                pass
            raise TranslationError(f"Too many redirects ({code})")

        visited[newurl] = visited.get(newurl, 0) + 1

        try:
            fp.close()
        except OSError:
            pass

        return self.parent.open(new, timeout=remaining)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _build_deadline_opener(deadline: float) -> urllib.request.OpenerDirector:
    """Build an HTTP/HTTPS-only OpenerDirector governed by one shared deadline."""
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.ProxyHandler(),
        urllib.request.UnknownHandler(),
        _DeadlineHTTPHandler(deadline),
        _DeadlineHTTPSHandler(deadline),
        _DeadlineRedirectHandler(deadline),
        urllib.request.HTTPErrorProcessor(),
        urllib.request.HTTPDefaultErrorHandler(),
    ):
        opener.add_handler(handler)
    return opener


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    form_data: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = MAX_RESPONSE_BYTES,
    deadline: float | None = None,
) -> Any:
    _validate_http_url(url)

    now = time.monotonic()
    req_deadline = now + float(timeout)
    if deadline is not None:
        req_deadline = min(req_deadline, deadline)
    remaining = req_deadline - now
    if remaining <= 0:
        raise TranslationError("Request timed out (overall deadline exceeded)")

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
    opener = _build_deadline_opener(req_deadline)
    try:
        with opener.open(req, timeout=remaining) as resp:
            raw_bytes = _read_bounded(
                resp,
                max_bytes=max_bytes,
                deadline=req_deadline,
                raise_on_limit=True,
            )
            return json.loads(raw_bytes.decode("utf-8"))
    except TranslationError:
        raise
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            err_deadline = min(req_deadline, time.monotonic() + ERROR_BODY_EXTRA_TIMEOUT)
            err_bytes = _read_bounded(
                exc,
                max_bytes=MAX_ERROR_BYTES,
                deadline=err_deadline,
                raise_on_limit=False,
            )
            body = err_bytes.decode("utf-8", errors="replace").strip()[:200]
        except (OSError, http.client.HTTPException, TranslationError):
            pass
        finally:
            try:
                exc.close()
            except OSError:
                pass
        raise TranslationError(f"HTTP {exc.code}: {body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise TranslationError("Request timed out (overall deadline exceeded)") from exc
        raise TranslationError(f"Network error: {exc.reason}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise TranslationError("Request timed out (overall deadline exceeded)") from exc
    except (
        http.client.HTTPException,
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as exc:
        raise TranslationError(f"Backend error: {exc}") from exc


def translate_google(
    text: str,
    source: str,
    target: str,
    *,
    deadline: float | None = None,
) -> str:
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
    data = _http_json(url, timeout=DEFAULT_TIMEOUT, deadline=deadline)
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        raise TranslationError("Unexpected Google Translate response format")
    parts = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]]
    result = "".join(parts).strip()
    if not result:
        raise TranslationError("Google Translate returned an empty translation")
    return result


def translate_lingva(
    text: str,
    source: str,
    target: str,
    base_url: str = "",
    *,
    deadline: float | None = None,
) -> str:
    mirrors: list[str] = []
    if base_url:
        mirrors.append(base_url.rstrip("/"))
    for m in LINGVA_MIRRORS:
        if m not in mirrors:
            mirrors.append(m)

    total_deadline = deadline if deadline is not None else (time.monotonic() + LINGVA_TOTAL_TIMEOUT)
    encoded = urllib.parse.quote(text, safe="")
    last_err: Exception | None = None
    for mirror in mirrors:
        if time.monotonic() >= total_deadline:
            last_err = TranslationError("Request timed out (overall deadline exceeded)")
            break
        url = f"{mirror}/api/v1/{source}/{target}/{encoded}"
        try:
            data = _http_json(url, timeout=LINGVA_MIRROR_TIMEOUT, deadline=total_deadline)
            translated = data.get("translation", "").strip() if isinstance(data, dict) else ""
            if translated:
                return translated
        except TranslationError as exc:
            last_err = exc
    raise TranslationError(f"Lingva failed on all instances ({last_err})")


def translate_deepl(
    text: str,
    source: str,
    target: str,
    api_key: str,
    *,
    deadline: float | None = None,
) -> str:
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
        timeout=DEFAULT_TIMEOUT,
        deadline=deadline,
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
    deadline: float | None = None,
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
    data = _http_json(url, method="POST", payload=payload, timeout=OLLAMA_TIMEOUT, deadline=deadline)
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
    deadline: float | None = None,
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
    data = _http_json(
        url,
        method="POST",
        payload=payload,
        timeout=LIBRETRANSLATE_TIMEOUT,
        deadline=deadline,
    )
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
            total_deadline = t0 + DEFAULT_TOTAL_TIMEOUT
            try:
                translated = translate_google(cleaned, src, tgt, deadline=total_deadline)
            except TranslationError as google_err:
                if time.monotonic() >= total_deadline:
                    raise google_err
                try:
                    translated = translate_lingva(
                        cleaned,
                        src,
                        tgt,
                        self.config.lingva_url,
                        deadline=total_deadline,
                    )
                    fallback_used = "lingva"
                except TranslationError:
                    raise google_err
        elif active_backend == "lingva":
            translated = translate_lingva(
                cleaned,
                src,
                tgt,
                self.config.lingva_url,
                deadline=t0 + LINGVA_TOTAL_TIMEOUT,
            )
        elif active_backend == "deepl":
            translated = translate_deepl(
                cleaned,
                src,
                tgt,
                self.config.deepl_api_key,
                deadline=t0 + DEFAULT_TIMEOUT,
            )
        elif active_backend == "ollama":
            translated = translate_ollama(
                cleaned,
                src,
                tgt,
                base_url=self.config.ollama_url,
                model=self.config.ollama_model,
                deadline=t0 + OLLAMA_TIMEOUT,
            )
        elif active_backend == "libretranslate":
            translated = translate_libretranslate(
                cleaned,
                src,
                tgt,
                base_url=self.config.libretranslate_url,
                api_key=self.config.libretranslate_api_key,
                deadline=t0 + LIBRETRANSLATE_TIMEOUT,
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
