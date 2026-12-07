"""Comprehensive unit, integration, QML contract, and installer tests for OmaYaku."""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from omayaku import APP_ID
from omayaku.config import VALID_BACKENDS, Config
from omayaku.css import build_gtk_css
from omayaku.kanji import KanjiDictionary
from omayaku.language import contains_japanese, detect_language, is_kanji, resolve_direction
from omayaku.theme import PRESET_THEMES, ThemeWatcher, load_theme
from omayaku.translators import TranslationError, TranslationService, _http_json, translate_lingva


class TestLanguageDetection(unittest.TestCase):
    def test_kanji_classification(self):
        self.assertTrue(is_kanji("訳"))
        self.assertTrue(is_kanji("鬱"))
        self.assertFalse(is_kanji("あ"))
        self.assertFalse(is_kanji("ア"))
        self.assertFalse(is_kanji("A"))
        self.assertFalse(is_kanji("。"))

    def test_detect_language(self):
        self.assertEqual(detect_language("Hello world"), "en")
        self.assertEqual(detect_language("こんにちは世界"), "ja")
        self.assertEqual(detect_language("翻訳"), "ja")
        self.assertEqual(detect_language("APIをテストする"), "ja")
        self.assertEqual(detect_language("Testing Omarchy translator"), "en")
        self.assertTrue(contains_japanese("東京"))
        self.assertFalse(contains_japanese("Tokyo"))

    def test_resolve_direction(self):
        self.assertEqual(resolve_direction("Good morning", "auto", "auto"), ("en", "ja"))
        self.assertEqual(resolve_direction("おはようございます", "auto", "auto"), ("ja", "en"))
        self.assertEqual(resolve_direction("Tokyo", "en", "auto"), ("en", "ja"))
        self.assertEqual(resolve_direction("Tokyo", "ja", "auto"), ("ja", "en"))


class TestKanjiDictionary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kd = KanjiDictionary()

    @classmethod
    def tearDownClass(cls):
        cls.kd.close()

    def test_database_populated(self):
        self.assertGreaterEqual(self.kd.entry_count(), 13000)

    def test_lookup_common_and_rare(self):
        yaku = self.kd.lookup("訳")
        self.assertIsNotNone(yaku)
        assert yaku is not None
        self.assertIn("translate", yaku.meanings)
        self.assertIn("ヤク", yaku.onyomi)
        self.assertIn("わけ", yaku.kunyomi)
        self.assertEqual(yaku.strokes, 11)
        self.assertEqual(yaku.jlpt_label, "N1")

        utsu = self.kd.lookup("鬱")
        self.assertIsNotNone(utsu)
        assert utsu is not None
        self.assertEqual(utsu.strokes, 29)
        self.assertIn("gloom", utsu.meanings)

        self.assertIsNone(self.kd.lookup("あ"))
        self.assertIsNone(self.kd.lookup(""))

    def test_extract_and_tokenize(self):
        text = "日本語と日本文化\n翻訳"
        extracted = self.kd.extract_kanji(text)
        # Deduplicated in order of first appearance
        self.assertEqual([e.kanji for e in extracted], ["日", "本", "語", "文", "化", "翻", "訳"])

        tokens = self.kd.tokenize_text(text)
        kanji_tokens = [t for t in tokens if t["is_kanji"]]
        self.assertEqual(len(kanji_tokens), 9)  # includes second 日 and 本
        self.assertTrue(any(t.get("is_newline") for t in tokens))
        self.assertEqual(kanji_tokens[0]["entry"]["kanji"], "日")

    def test_lookup_speed(self):
        t0 = time.monotonic()
        for ch in "日本語を勉強しています東京翻訳開発":
            if is_kanji(ch):
                self.kd.lookup(ch)
        elapsed_ms = (time.monotonic() - t0) * 1000
        self.assertLess(elapsed_ms, 50.0, f"Offline kanji lookup too slow: {elapsed_ms:.1f}ms")


