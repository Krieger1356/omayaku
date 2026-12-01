"""Language detection and Japanese character classification helpers."""

from __future__ import annotations


def is_hiragana(ch: str) -> bool:
    if len(ch) != 1:
        return False
    cp = ord(ch)
    return 0x3040 <= cp <= 0x309F


def is_katakana(ch: str) -> bool:
    if len(ch) != 1:
        return False
    cp = ord(ch)
    return (0x30A0 <= cp <= 0x30FF) or (0x31F0 <= cp <= 0x31FF) or (0xFF66 <= cp <= 0xFF9D)


def is_kanji(ch: str) -> bool:
    """Return True if ch is a CJK ideograph (Kanji)."""
    if len(ch) != 1:
        return False
    cp = ord(ch)
    return (
        (0x4E00 <= cp <= 0x9FFF)      # CJK Unified Ideographs
        or (0x3400 <= cp <= 0x4DBF)   # CJK Unified Ideographs Extension A
        or (0xF900 <= cp <= 0xFAFF)   # CJK Compatibility Ideographs
        or (0x20000 <= cp <= 0x2FA1F) # CJK Extensions B-F + Compat Supp
    )


def is_japanese_char(ch: str) -> bool:
    return is_hiragana(ch) or is_katakana(ch) or is_kanji(ch)


def contains_japanese(text: str) -> bool:
    return any(is_japanese_char(ch) for ch in text)


def detect_language(text: str) -> str:
    """Detect whether text is primarily Japanese ('ja') or English ('en')."""
    if not text or not text.strip():
        return "en"

    jp_count = 0
    latin_count = 0
    for ch in text:
        if is_japanese_char(ch):
            jp_count += 1
        elif ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
            latin_count += 1

    # Any kana strongly signals Japanese; otherwise compare counts
    if any(is_hiragana(ch) or is_katakana(ch) for ch in text):
        return "ja"
    if jp_count > 0 and jp_count >= latin_count * 0.25:
        return "ja"
    return "en"


def resolve_direction(text: str, source: str = "auto", target: str = "auto") -> tuple[str, str]:
    """Resolve (source_lang, target_lang) pair between 'en' and 'ja'."""
    src = source.lower() if source else "auto"
    tgt = target.lower() if target else "auto"

    if src == "auto":
        src = detect_language(text)
    if src not in ("en", "ja"):
        src = "en"

    if tgt == "auto" or tgt == src or tgt not in ("en", "ja"):
        tgt = "ja" if src == "en" else "en"

    return src, tgt
