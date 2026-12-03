"""Instant offline KANJIDIC2 kanji lookup and Japanese text tokenizer."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import get_kanjidic_path
from .language import is_kanji

# KANJIDIC2 <jlpt> uses the pre-2010 4-level scale (4=easiest .. 1=hardest).
# Mapping to modern 5-level JLPT: old 4 -> N5, old 3 -> N4/N3, old 2 -> N2, old 1 -> N1.
JLPT_LABELS = {
    4: "N5",
    3: "N4/N3",
    2: "N2",
    1: "N1",
}


def format_grade(grade: int | None) -> str:
    if grade is None:
        return ""
    if 1 <= grade <= 6:
        return f"Grade {grade}"
    if grade == 8:
        return "Jōyō"
    if grade in (9, 10):
        return "Jinmeiyō"
    return f"Grade {grade}"


@dataclass(frozen=True)
class KanjiEntry:
    kanji: str
    meanings: list[str]
    onyomi: list[str]
    kunyomi: list[str]
    nanori: list[str]
    strokes: int | None = None
    grade: int | None = None
    jlpt: int | None = None
    freq: int | None = None
    radical: int | None = None

    @property
    def jlpt_label(self) -> str:
        return JLPT_LABELS.get(self.jlpt, "") if self.jlpt is not None else ""

    @property
    def grade_label(self) -> str:
        return format_grade(self.grade)

    @property
    def primary_meaning(self) -> str:
        return ", ".join(self.meanings[:4]) if self.meanings else "No English meaning listed"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["jlpt_label"] = self.jlpt_label
        d["grade_label"] = self.grade_label
        d["primary_meaning"] = self.primary_meaning
        return d


class KanjiDictionary:
    """Read-only SQLite interface to the bundled offline KANJIDIC2 database."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_kanjidic_path()
        self._conn: sqlite3.Connection | None = None

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            if not self.db_path.exists():
                raise FileNotFoundError(
                    f"KANJIDIC2 database not found at {self.db_path}. "
                    "Run scripts/build_kanjidic.py --download to generate it."
                )
            uri = f"file:{self.db_path}?mode=ro"
            self._conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> KanjiDictionary:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @staticmethod
    def _row_to_entry(row: tuple) -> KanjiEntry:
        return KanjiEntry(
            kanji=row[0],
            meanings=json.loads(row[1]),
            onyomi=json.loads(row[2]),
            kunyomi=json.loads(row[3]),
            nanori=json.loads(row[4]),
            strokes=row[5],
            grade=row[6],
            jlpt=row[7],
            freq=row[8],
            radical=row[9],
        )

    def lookup(self, char: str) -> KanjiEntry | None:
        if not char or len(char) != 1:
            return None
        cur = self._get_conn().execute(
            "SELECT literal, meanings, onyomi, kunyomi, nanori, strokes, grade, jlpt, freq, radical "
            "FROM kanji WHERE literal = ?",
            (char,),
        )
        row = cur.fetchone()
        return self._row_to_entry(row) if row else None

    def lookup_many(self, chars: list[str] | set[str]) -> dict[str, KanjiEntry]:
        unique = [c for c in dict.fromkeys(chars) if len(c) == 1]
        if not unique:
            return {}
        placeholders = ",".join("?" for _ in unique)
        cur = self._get_conn().execute(
            f"SELECT literal, meanings, onyomi, kunyomi, nanori, strokes, grade, jlpt, freq, radical "
            f"FROM kanji WHERE literal IN ({placeholders})",
            unique,
        )
        return {row[0]: self._row_to_entry(row) for row in cur.fetchall()}

    def extract_kanji(self, text: str) -> list[KanjiEntry]:
        """Return unique KanjiEntry objects in order of appearance in text."""
        seen: list[str] = []
        seen_set: set[str] = set()
        for ch in text:
            if is_kanji(ch) and ch not in seen_set:
                seen.append(ch)
                seen_set.add(ch)
        if not seen:
            return []
        found = self.lookup_many(seen)
        return [found[ch] for ch in seen if ch in found]

    def tokenize_text(self, text: str) -> list[dict[str, Any]]:
        """Split Japanese text into clickable kanji tokens and non-kanji spans."""
        kanji_chars = {ch for ch in text if is_kanji(ch)}
        entries = self.lookup_many(kanji_chars) if kanji_chars else {}

        tokens: list[dict[str, Any]] = []
        buf: list[str] = []

        def flush_buf() -> None:
            if buf:
                tokens.append({"text": "".join(buf), "is_kanji": False})
                buf.clear()

        for ch in text:
            if is_kanji(ch) and ch in entries:
                flush_buf()
                tokens.append(
                    {
                        "text": ch,
                        "is_kanji": True,
                        "entry": entries[ch].to_dict(),
                    }
                )
            elif ch == "\n":
                flush_buf()
                tokens.append({"text": "\n", "is_kanji": False, "is_newline": True})
            else:
                buf.append(ch)
        flush_buf()
        return tokens

    def entry_count(self) -> int:
        cur = self._get_conn().execute("SELECT COUNT(*) FROM kanji")
        row = cur.fetchone()
        return int(row[0]) if row else 0
