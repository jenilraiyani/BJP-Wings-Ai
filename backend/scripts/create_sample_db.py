"""Create a small SQLite voter database with invented people, plus a matching training dataset.

Usage: python scripts/create_sample_db.py
"""

import json
import random
import sqlite3
from pathlib import Path

folder = Path(__file__).resolve().parents[2] / "samples"
folder.mkdir(exist_ok=True)
rng = random.Random(7)

SURNAMES = ["Patel", "Shah", "Desai", "Joshi", "Mehta", "Solanki", "Parmar", "Rathod"]
MALE = ["Ramesh", "Mahesh", "Suresh", "Kiran", "Jignesh", "Hardik", "Nilesh", "Bhavesh"]
FEMALE = ["Asha", "Kavita", "Hetal", "Nisha", "Pooja", "Rekha", "Bhavna", "Komal"]
AREAS = ["Navrangpura", "Maninagar", "Vastrapur", "Bopal"]


def create_database(path: Path) -> None:
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE tbl_booths (
            booth_id INTEGER PRIMARY KEY, booth_name TEXT NOT NULL, area TEXT NOT NULL);
        CREATE TABLE tbl_voters (
            voter_id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, father_name TEXT, surname TEXT NOT NULL,
            gender TEXT CHECK (gender IN ('M', 'F')), age INTEGER, voter_card_no TEXT UNIQUE,
            booth_id INTEGER NOT NULL REFERENCES tbl_booths(booth_id));
        CREATE INDEX ix_voters_surname ON tbl_voters(surname);
        CREATE VIEW vw_booth_counts AS
            SELECT b.booth_id, b.booth_name, COUNT(v.voter_id) AS voter_count
            FROM tbl_booths b LEFT JOIN tbl_voters v ON v.booth_id = b.booth_id
            GROUP BY b.booth_id, b.booth_name;
    """)
    db.executemany("INSERT INTO tbl_booths VALUES (?, ?, ?)",
                   [(i, f"Booth {i}", AREAS[(i - 1) % len(AREAS)]) for i in range(1, 9)])
    rows = []
    for i in range(1, 401):
        gender = rng.choice("MF")
        rows.append((i, rng.choice(MALE if gender == "M" else FEMALE), rng.choice(MALE + [None]),
                     rng.choice(SURNAMES), gender, rng.randint(18, 90), f"SAMPLE{i:05d}", rng.randint(1, 8)))
    db.executemany("INSERT INTO tbl_voters VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    db.commit()
    db.close()


def create_dataset(path: Path) -> int:
    pairs = []
    for name in SURNAMES:
        sql = f"SELECT first_name, surname FROM tbl_voters WHERE surname = '{name}'"
        pairs += [(f"Show voters with surname {name}", sql), (f"{name} અટકવાળા મતદારો બતાવો", sql)]
        pairs.append((f"How many voters have surname {name}?",
                      f"SELECT COUNT(*) AS total FROM tbl_voters WHERE surname = '{name}'"))
    for area in AREAS:
        pairs.append((f"List booths in {area}", f"SELECT booth_id, booth_name FROM tbl_booths WHERE area = '{area}'"))
        pairs.append((f"Count voters in {area}",
                      "SELECT COUNT(*) AS total FROM tbl_voters v INNER JOIN tbl_booths b "
                      f"ON v.booth_id = b.booth_id WHERE b.area = '{area}'"))
    for age in range(20, 80, 5):
        pairs.append((f"Voters older than {age}", f"SELECT first_name, surname, age FROM tbl_voters WHERE age > {age}"))
        pairs.append((f"{age} વર્ષથી મોટા મતદારો કેટલા છે?",
                      f"SELECT COUNT(*) AS total FROM tbl_voters WHERE age > {age}"))
    for word, code in (("male", "M"), ("female", "F"), ("પુરુષ", "M"), ("સ્ત્રી", "F")):
        pairs.append((f"{word} voters count", f"SELECT COUNT(*) AS total FROM tbl_voters WHERE gender = '{code}'"))
    path.write_text(json.dumps([{"question": q, "sql": s} for q, s in pairs], ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return len(pairs)


create_database(folder / "voters_sample.db")
count = create_dataset(folder / "voters_dataset.json")
print(f"Created {folder / 'voters_sample.db'}\nCreated {folder / 'voters_dataset.json'} ({count} pairs)")
