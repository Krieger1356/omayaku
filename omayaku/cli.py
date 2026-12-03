"""JSON CLI backend for OmaYaku (invoked by the Omarchy 4 QML plugin and shell scripts)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import __version__
from .clipboard import read_clipboard, write_clipboard
from .config import BACKEND_LABELS, VALID_BACKENDS, Config
from .kanji import KanjiDictionary
from .theme import PRESET_THEMES, load_theme
from .translators import TranslationError, TranslationService


def _emit(payload: dict[str, Any], code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="omayaku-cli",
        description="OmaYaku EN <-> JA translator & offline KANJIDIC2 lookup CLI",
    )
    parser.add_argument("--version", action="version", version=f"omayaku {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # translate
    p_tr = sub.add_parser("translate", help="Translate text between English and Japanese")
    p_tr.add_argument("--text", default="", help="Text to translate (reads stdin if omitted)")
    p_tr.add_argument("--source", default="auto", choices=("auto", "en", "ja"))
    p_tr.add_argument("--target", default="auto", choices=("auto", "en", "ja"))
    p_tr.add_argument("--backend", default=None, choices=VALID_BACKENDS)
    p_tr.add_argument("--from-clipboard", action="store_true", help="Read text from selection/clipboard")

    # kanji
    p_kj = sub.add_parser("kanji", help="Lookup a single kanji or extract kanji from text")
    p_kj.add_argument("text", help="Single kanji character or Japanese text")

    # tokenize
    p_tok = sub.add_parser("tokenize", help="Tokenize Japanese text into clickable kanji spans")
    p_tok.add_argument("--text", default="", help="Japanese text to tokenize")

    # clipboard
    p_cb = sub.add_parser("clipboard", help="Read OS primary selection or clipboard")
    p_cb.add_argument("--clipboard-only", action="store_true", help="Skip primary selection")

    # copy
    p_cp = sub.add_parser("copy", help="Copy text to OS clipboard")
    p_cp.add_argument("--text", required=True)

    # config
    p_cfg = sub.add_parser("config", help="Read or update OmaYaku config")
    p_cfg.add_argument("action", choices=("get", "set", "set-json", "backends"))
    p_cfg.add_argument("--key", default="")
    p_cfg.add_argument("--value", default="")
    p_cfg.add_argument("--json", dest="json_payload", default="")
    p_cfg.add_argument("--reveal-secrets", action="store_true")

    # theme
    p_th = sub.add_parser("theme", help="Inspect resolved Omarchy theme colors")
    p_th.add_argument("--preset", default="", help="Optional preset name override")
    p_th.add_argument("--list", action="store_true", help="List available presets")

    args = parser.parse_args(argv)
    cfg = Config.load()

    if args.command == "translate":
        text = args.text
        if args.from_clipboard:
            text = read_clipboard(prefer_primary=True)
        elif not text and not sys.stdin.isatty():
            text = sys.stdin.read()

        svc = TranslationService(config=cfg)
        try:
            result = svc.translate(
                text,
                source=args.source,
                target=args.target,
                backend=args.backend,
            )
            return _emit({"ok": True, **result.to_dict()})
        except TranslationError as exc:
            return _emit({"ok": False, "error": str(exc)}, code=1)
        finally:
            svc.kanji_dict.close()

    if args.command == "kanji":
        with KanjiDictionary() as kd:
            text = args.text.strip()
            if len(text) == 1:
                entry = kd.lookup(text)
                if entry is None:
                    return _emit({"ok": False, "error": f"Kanji '{text}' not found in KANJIDIC2"}, code=1)
                return _emit({"ok": True, "entry": entry.to_dict()})
            entries = [e.to_dict() for e in kd.extract_kanji(text)]
            return _emit({"ok": True, "count": len(entries), "kanji": entries})

    if args.command == "tokenize":
        with KanjiDictionary() as kd:
            text = args.text or ("" if sys.stdin.isatty() else sys.stdin.read())
            tokens = kd.tokenize_text(text)
            entries = [e.to_dict() for e in kd.extract_kanji(text)]
            return _emit({"ok": True, "tokens": tokens, "kanji": entries})

    if args.command == "clipboard":
        text = read_clipboard(prefer_primary=not args.clipboard_only)
        return _emit({"ok": True, "text": text})

    if args.command == "copy":
        ok = write_clipboard(args.text)
        return _emit({"ok": ok}, code=0 if ok else 1)

    if args.command == "config":
        if args.action == "backends":
            return _emit(
                {
                    "ok": True,
                    "current": cfg.backend,
                    "backends": [
                        {"id": b, "label": BACKEND_LABELS[b]} for b in VALID_BACKENDS
                    ],
                }
            )
        if args.action == "get":
            return _emit(
                {
                    "ok": True,
                    "config": cfg.to_dict(mask_secrets=not args.reveal_secrets),
                }
            )
        if args.action == "set":
            if not args.key:
                return _emit({"ok": False, "error": "--key is required"}, code=1)
            try:
                cfg.set_field(args.key, args.value)
                cfg.save()
                return _emit({"ok": True, "config": cfg.to_dict(mask_secrets=True)})
            except (KeyError, ValueError) as exc:
                return _emit({"ok": False, "error": str(exc)}, code=1)
        if args.action == "set-json":
            try:
                updates = json.loads(args.json_payload or "{}")
                if not isinstance(updates, dict):
                    raise ValueError("JSON payload must be an object")
                for k, v in updates.items():
                    cfg.set_field(k, v)
                cfg.save()
                return _emit({"ok": True, "config": cfg.to_dict(mask_secrets=True)})
            except (KeyError, ValueError, json.JSONDecodeError) as exc:
                return _emit({"ok": False, "error": str(exc)}, code=1)

    if args.command == "theme":
        if args.list:
            return _emit(
                {
                    "ok": True,
                    "presets": [
                        {"id": k, "name": v["name"], "mode": v["mode"]}
                        for k, v in PRESET_THEMES.items()
                    ],
                }
            )
        theme = load_theme(args.preset or cfg.theme_override)
        return _emit({"ok": True, "theme": theme.to_dict()})

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
