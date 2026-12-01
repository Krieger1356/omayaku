#!/usr/bin/env python3
"""Build compact SQLite KANJIDIC2 database from EDRDG kanjidic2.xml.gz.

KANJIDIC2 is copyright (c) Electronic Dictionary Research and Development Group
(EDRDG) and licensed under CC BY-SA 4.0 (https://www.edrdg.org/wiki/index.php/KANJIDIC_Project).
"""

from __future__ import annotations

import argparse
import gzip
import json
import sqlite3
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

KANJIDIC2_URL = "https://www.edrdg.org/kanjidic/kanjidic2.xml.gz"


def parse_character(elem: ET.Element) -> dict | None:
    literal_el = elem.find("literal")
    if literal_el is None or not literal_el.text:
        return None
    literal = literal_el.text.strip()

    strokes = None
    grade = None
    jlpt = None
    freq = None
    radical = None

    misc = elem.find("misc")
    if misc is not None:
        sc = misc.find("stroke_count")
        if sc is not None and sc.text:
            strokes = int(sc.text)
        gr = misc.find("grade")
        if gr is not None and gr.text:
            grade = int(gr.text)
        jl = misc.find("jlpt")
        if jl is not None and jl.text:
            jlpt = int(jl.text)
        fr = misc.find("freq")
        if fr is not None and fr.text:
            freq = int(fr.text)

    rad_el = elem.find("radical")
    if rad_el is not None:
        for rv in rad_el.findall("rad_value"):
            if rv.attrib.get("rad_type") == "classical" and rv.text:
                radical = int(rv.text)
                break

    onyomi: list[str] = []
    kunyomi: list[str] = []
    meanings: list[str] = []
    nanori: list[str] = []

    rm = elem.find("reading_meaning")
    if rm is not None:
        for rmgroup in rm.findall("rmgroup"):
            for r in rmgroup.findall("reading"):
                r_type = r.attrib.get("r_type")
                if not r.text:
                    continue
                if r_type == "ja_on":
                    onyomi.append(r.text.strip())
                elif r_type == "ja_kun":
                    kunyomi.append(r.text.strip())
            for m in rmgroup.findall("meaning"):
                if "m_lang" not in m.attrib and m.text:
                    meanings.append(m.text.strip())
        for n in rm.findall("nanori"):
            if n.text:
                nanori.append(n.text.strip())

    return {
        "literal": literal,
        "meanings": meanings,
        "onyomi": onyomi,
        "kunyomi": kunyomi,
        "nanori": nanori,
        "strokes": strokes,
        "grade": grade,
        "jlpt": jlpt,
        "freq": freq,
        "radical": radical,
    }


def build_database(xml_gz_path: Path, db_path: Path) -> int:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript(
        """
        PRAGMA journal_mode = OFF;
        PRAGMA synchronous = OFF;
        CREATE TABLE kanji (
            literal TEXT PRIMARY KEY,
            meanings TEXT NOT NULL,
            onyomi TEXT NOT NULL,
            kunyomi TEXT NOT NULL,
            nanori TEXT NOT NULL,
            strokes INTEGER,
            grade INTEGER,
            jlpt INTEGER,
            freq INTEGER,
            radical INTEGER
        ) WITHOUT ROWID;
        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )

    count = 0
    rows: list[tuple] = []
    with gzip.open(xml_gz_path, "rb") as fh:
        context = ET.iterparse(fh, events=("end",))
        for _event, elem in context:
            if elem.tag == "character":
                parsed = parse_character(elem)
                if parsed:
                    rows.append(
                        (
                            parsed["literal"],
                            json.dumps(parsed["meanings"], ensure_ascii=False),
                            json.dumps(parsed["onyomi"], ensure_ascii=False),
                            json.dumps(parsed["kunyomi"], ensure_ascii=False),
                            json.dumps(parsed["nanori"], ensure_ascii=False),
                            parsed["strokes"],
                            parsed["grade"],
                            parsed["jlpt"],
                            parsed["freq"],
                            parsed["radical"],
                        )
                    )
                    count += 1
                    if len(rows) >= 1000:
                        cur.executemany(
                            "INSERT OR REPLACE INTO kanji VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            rows,
                        )
                        rows.clear()
                elem.clear()

    if rows:
        cur.executemany(
            "INSERT OR REPLACE INTO kanji VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )

    cur.executemany(
        "INSERT INTO meta VALUES (?, ?)",
        [
            ("source", "EDRDG KANJIDIC2"),
            ("license", "CC BY-SA 4.0"),
            ("entries", str(count)),
        ],
    )
    conn.commit()
    cur.execute("VACUUM")
    conn.close()
    return count


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Compile KANJIDIC2 XML into SQLite DB")
    parser.add_argument(
        "--xml-gz",
        type=Path,
        default=root / "data" / "kanjidic2.xml.gz",
        help="Path to kanjidic2.xml.gz",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=root / "data" / "kanjidic.db",
        help="Output SQLite DB path",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download kanjidic2.xml.gz from EDRDG if missing",
    )
    args = parser.parse_args()

    if not args.xml_gz.exists():
        if not args.download:
            print(f"Error: {args.xml_gz} not found. Re-run with --download.", file=sys.stderr)
            return 1
        args.xml_gz.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {KANJIDIC2_URL}...")
        urllib.request.urlretrieve(KANJIDIC2_URL, args.xml_gz)

    count = build_database(args.xml_gz, args.output)
    size_kb = args.output.stat().st_size / 1024
    print(f"Built {args.output} with {count:,} kanji entries ({size_kb:.1f} KB).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
