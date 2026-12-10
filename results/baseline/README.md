# Baseline results

The published numbers for [`configs/default.yaml`](../../configs/default.yaml) on test set `7313dd7571`. The method
is in [docs/evaluation.md](../../docs/evaluation.md).

| File | Contents |
|---|---|
| [`scorecard.md`](scorecard.md) / [`scorecard.csv`](scorecard.csv) | All metrics by split (dev, test, all) |
| [`per_question.csv`](per_question.csv) | One row per question: verdict, first failing stage, issues found, gate, retrieval metrics, groundedness, thinking tokens, seconds |
| [`source.json`](source.json) | The two private run files these were built from (sha256), models, package versions |

**Provenance.**

- **Answers** were generated on 22 October 2026 on Google Colab (Tesla T4) by the v3.1 notebook (Qwen3-8B 4-bit
  with thinking, bge-reranker-v2-m3, chunk file sha256 `74aa551c…`). Timing, tokens per second, peak GPU memory,
  the evidence-removed test and the repeat check are from that run.
- **Verdicts** use the current checks, which correct five false failures and one missed false statement in the v3.1
  checks (v3.1's own checks gave 93/113; [details](../../docs/evaluation.md#validating-the-checks)).
- **Retrieval metrics and groundedness** are from package v3.3 on a T4 on 29 October 2026, which reran retrieval for
  all 113 questions and took the answers from the v3.1 cache: identical contexts and answers, 0 answers generated
  ([`../reproduction/`](../reproduction/)). Groundedness was measured the same way in three separate sessions with the
  same result (0.886).

**Change on 29 October 2026.** Groundedness was first published as 0.851 (33.7% of answers with an unsupported
sentence), the v3.1 notebook's own measurement. That notebook split answers into sentences differently: it cut
"Rs. 15,000" into two sentences and also scored refusal sentences. The package's splitter (which v3.2 introduced, and
which every later run uses) gives **0.886 (28.3%)** on the same answers. Nothing else in these files changed: a fresh
rebuild matched the earlier files in every other column and row.

These files hold scores and question ids only. The questions are in
[`testsets/optima_secure_v3.json`](../../testsets/optima_secure_v3.json). The answers themselves are not published,
because they quote the policy at length.

## Results

**System:** [`configs/default.yaml`](../../configs/default.yaml): bge-small-en-v1.5 + BM25, bge-reranker-v2-m3,
Qwen3-8B 4-bit with thinking (budget 1,024 tokens), 1,500-token context, gate at −5. The chunk file has sha256
`74aa551c…`. **Answers** were generated on 22 October 2026 on Google Colab (Tesla T4) by the v3.1 notebook, then
re-scored with the current checks and test set `7313dd7571`. **Retrieval metrics and groundedness** were measured by
package v3.3 on a T4 on 29 October 2026, which rebuilt the same contexts and took the answers from the cache (timing,
speed and memory are from the generating run). The files above hold the full scorecard and every question.

| | dev (25) | test (88) | all (113) |
|---|---|---|---|
| **Fully correct** | 18/25 = 72.0% (52–86%) | **79/88 = 89.8% (82–95%)** | 97/113 = 85.8% (78–91%) |
| Key-fact recall (answerable) | 0.885 | 0.929 | 0.919 |
| Critical error rate | 4.0% | 1.1% | 1.8% |
| Plan-table values | 13/18 correct, 0 wrong | – | 13/18 correct, 0 wrong |
| Groundedness (HHEM) / answers with an unsupported sentence | 0.862 / 38.1% | 0.892 / 25.6% | 0.886 / 28.3% |
| Figures not in the context | 0% | 0% | 0% |
| Search recall / context recall | 0.952 / 0.889 | 0.989 / 0.932 | 0.980 / 0.922 |
| MRR@10 / context precision | 0.806 / 0.391 | 0.894 / 0.280 | 0.874 / 0.305 |
| Correct abstention | 3/4 | 15/15 | 18/19 |
| False refusal | 4.8% | 4.1% | 4.3% |
| Gate AUROC | 0.619 | 0.952 | |
| Everyday wording, fully correct (answerable) | 6/8 | 14/20 | 20/28 |
| Policy wording, fully correct (answerable) | 9/13 | 50/53 | 59/66 |
| Seconds per answer, median / 95th percentile | 58 / 148 | 46 / 116 | 47 / 131 |
| Thinking tokens, median / budget reached | 418 / 3 | 334 / 5 | 339 / 8 |

Evidence removed: 4/4 answers said the policy text does not show it. Retrieval was identical when repeated (113/113),
and the regenerated answer was identical. There were no pipeline errors, out-of-memory retries or cut-off answers.
Peak GPU memory was 10.26 GB, and the answer model ran at 6.1 tokens/s. The whole run took about 2 hours.

Read the gate AUROC on dev with care: dev has only 4 not-answerable questions.

### The 16 failures

| id | split | wording | first stage | what went wrong |
|---|---|---|---|---|
| X02 | test | everyday | context | The evidence was rank 5 but scored −6.24, below the −5 floor, so it never reached the context (only 708 of 1,500 tokens were used); the model then refused |
| X04 | test | everyday | context | Evidence rank 6, score −5.34, just below the floor; refused |
| FP03 | dev | everyday | context | Evidence rank 26, score −6.65; refused |
| X12 | test | everyday | context | Evidence rank 6 (score −0.97), crowded out of a full context |
| PR02 | test | everyday | context | The right premium row ranked 2nd, but the context filled with other rows; refused |
| G08 | dev | policy | context | A long list: two of its exclusions did not fit in the budget |
| X03 | dev | everyday | retrieval | "Delivery" in the question, "maternity" in the policy: the evidence was not among the candidates |
| AB02 | test | everyday | context | The Protect Benefit section (4.3) was not among the candidates |
| G01 | test | policy | generation | Left out "5 consecutive days" and "economy", and said they were not shown |
| G02 | dev | policy | generation | Left out "irrespective of claims" |
| G09 | dev | policy | generation | Plan comparison: 4 of 14 table values missing |
| C01 | dev | policy | generation | One table value missing (borderline) |
| D05 | test | policy | generation | Left out "sum insured" |
| AB01 | test | policy | generation | Said the Protect Benefit is not shown, though it was in the context |
| X01 | test | everyday | generation | **Critical:** said a waiting period applies "regardless of accidents", but accidents are exempt |
| N04 | dev | policy | generation | **Critical:** answered a question the policy does not cover, instead of declining |

**What the failures point to.** This is an analysis; none of it has been implemented or tested:

- Half of the failures (8) are about retrieval and context, and 7 of those 8 are everyday-wording questions. In
  three of them the evidence was found but scored just below the −5 floor, which was chosen for an earlier reranker.
  Recalibrating the floor on dev data, then testing it on test, is the most direct experiment.
- Another three were crowded out of the context, and one was a search miss caused by vocabulary.
- The generation failures are mostly omissions. Prompt changes might help, but each would need to show a
  significant improvement on test, and with 88 questions only large effects can.
