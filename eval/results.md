# Evaluation results

Each question runs in a new conversation, temperature 0, no fallback. Interval: Wilson 95%. M = model calls per question, with its earlier messages; R·M = calls for one full run, against the free daily quota N_day = 500. Median seconds: from the question to the answer. Asked again: after a 429, a provider error or no answer in time. Method and iterations: `eval/README.md`.

## Development set (R = 44)

| Model | c/R (Wilson 95%) | normal | edge | clarify / no-answer | mean M | R·M vs N_day | median seconds | asked again |
|---|---|---|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 44/44 = 100% [0.92, 1.00] | 19/19 = 100% [0.83, 1.00] | 15/15 = 100% [0.80, 1.00] | 10/10 = 100% [0.72, 1.00] | 2.2 | 95 vs 500 | 2.0 | 9 |
| `gemini-3.5-flash-lite` | 43/44 = 98% [0.88, 1.00] | 19/19 = 100% [0.83, 1.00] | 15/15 = 100% [0.80, 1.00] | 9/10 = 90% [0.60, 0.98] | 2.2 | 96 vs 500 | 2.2 | 4 |

| Model | no_tool_call | wrong_tool | wrong_argument | made_up_answer | api_error |
|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 0 | 0 | 0 | 0 | 0 |
| `gemini-3.5-flash-lite` | 0 | 0 | 0 | 1 | 0 |

- `gemini-3.5-flash-lite` c04 (made_up_answer): no clarifying question

## Held-out set (R = 18)

| Model | c/R (Wilson 95%) | normal | edge | clarify / no-answer | mean M | R·M vs N_day | median seconds | asked again |
|---|---|---|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 18/18 = 100% [0.82, 1.00] | 7/7 = 100% [0.65, 1.00] | 7/7 = 100% [0.65, 1.00] | 4/4 = 100% [0.51, 1.00] | 2.2 | 40 vs 500 | 2.6 | 1 |
| `gemini-3.5-flash-lite` | 18/18 = 100% [0.82, 1.00] | 7/7 = 100% [0.65, 1.00] | 7/7 = 100% [0.65, 1.00] | 4/4 = 100% [0.51, 1.00] | 2.2 | 40 vs 500 | 1.9 | 1 |

| Model | no_tool_call | wrong_tool | wrong_argument | made_up_answer | api_error |
|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 0 | 0 | 0 | 0 | 0 |
| `gemini-3.5-flash-lite` | 0 | 0 | 0 | 0 | 0 |

No failed runs.
