# Evaluation

How answers are measured: the checks, the question sets, the metrics, the statistics and decision rule, how the checks
were validated, and how to run and reproduce an evaluation. Results are in the [README](../README.md#results),
[experiments.md](experiments.md) and [`results/`](../results/).

## Approach

Every answer is checked by **deterministic rules** against a hand-written answer key. There is no LLM judge, and no
RAGAS or tracing service. The rules cost nothing to run, give the same verdict every time, and are easy to read
and fix when they are wrong. Their weakness is that they are rules: an answer phrased in a way the key does not
foresee can be scored wrong, and a false statement the key does not foresee can slip through. That is why the
checks themselves are validated against human labels ([below](#validating-the-checks)) and why the per-question
results are published.

## The question sets

| Set | Questions | Where | Used for |
|---|---|---|---|
| Development set `optima_secure_v3` | 113 (25 dev, 88 test) | [`testsets/`](../testsets/) | the baseline to v3.4, experiments 1–9 |
| Follow-up dialogues (final and two practice sets) | 105 dialogues | [`testsets/`](../testsets/) | conversation memory |
| Hard questions | 15 | [`testsets/`](../testsets/) | read, not scored |
| Fresh v1–v4 | 329 | private | v3.4's evaluation on new questions |
| SQL step set, and two blind SQL sets | 100, 62, 62 | private | the SQL step on its own |
| SQL set `optima_secure_sqlrag_v1` | 127 (core 80 run, 47 held back) | private | v3.5 and v3.6 development |
| Medium-50 | 50 | private | the live-system test of v3.6 |

The private sets quote the policy at length, so they are not published; each results folder records their sha256.
The rest of this section describes the development set, the one in this repository.

### The development set

[`testsets/optima_secure_v3.json`](../testsets/optima_secure_v3.json), version `7313dd7571`: 113 questions written
by hand from the policy wording.

| Type | dev | test | all |
|---|---|---|---|
| fact | 3 | 22 | 25 |
| list | 2 | 11 | 13 |
| conditional ("is X covered if Y?") | 4 | 9 | 13 |
| definition | 1 | 7 | 8 |
| comparison (plans, premiums) | 4 | 3 | 7 |
| procedure | 2 | 3 | 5 |
| multi-section | 1 | 3 | 4 |
| partial (the policy answers only part) | 1 | 0 | 1 |
| everyday wording ("paraphrase") | 2 | 15 | 17 |
| false premise | 2 | 3 | 5 |
| out of scope | 3 | 12 | 15 |
| **all** | **25** | **88** | **113** |

32 questions are in everyday wording: the 17 of type "paraphrase" and 15 of other types (6 conditional, 4 out of
scope, 2 multi-section, 1 each false premise, partial and comparison). 19 cannot be answered from the policy
(15 out of scope, 4 false premises). **dev** (25) is for debugging; **test** (88) is the only split on which
a change was adopted or rejected. "Held out" means held out from debugging, not unseen: every answer of the set was
read during development and the table route's patterns were written with it in view, so its scores are optimistic.
New questions are measured in [final_evaluation.md](final_evaluation.md).

Each question has:

- **key facts**, each with alternative phrasings or a regular expression ("24 months", "two years"). A phrase
  without digits also matches other word forms with the small words left out ("pre-authorized" matches
  "pre-authorization", "not available on reimbursement" matches "not available for reimbursement"); figures and
  regular expressions match exactly;
- **evidence anchors**: short phrases that identify the passage holding the answer, matched on words. Retrieval is
  scored for any chunk file of the same PDF, without depending on chunk ids;
- **extra checks** where they apply: plan-table values (3 questions), the expected yes/no (18), the order of steps
  (1), sections of other covers that must not be used (9), known false statements (11), "must say what is not shown"
  (1), and terms that must not occur in the policy for not-answerable questions (20).

Changing any question changes the version hash; runs on different versions are not compared.

### Questions without a single right answer

The policy contradicts itself in places, so some questions have no single right answer:

- Annexure B's title says coverage is "not available" for non-medical items that Section 4.3 (Protect Benefit) pays.
- The Optima Super Secure premium table prints a Rs. 5 lakh column although Annexure A starts that plan at Rs. 10
  lakh.
- Section 10.2 o excludes crutches, while Annexure B lists walking aids among the items the Protect Benefit pays.

## Metrics

| Group | Metric | Definition |
|---|---|---|
| **Primary** | fully correct | All key facts present, no critical error, nothing missing or cut off, and the answer does not open by saying the policy text does not give the answer (a *hedge*; allowed where the right answer itself says a part is not shown). For a not-answerable question: says so within the first two sentences, with no critical error |
| Correctness | key-fact recall | Share of key facts found in the answer |
| | critical error rate | Answers with a wrong table value, a known false statement, another cover's section used, a wrong yes/no, a wrong order, a figure that is not in the context, or an answer to a not-answerable question |
| | list completeness | Key-fact recall on list questions |
| Faithfulness | figures not in the context | Amounts, percentages and durations in the answer that appear in neither the context nor the question ("5 L" and "25k" read as amounts; "N years" accepted when N is an age given without its unit, in the question or in an age column) |
| | citations not in the context | Section numbers cited that the context does not contain |
| | groundedness (HHEM) | Share of answer sentences that [HHEM-2.1-Open](https://huggingface.co/vectara/hallucination_evaluation_model) scores as supported by the context (at 0.5 or above) |
| Retrieval | search recall | Share of evidence passages among the search candidates |
| | context recall | Share of evidence passages in the context the model read |
| | MRR@10 | 1 / rank of the first evidence chunk among the top 10 reranked |
| | context precision | Share of context tokens that belong to evidence chunks |
| Abstention | correct abstention | Not-answerable questions declined |
| | false refusal | Answerable questions refused |
| | gate AUROC | How well the best reranker score separates answerable from not-answerable questions |
| Robustness | everyday-wording gap | Fully correct on policy wording minus fully correct on everyday wording |
| Efficiency | seconds, tokens, peak GPU | Per generated answer; peak memory for the run |

**Stage attribution.** Every problem is tagged with the stage where it started:
*reliability* (pipeline error) > *corpus* (the fact is not in the chunk file) > *retrieval* (not among the
candidates) > *context* (a candidate, but not in the context) > *gate* (refused without the model) > *generation* (in
the context but not, or wrongly, in the answer). The first failing stage points at the component to change.

**Extra tests** in full runs:

- *Evidence removed.* Up to 4 questions are answered again with their evidence taken out of the context. The answer
  should say the policy text does not show it, not fill the gap from memory.
- *Repeat check.* One answer is regenerated without the cache, to test whether generation is deterministic.
- *Retrieval repeat.* Retrieval runs twice for every question, and both results must be identical.

## Statistics and the decision rule

The unit is the question. Two runs are compared on the same questions:

- **Primary test:** McNemar's exact test on "fully correct" (discordant questions only), with a Holm adjustment
  when several candidates are compared with one baseline.
- **Secondary:** paired bootstrap 95% intervals (10,000 resamples) for key-fact recall, critical errors,
  groundedness, hallucination, abstention, context recall and MRR@10.
- **Intervals** for single proportions: Wilson 95%.
- **Power:** 88 test questions detect a difference of about 15 points in fully correct (80% power, assuming a quarter
  of the questions change outcome); 25 dev questions about 27 points. Smaller real improvements will usually show
  as "not significant".

The decision rule was fixed before any results ([`configs/default.yaml`](../configs/default.yaml), `decision`). A
candidate replaces the baseline only if:

1. fully correct is significantly better on the test split (p < 0.05);
2. groundedness, hallucination and abstention are not significantly worse;
3. the median answer takes at most 150 s and peak GPU memory stays at or below 14 GB.

## Validating the checks

Every full run writes `labels_to_fill.csv`: 30 answers stratified by verdict, without the automatic verdict. A
person marks each one as fully correct (1) or not (0); then `policy-rag agreement runs/<name>/run.json labels.csv`
prints Cohen's kappa (target ≥ 0.7) and every disagreement. A check that disagrees for a clear reason gets fixed,
which makes a new checks version, and runs are re-scored.

**Status:** for the 113-question set, this has **not been done with independent labels**. Blind labels by a person
were collected later on the fresh question sets: 30 answers in fresh v3 (kappa 0.52) and 66 in fresh v4 (kappa 0.63;
0.75 on v3.4's 33 answers). See [experiments.md](experiments.md) (10 and 11) and
[final_evaluation.md](final_evaluation.md#9-how-reliable-these-measurements-are). What was done for the 113-question
set:

- During development, all 113 baseline answers were read and judged by hand, not blind. That reading is by the AI
  assistant that wrote the checks, not by an independent person.
- Before the fixes, the v3.1 checks agreed with that reading on 107 of 113 answers (Cohen's kappa 0.80): five correct
  answers had been marked wrong (L04, K04, D02, D03, D07), and one known false statement had been missed (X01). The
  v3.1 checks gave 93/113 (75/88 on test); the corrected checks give 97/113 (79/88).
- The checks were corrected (v3.2) and now agree with that reading on all 113.

### Check corrections (November 2026)

The v3.5 root-cause analysis found three correct answers marked wrong by rules that were too literal. The rules were
corrected for every question of every test set, not for those three:

- **A denied statement is not a stated one.** A known-false pattern does not count when a negation word stands among
  the three words before it in the same clause ("the exclusion does not apply to claims arising from an accident").
  Found by X01.
- **Naming a section to exclude it is not using it.** A citation of another cover's section does not count when its
  clause contains a negation ("does not include the cashless steps (Section 11.2)"). Copying that section's text
  still counts. Found by G05.
- **An amount in lakh or crore matches its digits.** "45 lakh" also matches 45,00,000, 4,500,000 and 4500000, the
  way the v3.5 chunk file prints amounts. Found by T01.

Every saved run was re-scored with the old and the new checks, without generating an answer:

| Run | Fully correct, old checks | New checks | Verdicts changed |
|---|---|---|---|
| v3.5 development run (16 Nov) | 91/113 | 94/113 | G05, X01, T01 |
| v3.4 on the development set | 101/113 | 102/113 | L04: a complete answer that names Section 4.9 only to say its exclusions do not apply |
| v3.4 on fresh v1, v2, v3, v4 | 55, 44, 88, 66 | 55, 44, 88, 66 | none |

Published v3.4 figures are not rewritten: they were measured with the checks of their time (the published fresh v4
figure, 68/88, includes two answers relabelled by a person). Two other v3.5 answers, D03 and X14, state the key fact
in other words; a person's label decides them, not a wider key.

## Running an evaluation

```bash
policy-rag evaluate --name baseline                       # all 113 questions: about 2 hours on a T4
policy-rag evaluate --name baseline --splits dev          # 25 questions
policy-rag evaluate --name retr --mode retrieval          # search, rerank and context only: minutes, no answer model
policy-rag evaluate --name check --mode rescore --rescore-from runs/baseline/run.json   # re-check saved answers
```

Each run writes `runs/<name>/`: `report.md`, `results.csv` (every answer next to its reference),
`scorecard.csv`, `run.json` and `labels_to_fill.csv`. Answers are cached by prompt and generation settings, so
repeating a run, or running a variant that changes only retrieval for some questions, generates only what is new.
`--resume-from` reuses the answers of an earlier session: an `answer_cache.jsonl`, a results zip, or a run's
`run.json` (its records hold every generated answer). The cache keys are the same as the v3.1 notebook's, so its
answers can be reused here.

**Conversation memory** has its own evaluation: `policy-rag evaluate-dialogues --name memory` answers the 44
follow-ups in [`testsets/optima_secure_followups.json`](../testsets/optima_secure_followups.json) three ways (as typed
without memory, rewritten by memory, and as the complete question) and applies a decision rule fixed in advance. In
three runs memory helped some follow-ups but never significantly (final run: 21 of 32 right with memory, 19 without;
5 fixed, 3 broken), so it is **switched off by default**. The write-up is in
[results/memory/](../results/memory/).

To run an experiment, change one thing in a config ([`configs/experiments/`](../configs/experiments/)), or override a
setting on the command line, then compare with the baseline on the held-out split:

```bash
policy-rag evaluate --name budget_1536 --set generator.think_budget=1536
policy-rag compare runs/baseline/run.json runs/budget_1536/run.json --splits test
```

`compare` re-scores both runs with the same checks and runs McNemar's exact test on "fully correct", with paired
bootstrap intervals for the other metrics. It then applies the decision rule fixed in the config (`decision`): adopt
only if fully correct is significantly better on test, groundedness and abstention are not worse, and the median
answer time and peak GPU memory stay within budget. Models, prompt templates and whole components can be swapped
through the config; see [extending.md](extending.md).

**The SQL step** has its own question set and command, which score its queries and rows apart from the answers:
`policy-rag evaluate-sql --config configs/experiments/v36_sql_step.yaml --testset <set> --name sql_v36`.

## Hard questions (not scored)

[`testsets/optima_secure_hard_questions.json`](../testsets/optima_secure_hard_questions.json) has 15 questions
beyond the test set, such as multi-claim calculations, deductibles across a family floater, deadlines with dates
and interacting waiting periods. Each comes with an expected answer for a person to compare. They were only tried in
an early development run under the old single token limit, judged by reading (not by the checks); its outputs were
not kept, so the figures noted then (about 5 of 15 right without thinking and 6 with thinking, 6 answers lost to
cut-off thinking, which led to the thinking budget) **cannot be verified**. They have not been rerun since.
To answer them: `policy-rag ask --questions-file testsets/optima_secure_hard_questions.json --out runs/hard.csv`.

## Reproducing the scores

- **Re-score saved answers** (minutes, CPU): `policy-rag evaluate --name rescored --mode rescore --rescore-from
  <run.json or results zip>`. This needs the run's saved answers, which contain policy text and are not published.
- **Regenerate** (about 2 hours on a T4): `policy-rag evaluate --name baseline`. Within one session, seeded sampling
  gives the same answers. Between sessions it may not: with the same model revision, libraries and GPU type, 10 of 31
  identical prompts got different answers in the v3.4 and v3.5 runs, and 2 changed verdict.
- **Compare a change with its baseline:** load the baseline run's answer cache, `policy-rag evaluate --name candidate
  --resume-from <baseline answer_cache.jsonl>`. A question whose prompt the change did not touch then keeps the
  baseline's answer (and the SQL step its reply), so a verdict can change only where the change reached. Without it,
  a comparison mixes the change with the session-to-session variation.

## Hardware and reproducibility

| | |
|---|---|
| GPU | Tested on a Tesla T4 (16 GB, free Colab). v3.6 peaked at 9.7 GB per question on the medium set (Qwen3-8B in 4-bit NF4, the embedder, the reranker; HHEM afterwards); v3.4 at 9.2–9.3 GB; the baseline's published run at 10.3 GB. 4-bit loading needs a CUDA GPU (bitsandbytes). |
| CPU only | Chunking, retrieval-only evaluation, re-scoring and the tests run without a GPU. Generating answers on a CPU is impractically slow. |
| Downloads | Public Hugging Face models on the first run (roughly 20 GB, an estimate); no account or token needed. |
| Same answers again | Sampling is seeded from each prompt, so a prompt gives the same answer on the same hardware and software. On the medium set, v3.6's retrieval repeated identically for all 50 questions, the grading pass reproduced all 50 answers, and an answer regenerated without the cache was identical. Every v3.4 run repeated its search identically (442/442). Other GPUs or library versions may change answers, and a new run of a stage regenerates its replies (core-80 stages differ partly for that reason). |
| Versions | [`requirements-lock.txt`](../requirements-lock.txt) lists the exact versions of the baseline's published run. Every run records its packages and pinned model revisions; the results folders' `source.json` copy them. |
| Fingerprints | Every run records the chunk file's sha256, the test-set version and the config. The baseline used chunk file `74aa551c…`, v3.4 the 109-chunk text-only file `f92b0ea2…`, and v3.5 and v3.6 the 187-chunk file `c581c3e7…`. |
| What cannot be rebuilt from this repository | The chunk files of v3.4 and v3.5/v3.6 and their database loads were made by a separate, private ingestion bundle. This repository has the schema ([`db/`](../db/)) and the code that reads them, not the loader. The question sets after the development set, and every run file, are private too, because they quote the policy. |
