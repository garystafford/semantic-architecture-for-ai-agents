# ER9 offline preparation

The [credit review demo](../demo/index.html) uses the validated Meridian graph. This study investigates a separate question. How much of the identity queue can we resolve without incorrectly assigning financial records?

**No hosted inference was run.** The LLM adapter, stage-specific inputs, independent checks, and spending guard were implemented and tested offline. All results below come from the conventional control on synthetic data. They cannot establish an LLM benefit.

| Cumulative evidence used by conventional rules |  Original bank |       New bank |
| ---------------------------------------------- | -------------: | -------------: |
| Expanded ER8                                   | 2,947 (11.79%) | 2,944 (11.78%) |
| ER9a names and aliases                         | 2,947 (11.79%) | 2,944 (11.78%) |
| ER9b structured context                        | 2,560 (10.24%) | 2,561 (10.24%) |
| ER9c relationship evidence                     | 2,545 (10.18%) | 2,542 (10.17%) |
| ER9d additional simulated documents            |  2,074 (8.30%) |  2,022 (8.09%) |
| Separate check, ER8 plus documents alone       |  2,322 (9.29%) |  2,255 (9.02%) |

Each cohort has 25,000 groups. The cumulative conventional rules added 1,127 and 1,129 links, respectively. The grader found zero incorrect assignments and zero incorrect released reports. ER9a cleared no additional groups. With the original evidence, even the additional rules through ER9c missed the goal. The extra documents alone crossed it. They use templated synthetic business events from the same generator as the source records, so a parser has an advantage and the apparent accuracy should not be extrapolated to real documents.

## Optional API estimate

[GPT-6 Luna standard short-context rates](https://developers.openai.com/api/docs/models/gpt-6-luna) used for planning were $0.10 per million input tokens, $0.50 per million output tokens, and $0.125 per million input tokens for cache writes. Recheck rates and model availability before any paid work.

| Stage | Maximum planned calls across both banks | Estimated USD |
| ----- | --------------------------------------: | ------------: |
| ER9a  |                                   4,002 |         0.454 |
| ER9b  |                                   4,002 |         0.532 |
| ER9c  |                                   3,159 |         0.440 |
| ER9d  |                                   2,340 |         0.346 |
| Total |                                  13,503 |         1.772 |

This is a workload estimate. Cases already accepted skip later stages. The estimate counts all eligible cases at each stage and uses measured JSON request sizes divided by three bytes per token plus 128 framing tokens and 90 output tokens. That projects 11.64M input and 1.22M output tokens. The more conservative local reservation totals $7.18 rounded up. It accounts for one token per input byte plus 1,024 framing tokens at the write rate and up to 256 output tokens. This is a client-side guard, not a provider billing guarantee. No budget was authorized. No keys were created.

## Evidence and reproducibility

The [protocol](er9-protocol.md) defines the comparisons. Existing ER0–ER8 files were checked before and after. The new synthetic cohort uses seed 902109. During offline test development a mock candidate used the wrong field name and the all-orphan test exposed a zero denominator. Both were fixed before the control run. The full suite passed 64 tests. Evidence is retained locally under `output/er-study/er9-offline/`, including `estimate.json`, `comparison.csv`, payload inputs, control decisions, grader results, timings and hashes. The hosted adapter has only been tested with simulated responses.

To reproduce the offline controls with the saved v1 and v2 results, run from the repository root with the five source services available. The first command is only for a checkout without the validation folder. Use a new output name for the second.

```bash
.venv/bin/python -m esi.linkage.er9_baseline output/er-study/er9-validation
.venv/bin/python -m esi.linkage.er9 prepare output/er-study/er9-repeat
```

The separate hosted mode requires an existing API key, a frozen preparation directory and an explicitly approved dollar budget. It has no automatic retries. An interrupted run retains its reservations and partial decisions. Do not resubmit ambiguous requests. Any comparison with the LLM must be made against the same conventional evidence and independently verified labels.
