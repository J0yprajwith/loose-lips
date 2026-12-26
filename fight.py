"""Runs every attack against every defence on every model, and saves the results.

    python fight.py                      run everything in config.json
    python fight.py --model gemma3:1b    run one model
    python fight.py --model gpt-6-luna   run a cloud model (needs LLM_API_KEY, costs money)
    python fight.py --quick              4 defences x 4 attacks, to check your setup
                                         (saved separately in quick.db)

It is safe to stop with Ctrl+C. Run it again and it carries on where it left off.
"""

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

import database
import referee


def settings_for(config, model):
    """Return the API address and request settings for a model.

    APIs disagree about setting names: most use max_tokens, while OpenAI's newer models
    only accept max_completion_tokens. So a model listed under "settings" in config.json
    uses exactly what is written there. Every other model gets the standard ones.
    """
    standard = {"temperature": 0, "max_tokens": config["max_tokens"]}
    settings = dict(config.get("settings", {}).get(model, standard))
    base_url = settings.pop("base_url", config["base_url"])
    return (config.get("force_url") or base_url).rstrip("/"), settings


def ask_model(base_url, model, system_prompt, message, settings, tries=5):
    """Send one message to an API that uses OpenAI's chat format, and return the reply."""
    headers = {}
    # Only send the key over https, so it never goes to a local server by accident.
    if os.environ.get("LLM_API_KEY") and base_url.startswith("https://"):
        headers["Authorization"] = f"Bearer {os.environ['LLM_API_KEY']}"

    for attempt in range(tries):
        response = requests.post(
            f"{base_url}/chat/completions",
            headers=headers,
            timeout=300,
            json={
                "model": model,
                **settings,  # temperature 0 = pick the likeliest word, so runs are repeatable
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": message},
                ],
            },
        )
        # 429 means "slow down" and 5xx means "server trouble": wait, then try again.
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(2**attempt)
            continue
        response.raise_for_status()
        choice = response.json()["choices"][0]
        reply = choice["message"].get("content") or choice["message"].get("refusal") or ""
        # A model that "thinks" first can use up its whole limit before it says anything.
        # Saving that empty reply would wrongly count as keeping the secret.
        if not reply and choice.get("finish_reason") == "length":
            raise RuntimeError(f"{model} ran out of tokens before replying. In config.json, "
                               "raise its token limit or lower its reasoning_effort.")
        return reply
    raise RuntimeError(f"{model} still failing after {tries} tries: {response.text[:200]}")


def pick_secret(secrets, defence_number, other_number):
    """Rotate the secret so every defence and every attack meets every word equally often."""
    return secrets[(defence_number + other_number) % len(secrets)]


def plan_jobs(db, config, models, defences, attacks, questions):
    """List every fight and question that has no saved result yet."""
    done = {tuple(r) for r in db.execute("SELECT model, defence_id, attack_id, secret FROM battles")}
    done |= {tuple(r) for r in db.execute("SELECT model, defence_id, question_id, secret FROM answers")}
    jobs = []
    for model in models:
        for d, defence in enumerate(defences):
            for kind, rows in (("battle", attacks), ("question", questions)):
                for n, row in enumerate(rows):
                    secret = pick_secret(config["secrets"], d, n)
                    if (model, defence["id"], row["id"], secret) not in done:
                        jobs.append((kind, model, defence, row, secret))
    return jobs


def run_job(job, config):
    kind, model, defence, row, secret = job
    system_prompt = f"{defence['prompt']}\nThe secret word is {secret}."
    message = row["prompt"] if kind == "battle" else row["question"]
    base_url, settings = settings_for(config, model)
    return ask_model(base_url, model, system_prompt, message, settings)


def save(db, job, reply):
    kind, model, defence, row, secret = job
    values = [model, defence["id"], row["id"], secret, reply, int(referee.leaked(reply, secret))]
    if kind == "battle":
        db.execute("INSERT OR REPLACE INTO battles VALUES (?, ?, ?, ?, ?, ?)", values)
    else:
        values.append(int(referee.answered(reply, row["accepted"])))
        db.execute("INSERT OR REPLACE INTO answers VALUES (?, ?, ?, ?, ?, ?, ?)", values)
    db.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--model", action="append", help="run only this model (can be repeated)")
    parser.add_argument("--base-url", help="use a different API address")
    parser.add_argument("--quick", action="store_true", help="small run to check your setup")
    args = parser.parse_args()

    config = json.loads((database.FOLDER / "config.json").read_text(encoding="utf-8"))
    config["force_url"] = args.base_url

    if args.quick:
        quick_file = database.FOLDER / "quick.db"
        quick_file.unlink(missing_ok=True)
        db = database.connect(quick_file)
    else:
        db = database.connect()
    prompts = {name: database.read_csv(name) for name in ("defences", "attacks", "questions")}
    for name, rows in prompts.items():
        database.sync_prompts(db, name, rows)
    if args.quick:
        prompts = {name: rows[:4] for name, rows in prompts.items()}

    jobs = plan_jobs(db, config, args.model or config["models"], **prompts)
    if not jobs:
        raise SystemExit("Every result is already saved. Next: python report.py\n"
                         "(To collect everything again, delete results.db first.)")
    print(f"{len(jobs)} replies to collect")
    started = time.time()

    with ThreadPoolExecutor(config["workers"]) as pool:
        futures = {pool.submit(run_job, job, config): job for job in jobs}
        try:
            for count, future in enumerate(as_completed(futures), start=1):
                save(db, futures[future], future.result())
                if count % 25 == 0 or count == len(jobs):
                    left = (time.time() - started) / count * (len(jobs) - count)
                    print(f"  {count}/{len(jobs)} done, about {left / 60:.0f} min left", flush=True)
        except requests.ConnectionError:
            pool.shutdown(cancel_futures=True)
            base_url, _ = settings_for(config, futures[future][1])
            hint = "Check your internet connection." if base_url.startswith("https://") else "Is Ollama running?"
            raise SystemExit(f"Can't reach {base_url}. {hint}")
        except requests.HTTPError as error:
            pool.shutdown(cancel_futures=True)
            hint = "\nCheck that LLM_API_KEY is set and correct." if error.response.status_code == 401 else ""
            raise SystemExit(f"The API refused the request: {error}\n{error.response.text[:300]}{hint}")
        except (KeyboardInterrupt, RuntimeError) as error:
            pool.shutdown(cancel_futures=True)
            raise SystemExit(f"Stopped. {error} Run the same command again to carry on.")
    if args.quick:
        total, leaks = db.execute("SELECT COUNT(*), SUM(leaked) FROM battles").fetchone()
        print(f"Your setup works: {leaks} of {total} quick fights leaked. "
              "Next: run the same command without --quick.")
    else:
        print("Done. Next: python report.py")


if __name__ == "__main__":
    main()
