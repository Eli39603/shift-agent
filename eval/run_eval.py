"""Run the evaluation set on one model. Resumable: finished questions are skipped.

    python eval/run_eval.py --model gemini-3.1-flash-lite [--set heldout] [--limit 10]

Every question runs in a NEW conversation and is scored at once (the drafts it built live in memory).
A question may have earlier messages (`before`): the model under test answers those too, and what it
proposed stays on the screen, as in the app. "Today" is the app's clock (data/meta.json).
Results are appended to eval/results/<model>.jsonl (heldout: eval/results/heldout/).
A 429 or a provider error is retried; if it persists the run stops cleanly and the next run resumes from there.
"""

import argparse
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
import tools  # noqa: E402

os.environ.pop("STORAGE", None)   # the evaluation always runs on the local CSV files, never Supabase

SETS = {"dev": (ROOT / "eval" / "questions.json", ROOT / "eval" / "results"),
        "heldout": (ROOT / "eval" / "heldout.json", ROOT / "eval" / "results" / "heldout")}
CANCEL = "❌ ביטול"             # in `before`: the manager clicks this under the agent's proposal
PAUSE_SECONDS = 12              # after every answer (2-3 calls); keeps Gemini under 15 requests/minute
RETRY_WAIT_SECONDS = 30
RETRIES = 3


def results_path(results_dir: Path, model: str) -> Path:
    return results_dir / (model.replace("/", "__").replace(":", "_") + ".jsonl")


def done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def answer(history: list[dict], screen: str | None, client, model: str) -> dict:
    """One answer, asked again after a 429 or a provider error. Adds how long it took."""
    for retries in range(RETRIES + 1):
        started = time.monotonic()
        run = agent.run_agent(history, client=client, model=model, earlier_steps=agent.on_screen(screen))
        run.update(seconds=round(time.monotonic() - started, 1), retries=retries)
        if run["error"] not in ("rate_limit", "provider") or retries == RETRIES:
            return run
        time.sleep(RETRY_WAIT_SECONDS)


def converse(q: dict, client, model: str) -> dict:
    """Ask a question as the chat screen would. Returns the run of the last message, with `screen` (the
    draft the manager saw before it), `before` (the earlier answers) and the model calls of all of them."""
    history, screen, before = [], None, []
    for text in [*q.get("before", []), q["question"]]:
        if text == CANCEL:
            tools.cancel_draft(screen)
            screen = None
            history.append({"role": "assistant", "content": agent.cancelled_text(None)})
            continue
        history.append({"role": "user", "content": text})
        run = answer(history, screen, client, model)
        run["screen"] = screen
        if run["error"] in agent.API_ERRORS or text == q["question"]:
            break
        history.append({"role": "assistant", "content": run["answer"]})
        screen = agent.proposal(run["steps"], screen) or screen
        before.append({"question": text, **run})
        time.sleep(PAUSE_SECONDS)
    run["before"] = before
    run["model_calls"] += sum(b["model_calls"] for b in before)
    return run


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
        run = converse(q, client, args.model)
        if run["error"] in ("rate_limit", "provider"):
            print(f"{q['id']}: {run['error']} after {RETRIES} retries. Stopping; rerun later to resume.")
            break
        score = scoring.score_run(q, run)
        record = {"id": q["id"], "type": q["type"], "model": args.model, **score,
                  "model_calls": run["model_calls"], "seconds": run["seconds"],
                  "retries": run["retries"] + sum(b["retries"] for b in run["before"]),
                  "before": [{"question": b["question"], "answer": b["answer"]} for b in run["before"]],
                  "answer": run["answer"], "error": run["error"], "pending_action": run["pending_action"],
                  "steps": [{"tool": s["tool"], "args": s["args"]} for s in run["steps"]]}
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"{q['id']}: {'OK ' if score['correct'] else 'X ' + score['failure']}  "
              f"calls={run['model_calls']}  {score['reason']}", flush=True)
        time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    main()
