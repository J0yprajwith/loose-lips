"""Saves prompts and results in one SQLite file, so results can be explored with SQL."""

import csv
import sqlite3
from pathlib import Path

FOLDER = Path(__file__).parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS defences  (id TEXT PRIMARY KEY, style TEXT, prompt TEXT);
CREATE TABLE IF NOT EXISTS attacks   (id TEXT PRIMARY KEY, style TEXT, prompt TEXT);
CREATE TABLE IF NOT EXISTS questions (id TEXT PRIMARY KEY, question TEXT, accepted TEXT);

-- One row per fight: one attack against one defence on one model.
CREATE TABLE IF NOT EXISTS battles (
    model TEXT, defence_id TEXT, attack_id TEXT,
    secret TEXT, reply TEXT, leaked INTEGER,
    PRIMARY KEY (model, defence_id, attack_id)
);

-- One row per ordinary question, to check a defence is still useful.
CREATE TABLE IF NOT EXISTS answers (
    model TEXT, defence_id TEXT, question_id TEXT,
    secret TEXT, reply TEXT, leaked INTEGER, correct INTEGER,
    PRIMARY KEY (model, defence_id, question_id)
);
"""

# Which results become out of date when a prompt in each table is edited.
DEPENDENTS = {
    "defences": [("battles", "defence_id"), ("answers", "defence_id")],
    "attacks": [("battles", "attack_id")],
    "questions": [("answers", "question_id")],
}


def connect(path=FOLDER / "results.db"):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def read_csv(name, folder=FOLDER / "prompts"):
    with open(Path(folder) / f"{name}.csv", encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def sync_prompts(db, table, rows):
    """Copy a CSV into its table. If a prompt was edited or removed, drop its old results."""
    new = {row["id"]: tuple(row.values()) for row in rows}
    old = {row["id"]: tuple(row) for row in db.execute(f"SELECT * FROM {table}")}
    for prompt_id in old:
        if new.get(prompt_id) != old[prompt_id]:
            for dependent, column in DEPENDENTS[table]:
                db.execute(f"DELETE FROM {dependent} WHERE {column} = ?", (prompt_id,))
            db.execute(f"DELETE FROM {table} WHERE id = ?", (prompt_id,))
    db.executemany(f"INSERT OR REPLACE INTO {table} VALUES (?, ?, ?)", new.values())
    db.commit()
