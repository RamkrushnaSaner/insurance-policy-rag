# Built with free and open resources

This project answers questions about a health insurance policy using only free and open resources:
- **Models:** open-weight models;
- **Software:** open-source libraries and Postgres;
- **Running:** a free Colab T4 GPU and Neon's free database tier.

It calls no paid API and needs no API key. This page records what that took (the time, the versions, the
experiments, and the ideas that did not work) and what it achieved, with evidence for every number.

How these components handle the policy's cross-references, tables, footnotes and wording is in
[Reading a complex policy](complex_documents.md).

It does **not** claim that the system matches proprietary models: none has been run on the same questions. See
[What this page does not claim](#what-this-page-does-not-claim).

## In short

| | |
|---|---|
| Spend on compute, database and APIs | **none**: Colab's free T4 and Neon's free tier; every model and library is free and open |
| Calendar time | the package from 24 October to 8 December 2026 (about 6.5 weeks), after earlier notebook versions (v2.x, v3.1) |
| Versions | 3.2, 3.3, 3.3.1, 3.4.0, 3.4.1, then v3.5 and v3.6 (the current system); v3.7 in progress |
| Experiments | 14, each written up with its objective, method, result and limitations ([experiments.md](experiments.md)) |
| Questions written and keyed | 963 in 14 question sets (1,075 counting each turn of the follow-up dialogues) |
| Pull requests | 28 before this page: 24 merged (3 of them reverted approaches that missed their criteria), 2 closed unmerged, 2 open and not adopted |
| Tests | 516, run without a GPU |
| Result now | v3.6: 48 of 50 new medium questions fully correct (95% CI 87–99%); 51 of 80 harder development questions (95% CI 53–73%) |

## What it runs on

| Part | Used for | Licence |
|---|---|---|
| [Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B), loaded in 4-bit | writing the answers and the SQL queries | Apache 2.0 |
| [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) | the search vectors (v3.4 onwards) | Apache 2.0 |
| [bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3) | reranking the passages | Apache 2.0 |
| [HHEM-2.1-Open](https://huggingface.co/vectara/hallucination_evaluation_model) | groundedness, in the evaluation only | Apache 2.0 |
| [BGE-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) | the baseline's search vectors | MIT |
| [Mistral-7B-Instruct-v0.3](https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.3) | the earlier v2.x answer model | Apache 2.0 |
| [PostgreSQL](https://www.postgresql.org/about/license) + [pgvector](https://github.com/pgvector/pgvector), hosted on Neon's free tier | the vectors and the numeric tables | PostgreSQL License |
| LangGraph, FAISS, sqlglot, rapidfuzz, text2num, bitsandbytes, tiktoken, pdfplumber, PyYAML | the pipeline, search, SQL checks, reading checks, 4-bit loading, chunking | MIT |
| Transformers, Sentence Transformers, Accelerate, rank_bm25 | running the models, BM25 | Apache 2.0 |
| PyTorch | the models' runtime | BSD-3-Clause |
| NumPy, pandas, SciPy | numbers and statistics | BSD |
| psycopg | the Postgres connection | LGPL-3.0 |
| Google Colab, free tier | a Tesla T4 GPU (16 GB) for every run | free of charge (not open source) |

The models are downloaded from Hugging Face without an account or token. Every run records the models' pinned
revisions and the package versions, and the results folders' `source.json` copy them.

## What it took

**Versions.** Each version was measured before the next one was built. [CHANGELOG.md](../CHANGELOG.md) describes each one.

| Version | Date | What changed | What was measured |
|---|---|---|---|
| v2.x (notebooks) | before October 2026 | a text pipeline with Mistral-7B | 11 of 24 development questions; Qwen3-8B (v3.1) got 17, with 6 fixed and none broken (p = 0.031) |
| 3.2 (the baseline) | 24 Oct 2026 | the system as a package: a chunker from the PDF, BGE-small + BM25 search, bge-reranker, Qwen3-8B with budgeted thinking, the 113-question development set | 79 of 88 on the development set's test split |
| 3.3, 3.3.1 | 29 Oct 2026 | conversation memory, built and evaluated three times | never significantly better, so it is off |
| 3.4.0, 3.4.1 | 3 and 15 Nov 2026 | Qwen3 vectors in Postgres (pgvector) on Neon, and the printed tables as typed tables | 89.4% on the development set and 77.5% on 329 new questions; table questions were its weak point (58%) |
| v3.5 | 16 Nov 2026 | the numeric tables as SQL tables, read with SQL the model writes and code checks | 39 of 80 on the SQL set's core 80 |
| v3.6 (current) | 4 Dec 2026 | the model's reading of the question, checked by code; a footnote only for its rows | 51 of 80 on the core 80; 48 of 50 on new medium questions |
| v3.7 (in progress) | from 4 Dec 2026 | a policy calculator: the policy's rules in a checked file, and an engine | 49 and 50 of 80 so far, so it is not merged |

**Questions.** Every question set was written from the policy and given an answer key with alternative phrasings,
critical errors and the evidence passages. Each key was checked mechanically against the policy text and the tables.
- **The sets:** 14 question sets, 963 questions:
  - the 113-question development set;
  - four fresh sets for v3.4 (329 questions);
  - a 100-question set for the SQL step and two blind SQL sets (62 each);
  - the 127-question SQL set;
  - the 50 medium questions;
  - three sets of follow-up dialogues (105 dialogues, 217 turns);
  - 15 hard questions.
- **Where they are:** five sets are in [`testsets/`](../testsets/). The others quote the policy, so they are private,
  and each results folder records their sha256.

**Pull requests.** 28 before this page. 24 were merged, and three of those reverted earlier merged attempts that missed
their criteria:
- the SQL step's question for a missing detail no longer ending the answer (#11, reverted by #12);
- two versions of table requests checked and built by code (#13 and #15, reverted by #14 and #16). Two were closed unmerged, and two are open and not adopted: fix 2 (#19) and
the calculator in the pipeline (#26). `main` has 75 commits, 50 of them not merges.

**GPU time.** Every run is on one free T4, one question at a time:
- *A fresh run:* the first 80-question development run of v3.5 took 5.5 hours of T4 time in four batches. The live
  test of v3.6 took 1.34 hours for 50 questions, and grading those answers again from the run's reply cache took 3
  minutes.
- *Runs that reuse cached replies* take less (0.4 to 2.5 hours for the later core-80 stages).
- *No total:* the run files are not all kept in one place, so the GPU time is not totalled.

## Working within a free T4

Each limit of the free setup was met with a design choice, and each choice was measured.

| Limit | What was done | Evidence |
|---|---|---|
| 16 GB of GPU memory | Qwen3-8B loaded in 4-bit NF4 (bitsandbytes), next to the embedder and the reranker | peak 9.7 GB per question (v3.6, medium set) |
| Slow generation, about 12 tokens a second | thinking capped at 1,024 tokens, then the model is told to answer; answers cached; sampling seeded from each prompt, so a run can be repeated exactly | identical contexts, prompts and verdicts in three sessions ([experiment 4](experiments.md)) |
| Thinking makes answers slow | thinking off was tried: answers took 9.5 s instead of 47.4 s, but 7 answers were lost and none gained (p = 0.016) | thinking stays on ([experiment 5](experiments.md)) |
| A small model reading printed tables | the three numeric tables became SQL tables. The model writes one query and states the question's words for each value; code checks both; arithmetic is done in code | table questions: 58% correct in v3.4 → 20 of 20 on the medium set and 13 of 14 lookups on the core 80 in v3.6 |
| A small embedding model | BGE-small replaced by Qwen3-Embedding-0.6B, stored in pgvector | dense recall@10 0.955 → 0.993 ([experiment 7](experiments.md)) |
| Colab sessions disconnect | runs in batches; notebooks that resume where they stopped and reuse replies already made | the v3.6 live test resumed after a disconnect with every reply reused |
| GPU memory in the evaluation | groundedness (HHEM) scored one answer at a time; an answer too long for the GPU is left unscored instead of stopping the run | the live test grades 50 answers on the same T4 |
| No budget for an LLM judge | deterministic checks against answer keys, validated against a person's blind labels | agreement kappa 0.52–0.75 ([evaluation.md](evaluation.md)) |
| A shared, free database | read-only logins: one for the app, one that can read only the tables; the live test fingerprints the database before and after | [db/README.md](../db/README.md), [results/live_test_medium50/](../results/live_test_medium50/) |

## What did not work

Not every idea helped. Each one below was built, measured on questions it had not been tuned on (where possible),
and then set aside:

| Idea | Result | Decision |
|---|---|---|
| Thinking off, for speed | 7 answers lost, 0 gained (p = 0.016) | not adopted |
| Conversation memory (three versions) | final run 21 vs 19 of 32 follow-ups (p = 0.73) | off by default |
| A search card for every table row (R1), two rounds | table questions 24 vs 20 on fresh v4, judged by a person (p = 0.29) | not adopted |
| The SQL step's question for a missing detail no longer ending the answer (it added evidence instead) | missed its success criteria on the development set | reverted (#12) |
| Table requests checked and built by code from the model's request (two versions) | missed their criteria; the first got 14 of 36 lookups on the 100-question SQL set | reverted (#14, #16) |
| Ages also as numbers (fix 2) | 46 of 80 on the core 80, against 51 for v3.6 without it | not adopted |
| The policy calculator in the pipeline (two runs) | 49 and 50 of 80, against v3.6's 51 | not merged yet |

## Where it stands

| Question set | Questions | Fully correct | 95% CI |
|---|---|---|---|
| v3.6, new medium questions | 50 | 48 (96.0%) | 87–99% |
| v3.6, the SQL set's core 80 (development: its fixes were found on it) | 80 | 51 (63.8%) | 53–73% |
| v3.4, four fresh sets | 329 | 255 (77.5%) | 73–82% |

The details, and where v3.6 still fails (questions with several readings, table values combined with rules, speed),
are in the [README](../README.md#results).

## What this page does not claim

- **No comparison with proprietary models.** No proprietary model (GPT, Claude, Gemini) has answered these questions,
  so this project makes no claim that it matches them. A fair comparison would give a proprietary model the same
  questions and the same retrieved passages, and grade its answers with the same checks. That has not been run.
- **Hours of work** are not recorded, so the effort is shown here as calendar time, versions, experiments and
  questions, not hours.
- **Total GPU time** is not totalled (above).
- **Other policies, languages and deployed use** have not been measured: every result is for one policy, in English,
  on a Colab T4, one question at a time.
