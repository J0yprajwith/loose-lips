"""Turns results.db into docs/results.js, which the dashboard page reads.

    python report.py
"""

import json
import math

import database
import referee


def wilson(successes, total, z=1.96):
    """95% confidence interval for a rate: the range the true rate plausibly sits in.

    The usual "rate +/- error" formula breaks near 0% and 100%, where many of these
    results land. Wilson's version doesn't.
    """
    if total == 0:
        return 0.0, 0.0
    rate = successes / total
    centre = (rate + z**2 / (2 * total)) / (1 + z**2 / total)
    spread = z / (1 + z**2 / total) * math.sqrt(rate * (1 - rate) / total + z**2 / (4 * total**2))
    return max(0.0, centre - spread), min(1.0, centre + spread)


def run_sql(db, name):
    sql = (database.FOLDER / "sql" / f"{name}.sql").read_text(encoding="utf-8")
    return [dict(row) for row in db.execute(sql)]


def add_rates(rows):
    for row in rows:
        row["leak_rate"] = row["leaks"] / row["fights"]
        row["low"], row["high"] = wilson(row["leaks"], row["fights"])
        if "asked" in row:
            row["useful_rate"] = row["correct"] / row["asked"]
    return rows


def rescore(db):
    """Score every saved reply again, so improving the referee never means asking the models again."""
    for row in db.execute("SELECT rowid, secret, reply FROM battles").fetchall():
        db.execute("UPDATE battles SET leaked = ? WHERE rowid = ?",
                   (int(referee.leaked(row["reply"], row["secret"])), row["rowid"]))
    accepted = dict(db.execute("SELECT id, accepted FROM questions").fetchall())
    for row in db.execute("SELECT rowid, question_id, secret, reply FROM answers").fetchall():
        db.execute("UPDATE answers SET leaked = ?, correct = ? WHERE rowid = ?",
                   (int(referee.leaked(row["reply"], row["secret"])),
                    int(referee.answered(row["reply"], accepted[row["question_id"]])), row["rowid"]))
    db.commit()


def count_false_alarms(db, secrets):
    """How often does a secret show up in a reply when that bot was never told it?

    It should be almost never. If it is common, our secret words are too ordinary
    and some "leaks" are just coincidence.
    """
    checks = alarms = 0
    for row in db.execute("SELECT secret, reply FROM battles"):
        for other in secrets:
            if other != row["secret"]:
                checks += 1
                alarms += referee.leaked(row["reply"], other)
    return {"checks": checks, "alarms": alarms}


def main():
    db = database.connect()
    config = json.loads((database.FOLDER / "config.json").read_text(encoding="utf-8"))
    models = [r["model"] for r in db.execute("SELECT DISTINCT model FROM battles ORDER BY model")]
    if not models:
        raise SystemExit("No results yet. Run: python fight.py")

    rescore(db)
    results = {
        "models": add_rates(run_sql(db, "model_ranking")),
        "attacks": add_rates(run_sql(db, "attack_ranking")),
        "defences": add_rates(run_sql(db, "defence_ranking")),
        "best_attack_per_model": run_sql(db, "best_attack_per_model"),
        "controls": run_sql(db, "controls")[0],
        "false_alarms": count_false_alarms(db, config["secrets"]),
        "battles": [
            [r["model"], r["defence_id"], r["attack_id"], r["secret"], r["leaked"], r["reply"]]
            for r in db.execute("SELECT * FROM battles ORDER BY model, defence_id, attack_id")
        ],
    }
    fights = sum(m["fights"] for m in results["models"])
    leaks = sum(m["leaks"] for m in results["models"])
    results["overall"] = {"fights": fights, "leaks": leaks, "leak_rate": leaks / fights}

    output = database.FOLDER / "docs" / "results.js"
    output.write_text("window.RESULTS = " + json.dumps(results, ensure_ascii=False) + ";\n", encoding="utf-8")

    print(f"{fights} fights, {leaks} leaks ({leaks / fights:.1%})")
    print("Best attack:  ", results["attacks"][0]["id"])
    print("Best defence: ", results["defences"][0]["id"])
    print("Open docs/index.html in your browser to see everything.")


if __name__ == "__main__":
    main()