class TestTranslators(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kd = KanjiDictionary()

    @classmethod
    def tearDownClass(cls):
        cls.kd.close()

    def test_google_en_to_ja_populates_kanji(self):
        cfg = Config(backend="google")
        svc = TranslationService(config=cfg, kanji_dict=self.kd)
        fake_google = [[["東京は美しい街です。", "Tokyo is a beautiful city.", None, None, 10]], None, "en"]
        with mock.patch("omayaku.translators._http_json", return_value=fake_google):
            res = svc.translate("Tokyo is a beautiful city.")
        self.assertEqual(res.source_lang, "en")
        self.assertEqual(res.target_lang, "ja")
        self.assertEqual(res.translated_text, "東京は美しい街です。")
        self.assertEqual([k["kanji"] for k in res.kanji], ["東", "京", "美", "街"])
        self.assertGreater(len(res.tokens), 0)

    def test_ja_to_en_extracts_kanji_from_source(self):
        cfg = Config(backend="google")
        svc = TranslationService(config=cfg, kanji_dict=self.kd)
        fake_google = [[["I study Japanese.", "日本語を勉強します。", None, None, 10]], None, "ja"]
        with mock.patch("omayaku.translators._http_json", return_value=fake_google):
            res = svc.translate("日本語を勉強します。")
        self.assertEqual(res.source_lang, "ja")
        self.assertEqual(res.target_lang, "en")
        self.assertEqual(res.translated_text, "I study Japanese.")
        self.assertEqual([k["kanji"] for k in res.kanji], ["日", "本", "語", "勉", "強"])

    def test_google_falls_back_to_lingva(self):
        cfg = Config(backend="google")
        svc = TranslationService(config=cfg, kanji_dict=self.kd)

        def side_effect(url, **_kwargs):
            if "googleapis.com" in url:
                raise TranslationError("HTTP 429: rate limited")
            return {"translation": "こんにちは"}

        with mock.patch("omayaku.translators._http_json", side_effect=side_effect):
            res = svc.translate("Hello")
        self.assertEqual(res.translated_text, "こんにちは")
        self.assertEqual(res.fallback_used, "lingva")

    def test_deepl_routing_and_missing_key(self):
        svc_missing = TranslationService(config=Config(backend="deepl", deepl_api_key=""), kanji_dict=self.kd)
        with self.assertRaises(TranslationError):
            svc_missing.translate("Hello")

        seen_urls: list[str] = []

        def fake_http(url, **_kwargs):
            seen_urls.append(url)
            return {"translations": [{"text": "こんにちは"}]}

        svc_free = TranslationService(config=Config(backend="deepl", deepl_api_key="abc123:fx"), kanji_dict=self.kd)
        with mock.patch("omayaku.translators._http_json", side_effect=fake_http):
            res = svc_free.translate("Hello")
        self.assertEqual(res.translated_text, "こんにちは")
        self.assertTrue(seen_urls[-1].startswith("https://api-free.deepl.com/"))

        svc_pro = TranslationService(config=Config(backend="deepl", deepl_api_key="abc123-pro"), kanji_dict=self.kd)
        with mock.patch("omayaku.translators._http_json", side_effect=fake_http):
            svc_pro.translate("Hello")
        self.assertTrue(seen_urls[-1].startswith("https://api.deepl.com/"))

    def test_ollama_and_libretranslate(self):
        svc_ol = TranslationService(config=Config(backend="ollama", ollama_model="qwen2.5:7b"), kanji_dict=self.kd)
        with mock.patch("omayaku.translators._http_json", return_value={"message": {"content": "ありがとう"}}):
            res = svc_ol.translate("Thank you")
        self.assertEqual(res.translated_text, "ありがとう")

        svc_lt = TranslationService(config=Config(backend="libretranslate"), kanji_dict=self.kd)
        with mock.patch("omayaku.translators._http_json", return_value={"translatedText": "おはよう"}):
            res2 = svc_lt.translate("Good morning")
        self.assertEqual(res2.translated_text, "おはよう")

    def _run_raw_http_server(self, handler, *, max_connections: int = 1):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(max(4, max_connections))
        stop_event = threading.Event()

        def serve():
            try:
                srv.settimeout(5.0)
                for conn_idx in range(max_connections):
                    if stop_event.is_set():
                        break
                    try:
                        conn, _ = srv.accept()
                    except socket.timeout:
                        break
                    with conn:
                        conn.settimeout(2.0)
                        req_bytes = b""
                        try:
                            req_bytes = conn.recv(4096)
                        except OSError:
                            pass
                        if max_connections == 1:
                            handler(conn, stop_event)
                        else:
                            handler(conn, stop_event, conn_idx, req_bytes, port)
            except OSError:
                pass
            finally:
                srv.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        return f"http://127.0.0.1:{port}/test", stop_event, thread

    def test_http_json_rejects_oversized_content_length(self):
        def handler(conn, _stop):
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Content-Length: 99999999\r\nConnection: close\r\n\r\n"
            )

        url, stop, thread = self._run_raw_http_server(handler)
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=3.0, max_bytes=1024)
            self.assertIn("too large", str(ctx.exception).lower())
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_rejects_oversized_chunked_stream(self):
        def handler(conn, stop):
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Transfer-Encoding: chunked\r\n\r\n"
            )
            chunk = b'{"x":"' + b"A" * 500 + b'"}'
            encoded = f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n"
            for _ in range(20):
                if stop.is_set():
                    break
                try:
                    conn.sendall(encoded)
                except OSError:
                    break

        url, stop, thread = self._run_raw_http_server(handler)
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=3.0, max_bytes=1024)
            self.assertIn("exceeded maximum size", str(ctx.exception).lower())
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_bounds_oversized_error_body(self):
        def handler(conn, stop):
            conn.sendall(
                b"HTTP/1.1 502 Bad Gateway\r\nContent-Type: text/plain\r\n"
                b"Connection: close\r\n\r\n"
            )
            try:
                conn.sendall(b"ERR:" + b"Z" * 100_000)
            except OSError:
                pass

        url, stop, thread = self._run_raw_http_server(handler)
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=3.0)
            msg = str(ctx.exception)
            self.assertTrue(msg.startswith("HTTP 502: ERR:"))
            self.assertLessEqual(len(msg), 220)
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_enforces_overall_deadline_against_slow_drip(self):
        def handler(conn, stop):
            # Drip 1 byte every 60ms — well under the 2.0s socket timeout,
            # but guaranteed to exceed the 0.35s overall deadline.
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Content-Length: 500\r\n\r\n"
            )
            for _ in range(200):
                if stop.is_set():
                    break
                try:
                    conn.sendall(b" ")
                except OSError:
                    break
                time.sleep(0.06)

        url, stop, thread = self._run_raw_http_server(handler)
        t0 = time.monotonic()
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=2.0, deadline=time.monotonic() + 0.35)
            elapsed = time.monotonic() - t0
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertLess(elapsed, 1.5, f"Slow-drip request took too long: {elapsed:.2f}s")
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_enforces_deadline_during_slow_drip_headers(self):
        def handler(conn, stop):
            # Drip one header line every 50ms — well under the 2.0s socket timeout,
            # but guaranteed to exceed the 0.35s overall deadline before headers finish.
            conn.sendall(b"HTTP/1.1 200 OK\r\n")
            for i in range(60):
                if stop.is_set():
                    break
                try:
                    conn.sendall(f"X-Slow-{i}: a\r\n".encode())
                except OSError:
                    break
                time.sleep(0.05)

        url, stop, thread = self._run_raw_http_server(handler)
        t0 = time.monotonic()
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=2.0, deadline=time.monotonic() + 0.35)
            elapsed = time.monotonic() - t0
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertLess(elapsed, 1.0, f"Slow-drip headers exceeded deadline: {elapsed:.2f}s")
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_enforces_deadline_during_single_slow_header_line(self):
        def handler(conn, stop):
            # Drip 1 byte of a single header line every 40ms (never terminating the line).
            conn.sendall(b"HTTP/1.1 200 OK\r\nX-Drip: ")
            for _ in range(100):
                if stop.is_set():
                    break
                try:
                    conn.sendall(b"a")
                except OSError:
                    break
                time.sleep(0.04)

        url, stop, thread = self._run_raw_http_server(handler)
        t0 = time.monotonic()
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=2.0, deadline=time.monotonic() + 0.30)
            elapsed = time.monotonic() - t0
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertLess(elapsed, 0.9, f"Single slow header line exceeded deadline: {elapsed:.2f}s")
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_enforces_deadline_across_slow_redirects(self):
        def handler(conn, stop, conn_idx, _req_bytes, port):
            if conn_idx == 0:
                conn.sendall(b"HTTP/1.1 302 Found\r\n")
                for i in range(4):
                    if stop.is_set():
                        return
                    conn.sendall(f"X-Hop1-{i}: v\r\n".encode())
                    time.sleep(0.05)
                conn.sendall(f"Location: http://127.0.0.1:{port}/hop2\r\nContent-Length: 0\r\n\r\n".encode())
            else:
                conn.sendall(b"HTTP/1.1 200 OK\r\n")
                for i in range(40):
                    if stop.is_set():
                        return
                    try:
                        conn.sendall(f"X-Hop2-{i}: v\r\n".encode())
                    except OSError:
                        return
                    time.sleep(0.05)

        url, stop, thread = self._run_raw_http_server(handler, max_connections=2)
        t0 = time.monotonic()
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=2.0, deadline=time.monotonic() + 0.35)
            elapsed = time.monotonic() - t0
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertLess(elapsed, 1.0, f"Slow redirect chain exceeded deadline: {elapsed:.2f}s")
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_enforces_deadline_during_slow_100_continue(self):
        def handler(conn, stop):
            for _ in range(4):
                if stop.is_set():
                    break
                try:
                    conn.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
                except OSError:
                    break
                time.sleep(0.12)

        url, stop, thread = self._run_raw_http_server(handler)
        t0 = time.monotonic()
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=2.0, deadline=time.monotonic() + 0.30)
            elapsed = time.monotonic() - t0
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertLess(elapsed, 0.9, f"Slow 100 Continue exceeded deadline: {elapsed:.2f}s")
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_caps_fast_100_continue_flood(self):
        def handler(conn, _stop):
            try:
                conn.sendall(b"HTTP/1.1 100 Continue\r\n\r\n" * 20)
            except OSError:
                pass

        url, stop, thread = self._run_raw_http_server(handler)
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=2.0)
            self.assertIn("100 continue", str(ctx.exception).lower())
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_enforces_deadline_during_stalled_tls_handshake(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(2)
        stop = threading.Event()

        def serve():
            try:
                srv.settimeout(3.0)
                conn, _ = srv.accept()
                with conn:
                    # Read ClientHello and stall without replying so TLS handshake hangs.
                    conn.settimeout(1.0)
                    try:
                        conn.recv(4096)
                    except OSError:
                        pass
                    stop.wait(timeout=3.0)
            except OSError:
                pass
            finally:
                srv.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        t0 = time.monotonic()
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(f"https://127.0.0.1:{port}/test", timeout=2.0, deadline=time.monotonic() + 0.30)
            elapsed = time.monotonic() - t0
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertLess(elapsed, 0.9, f"Stalled TLS handshake exceeded deadline: {elapsed:.2f}s")
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_enforces_deadline_during_slow_error_body(self):
        def handler(conn, stop):
            conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Type: text/plain\r\n\r\n")
            for _ in range(100):
                if stop.is_set():
                    break
                try:
                    conn.sendall(b"e")
                except OSError:
                    break
                time.sleep(0.05)

        url, stop, thread = self._run_raw_http_server(handler)
        t0 = time.monotonic()
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=2.0, deadline=time.monotonic() + 0.30)
            elapsed = time.monotonic() - t0
            self.assertTrue(str(ctx.exception).startswith("HTTP 502:"))
            self.assertLess(elapsed, 0.9, f"Slow error body exceeded deadline: {elapsed:.2f}s")
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_rejects_oversized_headers(self):
        def handler(conn, _stop):
            try:
                conn.sendall(b"HTTP/1.1 200 OK\r\n")
                line = b"X-Pad: " + b"A" * 1000 + b"\r\n"
                for _ in range(80):
                    conn.sendall(line)
                conn.sendall(b"\r\n{}")
            except OSError:
                pass

        url, stop, thread = self._run_raw_http_server(handler)
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=3.0)
            self.assertIn("headers exceeded maximum size", str(ctx.exception).lower())
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_enforces_total_redirect_cap_on_ping_pong_loop(self):
        hops_seen = 0

        def handler(conn, _stop, conn_idx, _req_bytes, port):
            nonlocal hops_seen
            hops_seen += 1
            nxt = "/b" if conn_idx % 2 == 0 else "/a"
            try:
                conn.sendall(
                    f"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:{port}{nxt}\r\n"
                    f"Content-Length: 0\r\n\r\n".encode()
                )
            except OSError:
                pass

        url, stop, thread = self._run_raw_http_server(handler, max_connections=12)
        try:
            with self.assertRaises(TranslationError) as ctx:
                _http_json(url, timeout=3.0)
            self.assertIn("too many redirects", str(ctx.exception).lower())
            self.assertLessEqual(hops_seen, 6, f"Expected <=6 total requests (5 redirects), got {hops_seen}")
        finally:
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_rejects_non_http_scheme(self):
        with self.assertRaises(TranslationError):
            _http_json("file:///etc/passwd")

    def test_http_json_enforces_deadline_during_stalled_dns(self):
        release_dns = threading.Event()

        def stalled_getaddrinfo(_host, _port, *_args, **_kwargs):
            release_dns.wait(timeout=5.0)
            raise socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")

        t0 = time.monotonic()
        try:
            with mock.patch("omayaku.translators.socket.getaddrinfo", side_effect=stalled_getaddrinfo):
                with self.assertRaises(TranslationError) as ctx:
                    _http_json(
                        "http://stalled-dns.invalid/test",
                        timeout=2.0,
                        deadline=time.monotonic() + 0.25,
                    )
            elapsed = time.monotonic() - t0
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertLess(elapsed, 0.85, f"Stalled DNS exceeded deadline: {elapsed:.2f}s")
        finally:
            release_dns.set()

    def test_http_json_enforces_deadline_during_stalled_redirect_dns(self):
        release_dns = threading.Event()
        real_getaddrinfo = socket.getaddrinfo

        def slow_redirect_getaddrinfo(host, port, *args, **kwargs):
            if host == "slow-hop2.invalid":
                release_dns.wait(timeout=5.0)
                raise socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")
            return real_getaddrinfo(host, port, *args, **kwargs)

        def handler(conn, _stop):
            conn.sendall(
                b"HTTP/1.1 302 Found\r\n"
                b"Location: http://slow-hop2.invalid/final\r\n"
                b"Content-Length: 0\r\n\r\n"
            )

        url, stop, thread = self._run_raw_http_server(handler)
        t0 = time.monotonic()
        try:
            with mock.patch("omayaku.translators.socket.getaddrinfo", side_effect=slow_redirect_getaddrinfo):
                with self.assertRaises(TranslationError) as ctx:
                    _http_json(url, timeout=2.0, deadline=time.monotonic() + 0.30)
            elapsed = time.monotonic() - t0
            self.assertIn("timed out", str(ctx.exception).lower())
            self.assertLess(elapsed, 0.9, f"Stalled redirect DNS exceeded deadline: {elapsed:.2f}s")
        finally:
            release_dns.set()
            stop.set()
            thread.join(timeout=2.0)

    def test_http_json_propagates_dns_gaierror(self):
        def failing_getaddrinfo(_host, _port, *_args, **_kwargs):
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

        with mock.patch("omayaku.translators.socket.getaddrinfo", side_effect=failing_getaddrinfo):
            with self.assertRaises(TranslationError) as ctx:
                _http_json("http://nonexistent.invalid/test", timeout=2.0)
        self.assertIn("network error", str(ctx.exception).lower())

    def test_cli_exits_promptly_when_dns_stalls(self):
        script = (
            "import socket, sys, time; "
            "import omayaku.translators as tr; "
            "from omayaku.cli import main; "
            "tr.DEFAULT_TIMEOUT = 0.25; "
            "tr.DEFAULT_TOTAL_TIMEOUT = 0.25; "
            "socket.getaddrinfo = lambda *a, **kw: (time.sleep(30), [])[1]; "
            "sys.exit(main(['translate', '--text', 'hello', '--backend', 'google']))"
        )
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory() as td:
            env = {**os.environ, "XDG_CONFIG_HOME": td, "PYTHONPATH": str(ROOT)}
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                env=env,
                timeout=3.0,
            )
        elapsed = time.monotonic() - t0
        self.assertEqual(proc.returncode, 1)
        self.assertLess(elapsed, 1.5, f"CLI hung on exit with stalled DNS: {elapsed:.2f}s")
        payload = json.loads(proc.stdout)
        self.assertFalse(payload["ok"])
        self.assertIn("timed out", payload["error"].lower())

    def test_lingva_respects_shared_deadline(self):
        calls = 0

        def fake_http(url, **_kwargs):
            nonlocal calls
            calls += 1
            raise TranslationError("timeout")

        with mock.patch("omayaku.translators._http_json", side_effect=fake_http):
            with self.assertRaises(TranslationError):
                translate_lingva("Hello", "en", "ja", deadline=time.monotonic() - 1.0)
        self.assertEqual(calls, 0)


