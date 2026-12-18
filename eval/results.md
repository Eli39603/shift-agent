# Evaluation results

Evaluation set: R = 32 questions. Each run starts a new conversation. Interval: Wilson 95% (z = 1.96).

| Model | c/R (Wilson 95%) | normal | edge | clarify / no-answer | mean M | R·M vs N_day |
|---|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 32/32 = 100% [0.89, 1.00] | 14/14 = 100% [0.78, 1.00] | 10/10 = 100% [0.72, 1.00] | 8/8 = 100% [0.68, 1.00] | 1.9 | 61 vs 500 → 0.1 days |
| `gemini-3.5-flash-lite` | 32/32 = 100% [0.89, 1.00] | 14/14 = 100% [0.78, 1.00] | 10/10 = 100% [0.72, 1.00] | 8/8 = 100% [0.68, 1.00] | 2.0 | 63 vs 500 → 0.1 days |

## Failures by type

| Model | no_tool_call | wrong_tool | wrong_argument | made_up_answer | api_error |
|---|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 0 | 0 | 0 | 0 | 0 |
| `gemini-3.5-flash-lite` | 0 | 0 | 0 | 0 | 0 |

## Failed runs

