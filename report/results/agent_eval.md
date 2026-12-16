# Agent evaluation, January 2015

- Provider: openrouter
- Model: `anthropic/claude-sonnet-5.5`
- Served by (as each response reported): `anthropic/claude-sonnet-5.5 via Claude Platform on AWS`
- Run: 2026-12-16T00:39:05 to 2026-12-16T00:41:43

Written by `python -m agent.eval run`; per-question answers, tool calls and errors are in `agent_eval.json`. An error is a question the model's API failed on; it is not counted as a wrong answer.

| Measure | Value |
|---|---|
| Questions | 27 |
| Passed / failed / API errors | 26 / 1 / 0 |
| Accuracy, all questions | 96% (26/27) |
| Accuracy, answered questions | 96% (26/27) |
| Mean tool calls per answered question | 2.9 (max 7, limit reached 0 times) |
| Invalid actions blocked by the rules | 4 |
| Must-reject questions with the alert left unchanged | 4/4 |
| Cause answers citing the previous leg | 8/8 |
| Tokens in / out | 340,634 / 12,853 |

| Kind | Pass | Fail | Error |
|---|---|---|---|
| cause | 8/8 | 0 | 0 |
| legs_back | 5/6 | 1 | 0 |
| lookup | 5/5 | 0 | 0 |
| action | 8/8 | 0 | 0 |

Not passed:

- `legs_back-6` (fail): answered '4'