class TestThemeSystem(unittest.TestCase):
    def test_all_presets_and_css_generation(self):
        self.assertGreaterEqual(len(PRESET_THEMES), 9)
        for key in PRESET_THEMES:
            theme = load_theme(key)
            css = build_gtk_css(theme)
            self.assertIn(theme.bg, css)
            self.assertIn(theme.accent, css)
            self.assertIn("omayaku-output-jp", css)
            self.assertIn("omayaku-kanji-chip", css)

    def test_live_omarchy_colors_toml_and_watcher(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            t1 = base / "theme-dark"
            t2 = base / "theme-light"
            t1.mkdir()
            t2.mkdir()
            (t1 / "colors.toml").write_text(
                'background = "#101218"\nforeground = "#e6e8f0"\naccent = "#ff79c6"\n'
                'color2 = "#50fa7b"\ncolor4 = "#8be9fd"\ncolor5 = "#bd93f9"\n',
                encoding="utf-8",
            )
            (t2 / "colors.toml").write_text(
                'mode = "light"\nbackground = "#faf4ed"\nforeground = "#575279"\naccent = "#286983"\n',
                encoding="utf-8",
            )
            link = base / "current-theme"
            link.symlink_to(t1)

            watcher = ThemeWatcher(theme_dir=link)
            self.assertFalse(watcher.has_changed())

            th1 = load_theme("", omarchy_theme_dir=link)
            self.assertEqual(th1.source, "omarchy-live")
            self.assertEqual(th1.mode, "dark")
            self.assertEqual(th1.accent, "#ff79c6")

            # Simulate `omarchy-theme-set` swapping the symlink
            link.unlink()
            link.symlink_to(t2)
            self.assertTrue(watcher.has_changed())

            th2 = load_theme("", omarchy_theme_dir=link)
            self.assertEqual(th2.mode, "light")
            self.assertEqual(th2.bg, "#faf4ed")
            self.assertEqual(th2.accent, "#286983")


class TestConfigAndCLI(unittest.TestCase):
    def test_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "config.json"
            cfg = Config()
            cfg.set_field("backend", "ollama")
            cfg.set_field("ollama_model", "gemma3:4b")
            cfg.set_field("auto_translate", "false")
            cfg.save(p)

            loaded = Config.load(p)
            self.assertEqual(loaded.backend, "ollama")
            self.assertEqual(loaded.ollama_model, "gemma3:4b")
            self.assertFalse(loaded.auto_translate)

            with self.assertRaises(ValueError):
                loaded.set_field("backend", "nonexistent")

    def test_cli_commands(self):
        cli = str(ROOT / "bin" / "omayaku-cli")
        with tempfile.TemporaryDirectory() as td:
            env = {**os.environ, "XDG_CONFIG_HOME": td}

            res = subprocess.run([cli, "kanji", "翻"], capture_output=True, text=True, env=env, check=True)
            data = json.loads(res.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["entry"]["kanji"], "翻")

            res2 = subprocess.run(
                [cli, "config", "set-json", "--json", json.dumps({"backend": "deepl", "auto_translate": False})],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            data2 = json.loads(res2.stdout)
            self.assertTrue(data2["ok"])
            self.assertEqual(data2["config"]["backend"], "deepl")
            self.assertFalse(data2["config"]["auto_translate"])

            res3 = subprocess.run([cli, "theme", "--list"], capture_output=True, text=True, env=env, check=True)
            data3 = json.loads(res3.stdout)
            self.assertTrue(data3["ok"])
            self.assertGreaterEqual(len(data3["presets"]), 9)


class TestOmarchyPluginContract(unittest.TestCase):
    def test_manifest_schema_v1(self):
        manifest_path = ROOT / "manifest.json"
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(m["schemaVersion"], 1)
        self.assertEqual(m["id"], APP_ID)
        self.assertFalse(m["id"].startswith("omarchy."))
        self.assertIn("overlay", m["kinds"])
        self.assertIn("bar-widget", m["kinds"])
        self.assertIn("overlay", m["entryPoints"])
        self.assertIn("barWidget", m["entryPoints"])
        for ep in m["entryPoints"].values():
            self.assertTrue((ROOT / ep).exists(), f"Missing entry point: {ep}")

    def test_qml_static_safety_and_qt612_color_guard(self):
        qml_files = list((ROOT / "plugin").glob("*.qml"))
        self.assertGreaterEqual(len(qml_files), 5)

        bare_color_re = re.compile(r"(?<![.\w])Color\.")
        for qf in qml_files:
            src = qf.read_text(encoding="utf-8")
            # Strip comments without eating `//` inside string literals (e.g. "file://")
            no_comments = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*', lambda m: m.group(0) if m.group(0)[0] in ('"', "'") else "", src)
            # Ensure balanced braces
            self.assertEqual(no_comments.count("{"), no_comments.count("}"), f"Unbalanced braces in {qf.name}")
            self.assertEqual(no_comments.count("("), no_comments.count(")"), f"Unbalanced parens in {qf.name}")
            # Enforce Qt 6.12 safety: never use bare `Color.` (must be `Commons.Color.`)
            self.assertIsNone(
                bare_color_re.search(no_comments),
                f"Bare `Color.` found in {qf.name}; must qualify as `Commons.Color.` for Qt 6.12!",
            )

        preview_path = ROOT / "preview.png"
        self.assertTrue(preview_path.exists() and not preview_path.is_symlink(), "Missing root preview.png for marketplace")

        overlay_src = (ROOT / "plugin" / "Overlay.qml").read_text(encoding="utf-8")
        self.assertIn("function open(payloadJson)", overlay_src)
        self.assertIn("function close()", overlay_src)
        self.assertIn("function translateTimeoutMs(backendId)", overlay_src)
        self.assertIn("function cancelTranslate()", overlay_src)
        self.assertIn("id: translateTimeoutTimer", overlay_src)
        self.assertIn("id: translateCleanupTimer", overlay_src)
        self.assertIn("readonly property bool opened", overlay_src)
        self.assertIn("property var shell", overlay_src)
        self.assertIn("property var manifest", overlay_src)
        self.assertIn("OverlayWindow {", overlay_src)
        self.assertIn("shownLayer: WlrLayer.Overlay", overlay_src)
        self.assertNotIn("ShellRoot", overlay_src)

        widget_src = (ROOT / "plugin" / "BarWidget.qml").read_text(encoding="utf-8")
        self.assertIn("BarWidget {", widget_src)
        self.assertIn("WidgetButton {", widget_src)
        self.assertIn("root.vertical", widget_src)
        self.assertIn("root.barSize", widget_src)
        self.assertIn("root.fixedEdge", widget_src)
        self.assertIn(f"omarchy-shell shell toggle {APP_ID}", widget_src)
        self.assertIn(f"omarchy-shell shell summon {APP_ID}", widget_src)


class TestInstallerAndUninstaller(unittest.TestCase):
    def test_install_collision_guard_and_uninstall_in_mock_home(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            hypr = home / ".config" / "hypr"
            omarchy = home / ".config" / "omarchy"
            hypr.mkdir(parents=True)
            omarchy.mkdir(parents=True)
            bindings = hypr / "bindings.lua"
            bindings.write_text('-- Existing user config\no.bind("SUPER + B", "Browser", "chromium")\n', encoding="utf-8")

            env = {
                **os.environ,
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "XDG_DATA_HOME": str(home / ".local" / "share"),
            }

            # 1. Install
            r1 = subprocess.run([str(ROOT / "install.sh")], env=env, capture_output=True, text=True, check=True)
            self.assertIn("OmaYaku installation complete!", r1.stdout)
            self.assertTrue((home / ".local" / "bin" / "omayaku-cli").is_symlink())
            self.assertTrue((home / ".local" / "bin" / "omayaku").is_symlink())
            self.assertTrue((home / ".local" / "bin" / "omayaku-toggle").is_symlink())
            self.assertTrue((home / ".config" / "omarchy" / "plugins" / APP_ID / "manifest.json").exists())
            self.assertTrue((home / ".config" / "omarchy" / "hooks" / "theme-set.d" / "omayaku.sh").exists())
            self.assertTrue((home / ".local" / "share" / "applications" / "omayaku.desktop").exists())
            self.assertIn('o.bind("SUPER + SHIFT + J"', bindings.read_text(encoding="utf-8"))

            # 2. Idempotent re-run does not duplicate bindings
            subprocess.run([str(ROOT / "install.sh")], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(bindings.read_text(encoding="utf-8").count(">>> omayaku >>>"), 1)

            # 3. Uninstall removes everything cleanly and preserves user lines
            subprocess.run([str(ROOT / "uninstall.sh")], env=env, capture_output=True, text=True, check=True)
            self.assertFalse((home / ".local" / "bin" / "omayaku-cli").exists())
            self.assertFalse((home / ".config" / "omarchy" / "plugins" / APP_ID).exists())
            remaining = bindings.read_text(encoding="utf-8")
            self.assertIn('o.bind("SUPER + B"', remaining)
            self.assertNotIn("omayaku", remaining)

            # 4. Collision guard skips modifying bindings.lua if SUPER + SHIFT + J is already taken
            bindings.write_text('o.bind("SUPER + SHIFT + J", "My Jot App", "jot")\n', encoding="utf-8")
            r4 = subprocess.run([str(ROOT / "install.sh")], env=env, capture_output=True, text=True, check=True)
            self.assertIn("WARNING:", r4.stdout)
            self.assertNotIn("omayaku-toggle", bindings.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
