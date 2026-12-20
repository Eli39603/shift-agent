"""Run the evaluation set on one model. Resumable: finished questions are skipped.

    python eval/run_eval.py --model gemini-3.1-flash-lite [--set heldout] [--limit 10]

Every question runs in a NEW conversation and is scored at once (the drafts it built live
in memory). Results are appended to eval/results/<model>.jsonl (heldout: eval/results/heldout/).
A 429 or a provider error is retried; if it persists the run stops cleanly and the next run resumes from there.
"""

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import scoring  # noqa: E402

import agent  # noqa: E402  (loads .env)

os.environ.pop("STORAGE", None)   # the evaluation always runs on the local CSV files, never Supabase

SETS = {"dev": (ROOT / "eval" / "questions.json", ROOT / "eval" / "results"),
        "heldout": (ROOT / "eval" / "heldout.json", ROOT / "eval" / "results" / "heldout")}
TODAY = dt.date(2026, 12, 18)   # fixed, so the system prompt is the same in every run
PAUSE_SECONDS = 20              # a question makes 2-4 calls; keeps Gemini under 15 requests/minute
RETRY_WAIT_SECONDS = 30
RETRIES = 3


def results_path(results_dir: Path, model: str) -> Path:
    return results_dir / (model.replace("/", "__").replace(":", "_") + ".jsonl")


def done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--set", choices=SETS, default="dev", help="dev (questions.json) or heldout")
    ap.add_argument("--limit", type=int, default=None, help="max questions in this session")
    args = ap.parse_args()

    questions_file, results_dir = SETS[args.set]
    questions = json.loads(questions_file.read_text(encoding="utf-8"))
    results_dir.mkdir(parents=True, exist_ok=True)
    out = results_path(results_dir, args.model)
    todo = [q for q in questions if q["id"] not in done_ids(out)][:args.limit]
    print(f"{args.model}: {len(todo)} to run")

    client = agent.make_client(args.model)   # no fallback: every run uses the model under test
    for q in todo:
        ask = lambda q=q: agent.run_agent([{"role": "user", "content": q["question"]}],
                                          client=client, model=args.model, today=TODAY)
        run = ask()
        for _ in range(RETRIES):
            if run["error"] not in ("rate_limit", "provider"):
                break
            time.sleep(RETRY_WAIT_SECONDS)
            run = ask()
        if run["error"] in ("rate_limit", "provider"):
            print(f"{q['id']}: {run['error']} after {RETRIES} retries. Stopping; rerun later to resume.")
            break
        score = scoring.score_run(q, run)
        record = {"id": q["id"], "type": q["type"], "model": args.model, **score,
                  "model_calls": run["model_calls"], "answer": run["answer"], "error": run["error"],
                  "pending_action": run["pending_action"],
                  "steps": [{"tool": s["tool"], "args": s["args"]} for s in run["steps"]]}
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"{q['id']}: {'OK ' if score['correct'] else 'X ' + score['failure']}  "
              f"calls={run['model_calls']}  {score['reason']}", flush=True)
        time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    main()
