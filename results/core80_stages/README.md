# Core-80: v3.5, the v3.6 fixes and the v3.7 candidates

**Question.** How did the SQL-table system (v3.5) and each fix after it answer the 80 development questions of the
SQL question set, graded the same way?

**The question set.** `optima_secure_sqlrag_v1` was written on 24 November 2026 for the SQL-table system: 127
questions in six categories, each with an expected behaviour (answer, give every reading, ask, decline, correct a
false premise). Its **core 80** were run and read during development: the v3.6 fixes were found by reading their
answers, so these results are **development results, not results on unseen questions**. The other 47 are held back,
unseen and never run. The questions and keys quote the policy, so they are private; their sha256 are in
[`source.json`](source.json).

| Category | Questions | What it tests |
|---|---|---|
| `numerical_sql` | 14 | a premium, check-up limit or deductible discount, some with a difference or percentage |
| `factual_retrieval` | 17 | a rule from the text |
| `edge_case` | 22 | traps: false premises, unlisted places, values not printed, injections, partial answers |
| `hybrid_sql_rag` | 11 | a table value together with a rule from the text (a discount, an eligibility condition) |
| `missing_information` | 8 | a detail is missing: ask, or give every printed choice |
| `ambiguity` | 8 | the question has several valid readings: give each |

72 questions are answerable; for 8 the policy has no answer and the system must decline.

**Method.** Every stage answered all 80 questions on a Colab T4, in four batches, with its replies generated afresh.
[`scripts/export_core80.py`](../../scripts/export_core80.py) re-grades the saved answers of every stage with this
repository's checks and **answer keys v1.2**, so every stage is graded the same way.
- **v1.1 (24 November):** six general rules found by reading the first core-80 run, such as "a calculation question
  needs only the result it asks for" and "an age in any common phrasing".
- **v1.2 (4 December):** six items made to follow their own written pass and critical rules, found by reading the v3.6
  run.

Each change applies a general rule or the item's own written rule; none was fitted to one answer. Nothing was
generated for this export.

## Result

| Stage | What it is | Run | Fully correct | 95% CI | Critical errors |
|---|---|---|---|---|---|
| `v3.5` | numeric tables as SQL tables, SQL written by the answer model, question check by patterns ([`v35.yaml`](../../configs/experiments/v35.yaml)) | 24 Nov 2026 | 39/80 = 48.8% | 38–60% | 18 |
| `v3.6_fix1` | v3.5 + fix 1: a footnote only for the rows it is printed for | 3 Dec 2026 | 42/80 = 52.5% | 42–63% | 12 |
| `fix2_not_adopted` | fix 1 + fix 2: ages also as numbers (migration 004); **not adopted**, undone | 3 Dec 2026 | 46/80 = 57.5% | 47–68% | 11 |
| `v3.6_fix3_first` | fix 1 + fix 3, first version: the model states the question's words for each value, and code checks them | 3 Dec 2026 | 46/80 = 57.5% | 47–68% | 9 |
| **`v3.6`** | **fix 1 + fix 3, second version: the live system ([`v36.yaml`](../../configs/experiments/v36.yaml))** | 4 Dec 2026 | **51/80 = 63.8%** | **53–73%** | **6** |
| `v3.7_calc1` | v3.6 + the policy calculator, first run (pull request #26, not merged) | 4 Dec 2026 | 49/80 = 61.3% | 50–71% | 2 |
| `v3.7_calc2` | v3.6 + the policy calculator, after fix round 1 (pull request #26, not merged) | 7 Dec 2026 | 50/80 = 62.5% | 52–72% | 4 |

- **v3.5 to v3.6:** 15 questions fixed and 3 broken (McNemar p = 0.008). The fixes were designed from these
  questions, so this shows they did what they were meant to do. It is not a measure on new questions.
- **v3.6 against the calculator (second run):** 14 fixed and 15 broken. Not better on this set, so it has not been
  merged. It has fewer critical errors (4 against 6).
- **Run-to-run variation:** each stage regenerated every reply, so part of each difference is the model answering
  differently. For example, only 7 of 33 regenerated SQL queries were identical between the fix 1 and fix 2 runs.

**v3.6 by category and expected behaviour**

| Category | Fully correct | | Expected behaviour | Fully correct |
|---|---|---|---|---|
| `numerical_sql` | 13/14 | | answer | 39/54 |
| `factual_retrieval` | 14/17 | | decline (not in the policy) | 4/4 |
| `edge_case` | 15/22 | | ask for a missing detail | 4/4 |
| `missing_information` | 5/8 | | correct a false premise | 2/4 |
| `hybrid_sql_rag` | 3/11 | | give every reading | 2/12 |
| `ambiguity` | 1/8 | | answer and admit / flag a conflict | 0/2 |

**Where v3.6's 29 failures started** (the grader's first failing stage):

| Stage | Failures |
|---|---|
| the answer (the evidence was in the context) | 12 |
| the key fact is in neither the policy text nor the rows the SQL step read (another reading the step did not read, or a figure only a calculation gives) | 8 |
| found, but not in the context | 6 |
| search | 2 |
| relevance gate | 1 |

The 6 critical errors are 4 wrong statements or values and 2 figures not in the context.

## How far to trust these numbers

- **Development results:** the fixes were found on these 80 questions, so v3.6's 51/80 is optimistic for new
  questions. The 47 held-back questions have not been run.
- **Precision:** 80 questions give a 95% interval of about ±10 points. One run per stage.
- **The keys and the checks:** the keys were written by the AI assistant that built the system. The checks are rules
  on text. The changed verdicts of v1.1 and v1.2 were read one by one; the other verdicts were not.

## Files

- [`per_question.csv`](per_question.csv): a row per question with its category, expected behaviour, retrieval method,
  whether it is answerable and in everyday wording, and for each stage whether it is fully correct, its critical
  issues and its first failing stage. There is no question, answer or policy text.
- [`source.json`](source.json): each stage's run dates and GPU, and the sha256 of every input (each stage's saved
  records, the keys and the chunk file).

Rebuild with `python scripts/export_core80.py results/core80_stages --keys <core-80 keys v1.2> --chunks <chunk file>
--stage v3.5=<folder>:v36_b ...` (the stage names and folders are in `source.json`).
[`tests/test_published_results.py`](../../tests/test_published_results.py) recomputes the numbers above.
