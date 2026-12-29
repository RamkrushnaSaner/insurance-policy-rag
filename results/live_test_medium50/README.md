# Live-system test: v3.6 on 50 medium questions

**Question.** How does the live system answer new questions of medium difficulty, where does it fail, and how long
does each answer take, end to end?

**System.** `main` at `9721f35` with [`configs/experiments/v36.yaml`](../../configs/experiments/v36.yaml): hybrid search
(Qwen3-Embedding-0.6B vectors in pgvector + BM25) over the 187-chunk text file, the SQL step for the numeric tables
(prompt `sql_v3` with the reading check), bge-reranker-v2-m3, the relevance gate, and Qwen3-8B in 4-bit NF4 with
thinking (budget 1,024 tokens). One Colab T4, one question at a time.

**Method.** [`notebooks/live_system_test_medium50.ipynb`](../../notebooks/live_system_test_medium50.ipynb), run on 8
December 2026.
- **The questions.** 50 new questions written on 7–8 December 2026, after v3.6 was built, and never used to tune it:
  - 30 about the text: 21 rules with their condition, limit or exception, 3 procedures, 3 comparisons and 3 lists;
  - 20 about the printed tables: 10 premium lookups, 4 check-up limits, 4 deductible discounts and 2 premium
    differences.

  *Medium* means one table lookup with three or four conditions, one subtraction between two printed figures, one
  rule with its condition, limit or exception, or two facts from one or two sections. The set has no false premises,
  out-of-scope questions, missing details, multi-step calculations or combined discounts. 21 questions use everyday
  wording.
- **The answer keys.** Written by the AI assistant that built the system and checked mechanically before the run:
  - every evidence passage and key fact is in the chunk file or the printed tables, and every expected table value is
    in the database;
  - the reference answer passes the checks, and wrong answers (a refusal, the question alone, the opposite yes/no, a
    neighbouring table value) fail them;
  - no question repeats an earlier set's (word overlap below 0.8 against 1,025 earlier questions).

  The questions and keys quote the policy, so they are kept private; their sha256 are in
  [`source.json`](source.json).
- **The live run.** Each question went through `rag.pipeline.graph`, the compiled pipeline that `rag.ask()` runs. It
  was streamed node by node, so every stage was timed. The run started with an empty reply cache of its own, so every
  reply was generated and every time is real.
- **The grading.** The project's `Evaluation` (mode `full`) on the same questions, with every reply reused from that
  cache. These are the same checks as in every earlier stage. HHEM groundedness was then scored one answer at a time.
