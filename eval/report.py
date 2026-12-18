"""Summarize evaluation results: c/R, Wilson 95%, per type, failures, budget, chart.

    python eval/report.py            # writes eval/results.md and eval/wilson.png
"""

import json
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

RESULTS_DIR = ROOT / "eval" / "results"
N_DAY = 500         # Google AI Studio free tier, requests per day per model (to re-check on the provider page)
TYPES = ("normal", "edge", "clarify")
FAILURES = ("no_tool_call", "wrong_tool", "wrong_argument", "made_up_answer", "api_error")


def load() -> dict[str, list[dict]]:
    runs = {}
    for path in sorted(RESULTS_DIR.glob("*.jsonl")):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if rows:
            runs[rows[0]["model"]] = rows
    return runs


def ci_text(k: int, n: int) -> str:
    lo, hi = scoring.wilson(k, n)
    return f"{k}/{n} = {k / n:.0%} [{lo:.2f}, {hi:.2f}]" if n else "—"


def main() -> None:
    runs = load()
    R = len(json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8")))
    lines = ["# Evaluation results", "",
             f"Evaluation set: R = {R} questions. Each run starts a new conversation. "
             "Interval: Wilson 95% (z = 1.96).", "",
             "| Model | c/R (Wilson 95%) | normal | edge | clarify / no-answer | mean M | R·M vs N_day |",
             "|---|---|---|---|---|---|---|"]
    chart = []
    for model, rows in runs.items():
        k = sum(r["correct"] for r in rows)
        n = len(rows)
        per_type = []
        for t in TYPES:
            sub = [r for r in rows if r["type"] == t]
            per_type.append(ci_text(sum(r["correct"] for r in sub), len(sub)))
        mean_m = sum(r["model_calls"] for r in rows) / n
        budget = f"{R * mean_m:.0f} vs {N_DAY} → {R * mean_m / N_DAY:.1f} days"
        lines.append(f"| `{model}` | {ci_text(k, n)} | {' | '.join(per_type)} | {mean_m:.1f} | {budget} |")
        chart.append((model, k, n))

    lines += ["", "## Failures by type", "", "| Model | " + " | ".join(FAILURES) + " |",
              "|---" * (len(FAILURES) + 1) + "|"]
    for model, rows in runs.items():
        c = Counter(r["failure"] for r in rows if not r["correct"])
        lines.append(f"| `{model}` | " + " | ".join(str(c.get(f, 0)) for f in FAILURES) + " |")

    lines += ["", "## Failed runs", ""]
    for model, rows in runs.items():
        for r in rows:
            if not r["correct"]:
                lines.append(f"- `{model}` {r['id']} ({r['failure']}): {r['reason']}")

    (ROOT / "eval" / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    if chart:
        fig, ax = plt.subplots(figsize=(7, 1.2 + 0.7 * len(chart)))
        for i, (model, k, n) in enumerate(chart):
            lo, hi = scoring.wilson(k, n)
            ax.plot([lo, hi], [i, i], color="tab:blue", lw=3)
            ax.plot(k / n, i, "o", color="tab:blue")
            ax.text(hi + 0.01, i, f"{k}/{n}", va="center")
        ax.set_yticks(range(len(chart)), [m.split("/")[-1] for m, _, _ in chart])
        ax.set_xlim(0, 1.1)
        ax.set_xlabel("accuracy c/R with Wilson 95% interval")
        fig.tight_layout()
        fig.savefig(ROOT / "eval" / "wilson.png", dpi=150)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
