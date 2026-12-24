"""Summarize evaluation results: c/R, Wilson 95%, per type, failures, budget, chart.

    python eval/report.py            # writes eval/results.md and eval/wilson.png

Two sets: the development set (questions.json, used while fixing the agent) and the held-out set
(heldout.json, never used to choose a fix). The held-out number is the honest one. When each was
written and run: eval/README.md.
"""

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
import scoring  # noqa: E402

SETS = {"Development set": (ROOT / "eval" / "questions.json", ROOT / "eval" / "results"),
        "Held-out set": (ROOT / "eval" / "heldout.json", ROOT / "eval" / "results" / "heldout")}
N_DAY = 500         # Google AI Studio free tier: requests per day per model (re-check on the provider page)
TYPES = ("normal", "edge", "clarify")
FAILURES = ("no_tool_call", "wrong_tool", "wrong_argument", "made_up_answer", "api_error")


def load(results_dir: Path) -> dict[str, list[dict]]:
    runs = {}
    for path in sorted(results_dir.glob("*.jsonl")):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if rows:
            runs[rows[0]["model"]] = rows
    return runs


def ci_text(k: int, n: int) -> str:
    lo, hi = scoring.wilson(k, n)
    return f"{k}/{n} = {k / n:.0%} [{lo:.2f}, {hi:.2f}]" if n else "—"


def section(title: str, questions: Path, runs: dict[str, list[dict]]) -> list[str]:
    r_total = len(json.loads(questions.read_text(encoding="utf-8")))
    lines = [f"## {title} (R = {r_total})", "",
             "| Model | c/R (Wilson 95%) | normal | edge | clarify / no-answer | mean M | R·M vs N_day "
             "| median seconds | asked again |",
             "|---|---|---|---|---|---|---|---|---|"]
    for model, rows in runs.items():
        k, n = sum(r["correct"] for r in rows), len(rows)
        per_type = [ci_text(sum(r["correct"] for r in rows if r["type"] == t),
                            sum(r["type"] == t for r in rows)) for t in TYPES]
        mean_m = sum(r["model_calls"] for r in rows) / n
        budget = f"{r_total * mean_m:.0f} vs {N_DAY}"
        lines.append(f"| `{model}` | {ci_text(k, n)} | {' | '.join(per_type)} | {mean_m:.1f} | {budget} "
                     f"| {statistics.median(r['seconds'] for r in rows):.1f} | {sum(r['retries'] for r in rows)} |")
    lines += ["", "| Model | " + " | ".join(FAILURES) + " |", "|---" * (len(FAILURES) + 1) + "|"]
    for model, rows in runs.items():
        c = Counter(r["failure"] for r in rows if not r["correct"])
        lines.append(f"| `{model}` | " + " | ".join(str(c.get(f, 0)) for f in FAILURES) + " |")
    failed = [f"- `{m}` {r['id']} ({r['failure']}): {r['reason']}" for m, rows in runs.items()
              for r in rows if not r["correct"]]
    return lines + ["", *(failed or ["No failed runs."]), ""]


def chart(results: dict[str, dict[str, list[dict]]]) -> None:
    models = sorted({m for runs in results.values() for m in runs})
    if not models:
        return
    fig, ax = plt.subplots(figsize=(7.5, 1.4 + 0.8 * len(models)))
    for j, (title, runs) in enumerate(results.items()):
        for i, model in enumerate(models):
            if model not in runs:
                continue
            rows = runs[model]
            k, n = sum(r["correct"] for r in rows), len(rows)
            lo, hi = scoring.wilson(k, n)
            y = i + (0.15 if j else -0.15)
            color = ("tab:blue", "tab:orange")[j]
            ax.plot([lo, hi], [y, y], color=color, lw=3, label=title if i == 0 else None)
            ax.plot(k / n, y, "o", color=color)
            ax.text(1.02, y, f"{k}/{n}", va="center", fontsize=9)
    ax.set_yticks(range(len(models)), models)
    ax.set_xlim(0, 1.12)
    ax.set_xlabel("accuracy c/R with Wilson 95% interval")
    ax.legend(loc="lower left", fontsize=8)
    fig.tight_layout()
    fig.savefig(ROOT / "eval" / "wilson.png", dpi=150)


def main() -> None:
    results = {title: load(d) for title, (_q, d) in SETS.items()}
    lines = ["# Evaluation results", "",
             "Each question runs in a new conversation, temperature 0, no fallback. Interval: Wilson 95%. "
             "M = model calls per question, with its earlier messages; R·M = calls for one full run, against the "
             f"free daily quota N_day = {N_DAY}. Median seconds: from the question to the answer. Asked again: "
             "after a 429, a provider error or no answer in time. Method and iterations: `eval/README.md`.", ""]
    for title, (questions, _d) in SETS.items():
        lines += section(title, questions, results[title])
    (ROOT / "eval" / "results.md").write_text("\n".join(lines), encoding="utf-8")
    chart(results)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