- **Nothing in the live system was changed.**
  - *Logins:* before the run, the notebook confirmed from the database that neither login can insert, update, delete
    or truncate anything in the schemas `rag` and `policy_sql`, or create anything in them.
  - *Fingerprint:* the database was fingerprinted before the run (each table's rows and both schemas' structure). The
    comparison after the run (the notebook's step 13) did not run in this session, because a chart bug stopped step 9;
    the bug is fixed. `source.json` records the comparison's status.
  - *Code and settings:* the code was a fresh clone at the commit, and the settings were the live config's.

## Result

| | Fully correct | 95% CI |
|---|---|---|
| **All questions** | **48/50 = 96.0%** | **87–99%** |
| Text questions | 28/30 = 93.3% | 79–98% |
| Table questions | 20/20 = 100% | 84–100% |
| Everyday wording | 21/21 | |
| Policy wording | 27/29 | |

- **By category:** text rules 21/21, procedures 3/3, comparisons 2/3, lists 2/3; premiums 10/10, check-up limits 4/4,
  deductible discounts 4/4, premium differences 2/2.
- **Errors:** no critical error (no wrong value, row or yes/no, and no figure missing from the context), no refusal, no
  question refused by the gate, no question back from the SQL step, and no pipeline error. Key-fact recall was 0.98.
- **Repeatability:** all 50 answers were identical in the grading pass, and retrieval was identical in its two passes.
  An answer generated again without the cache was identical too.

**The two failures, read one by one** (both checked against the chunk file):
- **M27** (a list, Section 3.3): the answer is correct and complete. The checks failed it because the key's
  alternative wordings for one condition did not include the answer's wording. The key was too narrow.
- **M26** (two facts from two sections): the answer is right on both parts and quotes both clauses. It names the
  clause of the first part with a section number that does not exist in the policy, and the key asked for that
  section's number or title. This is a real citation slip, but not a wrong answer.

So 49 of 50 answers are right in substance, and one of those cites a wrong section number.

**Retrieval**
- **Text questions (30):** search recall 1.00, context recall 1.00, MRR@10 1.00, context precision 0.25. Every
  evidence passage was among the search candidates and reached the answer model. Key facts were in the context for
  0.989 on average; the exception is M12, which was still answered correctly.
- **Table questions (20):** the SQL step answered all 20. It answered 14 with its first reply, 5 after one send-back
  and 1 after two. The expected table values were among the rows it read for all 20: for the two differences, the
  query computed the difference itself. The key figure reached the answer model for all 20.
- **Text questions sent to the SQL model:** 3 of 30. The SQL model replied "text only" twice and "not in the tables"
  once, all three were then answered from the text, and they cost 102 s of model time in all.

**Time** (end to end, from the question to the final answer; all 50 timed with fresh replies)

| | Median | Mean | 90th pct | 95th pct | Max |
|---|---|---|---|---|---|
| All questions | 74.6 s | 96.3 s | 199.8 s | 214.8 s | 325.6 s |
| Text questions | 48.0 s | 53.4 s | 78.2 s | 96.3 s | 123.7 s |
| Table questions | 144.8 s | 160.6 s | 218.1 s | 231.3 s | 325.6 s |

- **Where the time goes:** the answer stage took 58.7% of all time and the SQL step 40.2%; search took 0.5% and
  reranking with the context 0.6%.
- **Median per stage:** the answer stage took 44.2 s for text questions and 60.7 s for table questions. The SQL step
  took 66.3 s for table questions (the SQL model: median 65.9 s, mean 91.1 s, up to 268 s with three replies).
- **The answer model:** about 11.7 tokens per second with thinking and the answer. Median 418.5 thinking tokens; the
  thinking budget was reached 5 times (all 5 answers correct), and no answer was cut off.
- **GPU and throughput:** peak GPU memory 9.7 GB per question, and about 37 questions an hour. The live run took 1.34
  hours.

## How far to trust these numbers

- **Precision:** 50 questions give a 95% interval of 87–99%. A paired comparison of two systems on this set detects
  a difference of about 20 points with 80% power, if a quarter of the answers change between them
  ([`stats.mde`](../../src/policy_rag/evaluation/stats.py)); smaller differences would usually be missed.
- **Difficulty:** this is a medium set, with no trick, unanswerable or multi-step questions. Harder questions are
  measured on the SQL set's core 80 ([`../core80_stages/`](../core80_stages/)): 51/80 for v3.6, on questions its
  fixes were found on.
- **The keys and the checks:** the keys were written by the AI assistant that built the system, and the checks are
  rules on text (see [the main README](../../README.md#results)). Both failures were read; the 48 passes were not
  read one by one.
- **Groundedness (HHEM):** mean 0.76. It flags at least one sentence in 30 answers, 29 of which the checks pass; the
  flagged sentences are mostly rewordings and added remarks. As before, it is not usable as a hallucination rate.
- **One run, one GPU type:** the times are a single run on a Colab T4, with one question at a time. They are not
  timings of a deployed service.

## Files

- [`per_question.csv`](per_question.csv): a row per question with the verdict, issue kinds, retrieval metrics, the
  SQL step's outcome, the stage times, tokens and GPU memory. It holds no question, answer or context text.
- [`source.json`](source.json): the commit, the config and its fingerprint, the models and revisions, the packages,
  the run times, the database-fingerprint status and the sha256 of every private input.

Rebuild with `python scripts/export_live_test.py results/live_test_medium50 --run <the notebook's full_run folder>
--questions <question file> --answer-keys <answer-key file>`.
[`tests/test_published_results.py`](../../tests/test_published_results.py) recomputes the numbers above.
