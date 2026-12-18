# Evaluation results

Each question runs in a new conversation, temperature 0, no fallback. Interval: Wilson 95%. M = model calls per question; R·M = calls for one full run, against the free daily quota N_day = 500. Method and iterations: `eval/README.md`.

## Development set (R = 32)

| Model | c/R (Wilson 95%) | normal | edge | clarify / no-answer | mean M | R·M vs N_day |
|---|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 32/32 = 100% [0.89, 1.00] | 14/14 = 100% [0.78, 1.00] | 10/10 = 100% [0.72, 1.00] | 8/8 = 100% [0.68, 1.00] | 1.9 | 61 vs 500 |
| `gemini-3.5-flash-lite` | 32/32 = 100% [0.89, 1.00] | 14/14 = 100% [0.78, 1.00] | 10/10 = 100% [0.72, 1.00] | 8/8 = 100% [0.68, 1.00] | 2.0 | 63 vs 500 |

| Model | no_tool_call | wrong_tool | wrong_argument | made_up_answer | api_error |
|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 0 | 0 | 0 | 0 | 0 |
| `gemini-3.5-flash-lite` | 0 | 0 | 0 | 0 | 0 |

No failed runs.

## Held-out set (R = 12)

| Model | c/R (Wilson 95%) | normal | edge | clarify / no-answer | mean M | R·M vs N_day |
|---|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 12/12 = 100% [0.76, 1.00] | 4/4 = 100% [0.51, 1.00] | 4/4 = 100% [0.51, 1.00] | 4/4 = 100% [0.51, 1.00] | 1.9 | 23 vs 500 |
| `gemini-3.5-flash-lite` | 12/12 = 100% [0.76, 1.00] | 4/4 = 100% [0.51, 1.00] | 4/4 = 100% [0.51, 1.00] | 4/4 = 100% [0.51, 1.00] | 1.8 | 22 vs 500 |

| Model | no_tool_call | wrong_tool | wrong_argument | made_up_answer | api_error |
|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 0 | 0 | 0 | 0 | 0 |
| `gemini-3.5-flash-lite` | 0 | 0 | 0 | 0 | 0 |

No failed runs.
