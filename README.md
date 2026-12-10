# Insurance Policy RAG

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/RamkrushnaSaner/insurance-policy-rag/blob/main/notebooks/colab_quickstart.ipynb)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

This system answers questions about a health insurance policy (HDFC ERGO **my:Optima Secure**) from the policy only.
It searches the policy text, reads the printed tables (premiums, check-up limits, deductible discounts) with SQL, and
cites the sections it used. When the policy does not cover a question, it replies *"Not specified in the provided
policy text."*; when a detail is missing (an age, a city), it asks for it. Everything runs on open models on a free
Colab T4 GPU, with no API keys. The repository also holds the evaluation that measured every version, every experiment
and the published results.

> The answers come from a language model. They can be incomplete or wrong, so check them against the policy wording.
> This project does not give insurance advice.

## Status (December 2026)

| | Configuration | State |
|---|---|---|
| **Current system: v3.6** | [`configs/experiments/v36.yaml`](configs/experiments/v36.yaml) on `main` | Used for every test since 4 December 2026. Not yet released as a version (the package version is still 3.4.1). Needs the database at migration 003 ([`db/`](db/)) |
| In progress: v3.7, the policy calculator | pull request #26, [`configs/experiments/v37.yaml`](https://github.com/RamkrushnaSaner/insurance-policy-rag/blob/v3.7-calculator-step/configs/experiments/v37.yaml) on its branch | The rule file's format and check, and the engine, are on `main`, but not in the pipeline. In the pipeline (the pull request) it scored 49 and 50 of 80 against v3.6's 51 on the development set, so it is not merged |
| Earlier: v3.4 | [`configs/experiments/qwen3_text_tables.yaml`](configs/experiments/qwen3_text_tables.yaml) | The last release (3.4.1), evaluated on 329 new questions. Needs a database with v3.4's data (migration 002), kept on a snapshot branch |
| The baseline | [`configs/default.yaml`](configs/default.yaml) | The first published system and the package default. Needs no database |

**What v3.6 is.**
- **Search:** hybrid search over 187 text chunks, with Qwen3 vectors in Postgres (pgvector) plus BM25. Every printed
  table that is not numeric is among these chunks, as text.
- **The SQL step:** for questions about the three numeric tables, the answer model writes one SQL query. Code checks
  the query and the model's reading of the question, and a read-only login runs it.
- **The answer:** a cross-encoder reranks the passages, a relevance gate refuses when nothing relevant was found, and
  Qwen3-8B answers in 4-bit, after thinking.

[How it works](#how-it-works) has the details.

**Built with free and open resources.** Every model is open-weight, and every library and the database are open
source. Everything runs on Colab's free T4 and Neon's free tier, with no paid API, so there was no spend on compute,
the database or APIs. Getting here took:
- six and a half weeks of the package (24 October to 8 December 2026) after earlier notebook versions;
- seven versions;
- 14 written-up experiments, including seven ideas built, measured and set aside;
- 963 questions written and keyed in 14 sets.

[docs/free_and_open_resources.md](docs/free_and_open_resources.md) records what it took and what it achieved. No
proprietary model has been compared on the same questions, so no claim is made that it matches them.

## Results

**v3.6 answers 48 of 50 new medium-difficulty questions fully correctly** (96%, 95% CI 87–99%), with no critical
error. On 80 harder development questions it answers 51 (64%, 95% CI 53–73%). The development questions include
traps, ambiguous questions and questions that need a table value and a rule together; the fixes of v3.6 were found
on them.

An answer counts as **fully correct** when:
- it contains every key fact;
- it has no critical error (a wrong table value, a known false statement, the wrong yes/no, a figure that is not in
  the context);
- it is not refused, cut off or hedged.

For a question the policy does not answer, it must say so; when the question leaves out a detail the answer needs,
it must ask for it.

| Question set | Questions | Written | Role for v3.6 | Fully correct | 95% CI | Critical errors |
|---|---|---|---|---|---|---|
| **Medium-50** ([results](results/live_test_medium50/)) | 50: 30 text, 20 table | 7–8 Dec 2026 | new, never tuned on | **48 (96.0%)**: text 28/30, table 20/20 | 87–99% | 0 |
| **SQL set, core 80** ([results](results/core80_stages/)) | 80: 14 table lookups, 17 text rules, 22 traps, 11 table value + rule, 8 missing detail, 8 ambiguous | 24 Nov 2026 | development: v3.6's fixes were found on it | **51 (63.8%)** | 53–73% | 6 |

**What works (v3.6).**
- **Table lookups:**
  - *Medium set:* 20 of 20 premium, check-up and deductible questions correct. The SQL step read the expected values
    every time, 14 times with its first query.
  - *Development set:* 13 of 14 table lookups correct.
- **Finding text:** for all 30 text questions of the medium set, every evidence passage was found and reached the
  model.
- **Declining and asking:** all 4 questions the policy does not answer were declined, and all 4 with a missing detail
  were asked back (development set).
- **Fewer critical errors:** 6 on the development set against v3.5's 18 (v3.5 → v3.6: 39 → 51 of 80, 15 fixed, 3
  broken, p = 0.008, on the questions the fixes came from); none on the medium set.
- **Stability:** the answers graded were identical to the live run's (50/50), retrieval repeated identically
  (50/50), and an answer regenerated without the cache was identical.

**Where it fails (v3.6, development set).**
- **Questions with several valid readings:** 2 of 12 got every reading (ambiguous questions: 1 of 8).
- **A table value together with a rule** (a premium after a discount with its conditions, a premium and an
  eligibility rule): 3 of 11.
- **Traps:** 15 of 22, including 2 of 4 false premises corrected.
- **Where the 29 failures started:**
  - 12 in the answer, with the evidence in the context;
  - 8 where the key fact was in neither the text nor the rows the SQL step read (another reading, or a figure only a
    calculation gives);
  - 6 where the evidence was found but not placed in the context;
  - 2 in search and 1 at the relevance gate.
- **Speed:** a median of 75 s per question end to end on a T4 (text 48 s, tables 145 s). Writing the answer takes 59%
  of the time and the SQL step 40% ([details](results/live_test_medium50/#result)).

**Earlier: v3.4 on 329 new questions** (four fresh sets, November 2026). v3.4 answered 255 of 329 = 77.5% fully
correctly (95% CI 73–82%). Table questions were its weak point: 58% correct, against 82% for text questions. The
SQL-table design of v3.5 and v3.6 was built to fix that. The details are in
[docs/final_evaluation.md](docs/final_evaluation.md):

| Question set | Questions | Fully correct | 95% CI | Table questions | Text questions |
|---|---|---|---|---|---|
| Development (tuned on) | 113 | 101 (89.4%) | 82–94% | 6/8 | 76/86 |
| Fresh v1 | 72 | 55 (76.4%) | 65–85% | 6/11 | 41/53 |
| Fresh v2 | 62 | 44 (71.0%) | 59–81% | 5/14 | 33/42 |
| Fresh v3 | 107 | 88 (82.2%) | 74–88% | 18/29 | 63/71 |
| Fresh v4 | 88 | 68 (77.3%) | 67–85% | 20/30 | 40/50 |
| **All fresh** | **329** | **255 (77.5%)** | **73–82%** | **49/84 (58%)** | **177/216 (82%)** |

The sets differ in their questions, difficulty and answer keys, so their numbers are not comparable. In particular,
v3.6 has not been run on v3.4's fresh sets, and v3.4 has not been run on the medium-50 or core-80 sets.

**How far to trust these numbers**

- **The questions:** every question set and its answer keys were written by the AI assistant that built the system,
  and checked mechanically against the policy text and the tables. They are kept private because they quote the
  policy; their fingerprints are in each results folder's `source.json`.
- **The checks:** they are rules that match the answer against an answer key with alternative phrasings. They look
  for the key words, not for what the answer claims. Against a person's blind labels they agreed at kappa 0.52–0.75
  (v3.4's fresh sets). On the medium set, both failures were read one by one: one is a correct answer the key's
  wording did not accept, the other cites a section number that does not exist.
- **How precise:** 50 questions give a 95% interval of about ±6–9 points near 96%, and 80 questions about ±10 points.
  A difference between two systems on one such set has to be large to show.
- **Development results:** v3.6's fixes were found on the core 80, so 51/80 is optimistic for new questions. The 47
  held-back questions of the same set have not been run.
- **Groundedness (HHEM):** it is not usable as a hallucination rate here. On the medium set it flags a sentence in 30
  answers, 29 of which are correct; for v3.4 it flagged 29% of the answers a person judged correct.

### Experiments

| # | Experiment | Result | Decision | Evidence |
|---|---|---|---|---|
| 1 | Baseline on the development set | 79/88 fully correct on its test split | the first published system | [results/baseline/](results/baseline/) |
| 3 | v2.6 (Mistral-7B, text chunks) against v3.1, 24 dev questions | 11 → 17 fully correct, 6 fixed, 0 broken (p = 0.031) | v3 kept | [results/v2_6_vs_v3_1/](results/v2_6_vs_v3_1/) |
| 4 | Reproduction on a T4, three sessions | identical contexts, prompts, verdicts and groundedness each time | – | [results/reproduction/](results/reproduction/) |
| 5 | Thinking off | 72/88: 7 lost, 0 gained (p = 0.016); median 9.5 s instead of 47.4 s | keep thinking on | [results/thinking_off/](results/thinking_off/) |
| 6 | Conversation memory, three runs | never significantly better (final run: 21 vs 19 of 32 follow-ups, p = 0.73) | off by default | [results/memory/](results/memory/) |
| 7 | Qwen3 embeddings from Neon (pgvector), text-only chunks | all evidence in context 64/67 for both embedders; dense recall@10 0.955 → 0.993 | keep Qwen3 | [results/embedder_qwen3/](results/embedder_qwen3/) |
| 8 | Table route (typed tables in Postgres), retrieval | table-only questions with every key fact in context 0/12 → 12/12; nothing lost elsewhere | tables on | [results/table_route_retrieval/](results/table_route_retrieval/) |
| 9 | **Neon + table route, full answers (v3.4)** | 78/88 against 79/88 (5 fixed, 6 broken, p = 1.0); 100/113 overall | **adopted**: not worse, not shown better | [results/neon_tables/](results/neon_tables/) |
| 10 | R1 (a search card for every table row) against v3.4, fresh v3, graded by the checks | 94 vs 88 of 107; table questions 26 vs 18 (p = 0.02); the checks agreed with a person at kappa 0.52, below the 0.7 required | not adopted | [docs/experiments.md](docs/experiments.md#10-r1-table-cards-on-fresh-v3) |
| 11 | R1 against v3.4, final round, fresh v4, the deciding answers judged by a person | table questions 24 vs 20 (6 fixed, 2 broken, p = 0.29); text 42 vs 40 | **not adopted: v3.4 stays** | [docs/experiments.md](docs/experiments.md#11-final-round-r1-against-v34-on-fresh-v4) |
| 12 | **Evaluation of v3.4 on every question set** | 255/329 = 77.5% on new questions; 101/113 on the development set | – | [results/final_evaluation/](results/final_evaluation/) |
| 13 | **SQL tables (v3.5), the v3.6 fixes and the v3.7 calculator on the SQL set's core 80** | v3.5 39/80 (18 critical) → v3.6 51/80 (6 critical): 15 fixed, 3 broken (p = 0.008); fix 2 (ages as numbers) 46/80, not adopted; v3.7 calculator 49 and 50/80 | **v3.6 is the current system**; calculator not merged | [results/core80_stages/](results/core80_stages/) |
| 14 | **Live-system test: v3.6 on 50 new medium questions** | 48/50 = 96.0% (95% CI 87–99%): text 28/30, tables 20/20, no critical error; median 74.6 s per question end to end | – (measurement only) | [results/live_test_medium50/](results/live_test_medium50/) |

Experiment 2 corrected the checks before any of this. [docs/experiments.md](docs/experiments.md) explains each
experiment (objective, method, result, limitations) and lists what has not been run or cannot be verified. Every
result folder names the private run files it was built from (sha256), and
[`tests/test_published_results.py`](tests/test_published_results.py) recomputes the headline numbers from the
published files.

**The 113-question development set.** Experiments 1–9 were measured on it (25 dev and 88 "test" questions). Its
numbers are optimistic, because the whole set was read during development: v3.4 scores 89.4% on it and 77.5% on new
questions. [docs/evaluation.md](docs/evaluation.md) has the baseline's full results and every failure.

**R1 was not adopted (v3.4 era).** R1 added a search card for every row of every printed table (branch
`r1-candidate`). On two fresh sets it removed every failure where a table fact never reached the model, but the gain
in answers was not significant, so v3.4 stayed. v3.5 then replaced the table route with SQL tables.

## How it works

The current system (v3.6):

```mermaid
flowchart LR
  subgraph Offline
    PDF[Policy PDF] --> CF[("187 text chunks: the text and every non-numeric table")]
    PDF --> DB[("Postgres: chunk vectors (pgvector) and the three numeric tables as SQL tables")]
  end
  subgraph "Per question (LangGraph)"
    Q[Question] --> D["Dense search: Qwen3-Embedding vectors from pgvector"]
    Q --> B["BM25"]
    D --> U["Union ordered by RRF + sections named in the question"]
    B --> U
    Q --> S{"SQL step gate: about a premium, a check-up limit or a deductible?"}
    S -- yes --> W["Qwen3-8B writes one SQL query and states the question's words for each value it uses"]
    W --> K["Code checks the query and the reading; a read-only login runs it; arithmetic in code"]
    K -- a detail is missing --> A["Ask the user"]
    K -- rows --> C
    U --> RR["Rerank every candidate: bge-reranker-v2-m3"]
    RR --> C["Context: the rows first, linked and pinned sections, chunks scoring at least -5, at most 1,500 tokens"]
    C --> G{"Rows, or a best score of at least -5?"}
    G -- yes --> L["Qwen3-8B, 4-bit: think up to 1,024 tokens, then answer; figures checked against the context"]
    G -- no --> N["Not specified in the provided policy text."]
  end
  CF --> B
  DB --> D
  DB --> K
```

| Stage | What it does | Code |
|---|---|---|
| Chunking (offline) | Reads the PDF's two-column layout, finds numbered sections, lettered clauses and exclusion codes. v3.6's 187-chunk file and the database load come from a separate, private ingestion bundle; `chunk-pdf` makes the baseline's file | [`ingest/`](src/policy_rag/ingest/) |
| Search | Dense and BM25 legs, fused by reciprocal rank. Dense: [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) vectors read from Postgres (v3.4 onwards) or [BGE-small](https://huggingface.co/BAAI/bge-small-en-v1.5) with FAISS (baseline) | [`retrieval.py`](src/policy_rag/retrieval.py), [`database.py`](src/policy_rag/database.py) |
| SQL step (v3.5 onwards) | A gate (words, or closeness to the tables' reference text) sends table questions to it. The answer model reads a schema card built from the database and replies with one SELECT and its reading of the question, a question for the user, "not in the tables" or "text only". Code checks the SQL (sqlglot: one SELECT, policy tables only, listed functions, no constants, at most 50 rows) and, since v3.6, the reading (the question's own words for every value; names matched with rapidfuzz, numbers with text2num). A login that can read only the tables runs it (5-second timeout). Up to two corrected replies; differences, totals and discounts computed by code; a footnote only for the rows it is printed for | [`sql_step.py`](src/policy_rag/sql_step.py), [`sql_reading.py`](src/policy_rag/sql_reading.py), [`sql_checks.py`](src/policy_rag/sql_checks.py) |
| Reranking | A cross-encoder ([bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3)) scores every candidate | [`reranking.py`](src/policy_rag/reranking.py) |
| Context | The SQL rows first, then the text linked to the tables read, sections whose heading the question names, dependent neighbours ("the list below"), within a token budget | [`context.py`](src/policy_rag/context.py) |
| Gate | Refuses without calling the model when nothing relevant was found and no rows came back | [`pipeline.py`](src/policy_rag/pipeline.py) |
| Generation | [Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B) in 4-bit. It thinks first; at the budget it is told to answer. Sampling is seeded from the prompt, and answers are cached. When the SQL step returned rows, an answer with a figure in neither the context nor the question is replaced by the rows written out | [`generation.py`](src/policy_rag/generation.py), [`prompts.py`](src/policy_rag/prompts.py) |
| Table route (v3.4 only) | Patterns pick the kind of table question, and fixed SQL reads typed tables (migrations 001–002) | [`tables.py`](src/policy_rag/tables.py) |
| Policy calculator (v3.7, not in the pipeline) | The policy's rules in a checked YAML file, and an engine that resolves tiers, ages and columns, applies discounts in order and compares, with no model call | [`calculator/`](src/policy_rag/calculator/) |
| Memory (off) | Rewrites a follow-up into a complete question. Evaluated three times and not adopted ([evaluation](docs/evaluation.md#conversation-memory)) | [`memory.py`](src/policy_rag/memory.py) |
| Evaluation | Deterministic checks, retrieval metrics, [HHEM-2.1-Open](https://huggingface.co/vectara/hallucination_evaluation_model) groundedness, paired statistics, the SQL step's own question set | [`evaluation/`](src/policy_rag/evaluation/) |

[docs/how_it_works.md](docs/how_it_works.md) follows one question through every stage and explains the reasoning
behind each design choice, with the measurements that led to it.

## Quick start

### On Google Colab (free T4 GPU)

Open [`notebooks/colab_quickstart.ipynb`](notebooks/colab_quickstart.ipynb) with the badge above, choose *Runtime →
Change runtime type → T4 GPU* and run the cells. It installs the package, asks for the policy PDF (or your chunk
file), and then lets you ask questions or run the evaluation. It runs the baseline, which needs no database.

### Locally (Linux with a CUDA GPU, about 16 GB)

```bash
git clone https://github.com/RamkrushnaSaner/insurance-policy-rag.git
cd insurance-policy-rag
python -m venv .venv && source .venv/bin/activate
pip install torch                       # the build for your CUDA version: https://pytorch.org/get-started/locally/
pip install -e ".[models,ingest]"

policy-rag chunk-pdf path/to/prospectus.pdf data/policy_chunks.json   # see data/README.md
policy-rag ask "What is the waiting period for pre-existing diseases?"
policy-rag chat                         # ask several questions in a row; /help lists the commands
```

The first answer downloads the models (roughly 20 GB; an estimate, not measured). From Python:

```python
from policy_rag import RAGSystem

rag = RAGSystem.from_config("configs/default.yaml")
r = rag.ask("Is a knee replacement after a road accident covered in the first year?")
r.answer, r.sources, r.route        # the answer, the passages it read, "answer", "no_answer" or "ask"
```

### The current system (v3.6)

v3.6 needs three things that are not in this repository:
- the 187-chunk file at `data/policy_text_chunks_v35.json`;
- a Postgres database at migration 003 holding the policy's load (vectors and numeric tables);
- two read-only logins: the app login in `DATABASE_URL`, and a login in the group `rag_sql` in `SQL_DATABASE_URL`
  ([`db/README.md`](db/README.md)).

The chunk file and the load come from a private ingestion bundle (see [`data/README.md`](data/README.md)). With
them:

```bash
pip install -e ".[models,db]"
policy-rag ask --config configs/experiments/v36.yaml \
    "How much does Optima Secure cost a year for a 28-year-old in Indore, with a Sum Insured of 15 lakh?"
```

[`notebooks/live_system_test_medium50.ipynb`](notebooks/live_system_test_medium50.ipynb) runs v3.6 end to end on
Colab against such a database (read-only), and times and grades it.

## Evaluate and experiment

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
follow-ups in [`testsets/optima_secure_followups.json`](testsets/optima_secure_followups.json) three ways (as typed
without memory, rewritten by memory, and as the complete question) and applies a decision rule fixed in advance. In
three runs memory helped some follow-ups but never significantly (final run: 21 of 32 right with memory, 19 without;
5 fixed, 3 broken), so it is **switched off by default**. The write-up is in
[docs/evaluation.md](docs/evaluation.md#conversation-memory).


[`testsets/optima_secure_hard_questions.json`](testsets/optima_secure_hard_questions.json) has 15 harder questions
(calculations, combined conditions, traps) with expected answers to read side by side. They are not scored
automatically: `policy-rag ask --questions-file testsets/optima_secure_hard_questions.json --out runs/hard.csv`.

To run an experiment, change one thing in a config ([`configs/experiments/`](configs/experiments/)), or override a
setting on the command line, then compare with the baseline on the held-out split:

```bash
policy-rag evaluate --name budget_1536 --set generator.think_budget=1536
policy-rag compare runs/baseline/run.json runs/budget_1536/run.json --splits test
```

`compare` re-scores both runs with the same checks and runs McNemar's exact test on "fully correct", with paired
bootstrap intervals for the other metrics. It then applies the decision rule fixed in the config (`decision`): adopt
only if fully correct is significantly better on test, groundedness and abstention are not worse, and the median
answer time and peak GPU memory stay within budget. Models, prompt templates and whole components can be swapped
through the config; see [docs/extending.md](docs/extending.md).

**The SQL step** has its own question set and command, which score its queries and rows apart from the answers:
`policy-rag evaluate-sql --config configs/experiments/v36_sql_step.yaml --testset <set> --name sql_v36`.

## Project layout

```
insurance-policy-rag/
├── src/policy_rag/
│   ├── config.py          typed configuration (YAML, "extends", --set overrides)
│   ├── corpus.py          chunk files -> documents, sections, chunks (several documents supported)
│   ├── retrieval.py       dense + BM25 search, routed indexes, reciprocal rank fusion
│   ├── reranking.py       cross-encoder reranker
│   ├── context.py         title pinning, neighbour expansion, token budget, passage formatting
│   ├── prompts.py         prompt templates (answer, SQL step, calculator) and the refusal text
│   ├── generation.py      answer model (two-phase thinking), answer cache
│   ├── sql_step.py        the SQL step (v3.5 onwards): gate, schema card, model-written SQL, checks, read-only runs,
│   │                      arithmetic in code, the result block
│   ├── sql_reading.py     v3.6: checks the model's reading of the question (its words for every value)
│   ├── sql_checks.py      v3.5: the question check by patterns (replaced by sql_reading.py in v3.6)
│   ├── calculator/        v3.7 (not in the pipeline): the rule file, its check, the question's details, the engine
│   ├── tables.py          the table route (v3.4): typed tables, fixed SQL, checks, traced values
│   ├── memory.py          conversation memory: follow-up rewriting, conversations
│   ├── chat.py            the interactive chat loop
│   ├── pipeline.py        LangGraph pipeline and the RAGSystem entry point
│   ├── database.py        read-only Postgres session, stored-vector (pgvector) search
│   ├── registry.py        component types selected by name in the config
│   ├── cli.py             the policy-rag command
│   ├── ingest/            PDF -> chunk file for the my:Optima Secure layout
│   └── evaluation/        test set, checks, groundedness, runner, report, statistics, comparison, SQL-step evaluation
├── configs/               default.yaml (the baseline), experiments/ (v3.4, v3.5, v3.6 and the experiment configs),
│                          a two-policy template
├── testsets/              the 113-question development set, follow-up dialogues (44, plus 2 practice sets), 15 hard questions
├── results/               published evidence, scores only: live_test_medium50/ (v3.6 on 50 new medium questions),
│                          core80_stages/ (v3.5 to v3.7 on the SQL set's core 80), final_evaluation/ (v3.4 on every
│                          question set), and one folder per earlier experiment (see results/README.md)
├── db/                    the Postgres + pgvector schema (migrations 001-003; no policy text)
├── scripts/               rebuild results/ from private run files: export_results.py, export_final_evaluation.py,
│                          export_core80.py, export_live_test.py
├── notebooks/             Colab quick start; live_system_test_medium50.ipynb (tests v3.6, read-only)
├── tests/                 516 tests with stand-in components and the published results (no GPU, no downloads;
│                          49 of them need a Postgres, run in CI on one database at migration 002 and one at 003)
├── docs/                  how it works, evaluation method, experiments, final evaluation of v3.4, built with free and
│                          open resources, adding a policy, extending
└── data/                  your chunk file goes here (not in git; see data/README.md)
```

## Several policies

Each chunk file is a document with its own id (`documents` in the config). Section numbers, title pinning and
neighbour expansion are kept separate per document, and a question can be limited to some documents
(`--document <id>`, or `rag.ask(q, documents=[...])`). With more than one document loaded, every passage label starts
with the policy name and the prompt gets one extra rule: answer for the policy the question names, and say which
policy each statement comes from. With a single document the prompt is exactly the published one.
[`configs/two_policies.example.yaml`](configs/two_policies.example.yaml) is a template.

What is **not** there yet:

- a chunker for other PDF layouts (each insurer's documents need their own, writing the same fields; see
  [docs/adding_a_policy.md](docs/adding_a_policy.md));
- a test set for a second policy;
- any evaluation of choosing between policies. All results above are for one policy.

## Hardware and reproducibility

| | |
|---|---|
| GPU | Tested on a Tesla T4 (16 GB, free Colab). v3.6 peaked at 9.7 GB per question on the medium set (Qwen3-8B in 4-bit NF4, the embedder, the reranker; HHEM afterwards); v3.4 at 9.2–9.3 GB; the baseline's published run at 10.3 GB. 4-bit loading needs a CUDA GPU (bitsandbytes). |
| CPU only | Chunking, retrieval-only evaluation, re-scoring and the tests run without a GPU. Generating answers on a CPU is impractically slow. |
| Downloads | Public Hugging Face models on the first run (roughly 20 GB, an estimate); no account or token needed. |
| Same answers again | Sampling is seeded from each prompt, so a prompt gives the same answer on the same hardware and software. On the medium set, v3.6's retrieval repeated identically for all 50 questions, the grading pass reproduced all 50 answers, and an answer regenerated without the cache was identical. Every v3.4 run repeated its search identically (442/442). Other GPUs or library versions may change answers, and a new run of a stage regenerates its replies (core-80 stages differ partly for that reason). |
| Versions | [`requirements-lock.txt`](requirements-lock.txt) lists the exact versions of the baseline's published run. Every run records its packages and pinned model revisions; the results folders' `source.json` copy them. |
| Fingerprints | Every run records the chunk file's sha256, the test-set version and the config. The baseline used chunk file `74aa551c…`, v3.4 the 109-chunk text-only file `f92b0ea2…`, and v3.5 and v3.6 the 187-chunk file `c581c3e7…`. |
| What cannot be rebuilt from this repository | The chunk files of v3.4 and v3.5/v3.6 and their database loads were made by a separate, private ingestion bundle. This repository has the schema ([`db/`](db/)) and the code that reads them, not the loader. The question sets after the development set, and every run file, are private too, because they quote the policy. |

## Limitations

- **One policy evaluated.** The test sets, the checks and the chunker are specific to my:Optima Secure. How well the
  system works on another policy is unmeasured.
- **Questions with several readings, and table values combined with rules.** On the development set, v3.6 gave every
  reading for 2 of 12 such questions and answered 3 of 11 questions that need a table value and a policy rule
  together. Calculations beyond one difference or one discount are not done in code yet: the v3.7 calculator is
  being built for this, and is not merged.
- **Speed.** Thinking and the SQL step make answers slow: a median of 75 s per question on a T4, and about 2.5
  minutes for table questions, of which the SQL step's model calls take a median of 66 s. This is fine for testing,
  but slow for people waiting for a reply.
- **Answers that disown what they found** (measured on v3.4). In 17% of answerable fresh questions, the answer opened
  by saying the policy does not give the answer ([details](docs/final_evaluation.md#5-failure-analysis)). v3.6 has
  not been measured on those sets.
- **Context selection.** Evidence that scores below the reranker floor (−5) is never read, even with budget left.
  The floor was set in v2 for a different reranker and has not been recalibrated. When a question names more than two
  section titles, the two pinned first are chosen by document order, not relevance.
- **Rule-based checks.** The checks match text against answer keys with alternative phrasings. They look for the key
  words, not for what the answer claims, so an answer that denies a key fact in the key fact's own words can pass,
  and a correct answer in other words can fail (one of the two medium-set failures). Against a person's blind labels
  they agreed at kappa 0.52–0.75, depending on the sample.
- **Who wrote the questions.** The question sets and their reference answers were written by the AI assistant from
  the policy. A person judged the deciding answers of the v3.4 final round, not every key.
- **The policy contradicts itself in places**, so some questions have no single right answer:
  - Annexure B's title says coverage is "not available" for non-medical items that Section 4.3 (Protect Benefit)
    pays.
  - The Optima Super Secure premium table prints a Rs. 5 lakh column although Annexure A starts that plan at
    Rs. 10 lakh.
  - Section 10.2 o excludes crutches, while Annexure B lists walking aids among the items the Protect Benefit pays.
- **English only.** Prompts, checks and test questions are all in English. The reading check leaves words it cannot
  read (a number in another language) as a note in the answer.
- **No conversation memory by default.** Rewriting follow-ups into complete questions was built and evaluated three
  times, but it never helped significantly: the rewriter (Qwen3-8B) too often picked the wrong referent for "it" or
  "that". Memory is off, so each question is answered as typed: name what you ask about. A question back from the SQL
  step is the exception: in a conversation, the next message completes the question.

### Not done

These ideas came out of the evaluations and were deliberately not built yet. Each needs its own unseen questions and
rules fixed before it is run.

- **Calculations by code from the question's details** (v3.7, in progress): the model fills in a question's
  details (plan, ages, place, Sum Insured, discounts), and an engine applies the policy's rules from a checked rule
  file. In the pipeline it is not better than v3.6 yet (above).
- **The answer instruction:** apply a general rule that covers the asked case, give every reading of an ambiguous
  question, and correct a false premise outright.
- **Context selection:** the reading budget, the reranker floor and the pinning tie-break above.
- **The checks:** check what an answer asserts, not only which words it contains.
- **Speed:** a faster GPU or serving library, and fewer SQL-step calls for text questions (3 of 30 medium text
  questions went to the SQL model). None of these has been measured.

### What is tuned by hand

Nothing returns a stored answer: every answer is generated from retrieved text or rows read from the database. The
only fixed outputs are the refusal sentence and the notes written by code. Several rules were written by hand for
this document and are applied without being learned:

| Where | What |
|---|---|
| Runtime | The SQL step's gate words for the three numeric tables and its closeness threshold (0.678, set by a fixed rule on dev questions), the SQL checks' allowed functions and row limit, the reading check's number units (lakh, crore, months as years), title-pinning stopwords, the "provided below" pointer rule, thresholds and budgets, and the prompts' scope rules. v3.4 only: the table route's question patterns. The baseline only: the premium-routing patterns |
| Chunker (offline) | Page-layout constants (header/footer bands, column gutter), heading, clause and exclusion patterns, table detection by plan names, MAX/HARD token sizes |
| Evaluation | The test sets, the plan-table checker (plan names, Section 2.1 values) and the evidence-removed question list |

## History

- **v3.7 (in progress, pull request #26):** the policy calculator.
  - *On `main`:* the rule file and its check (`policy-rag check-rules`), the engine (seven operations, no model
    call), and a grader fix (refusals are read without bold markers, used with private answer keys v1.2).
  - *In the pull request:* the calculator step in the pipeline. On the core 80 it scored 49 and 50 of 80, against
    v3.6's 51, so it is not merged.
  - *Also:* the live-system test notebook and its first result. See [CHANGELOG.md](CHANGELOG.md).
- **v3.6 (current system, on `main`, not tagged):** two fixes found on the core 80.
  - *Fix 1:* a printed footnote reaches the answer only for the rows it is printed for.
  - *Fix 3:* the model states the question's words for every value its query uses, and code checks them (prompt
    `sql_v3`), instead of re-reading the question with patterns.
  - *Not adopted:* fix 2 (ages as numbers, migration 004).
  - *Results:* 51/80 on the core 80 (v3.5: 39), and 48/50 on new medium questions.
- **v3.5 (on `main`, not tagged):** the numeric tables (premiums, check-up limits, deductible discounts) as SQL
  tables in their printed layout, read with SQL the answer model writes and code checks.
  - *Other tables:* every other printed table became text chunks (187 in all).
  - *Database:* migration 003, and a login group that can read only the tables.
  - *In the pipeline:* the SQL step, with arithmetic in code. The Neon database moved to v3.5's data on 16 November
    2026.
- **v3.4.1 (the last release):**
  - **Evaluation only; no change to the system.** The checks were repaired (amount abbreviations, unit-less ages,
    word forms, hedged openings).
  - **Final round:** R1 was judged on two fresh question sets and not adopted.
  - **Evaluation of v3.4 on every question set:** [docs/final_evaluation.md](docs/final_evaluation.md).
  - **Repository consolidated:** results, docs and tests updated, and unused experiment configs removed. See
    [CHANGELOG.md](CHANGELOG.md).
- **v3.4.0:** Postgres on Neon: Qwen3 vectors in pgvector over text-only chunks, and the printed tables as typed
  tables answered with fixed SQL. Adopted as not worse than the baseline (experiment 9).
- **v3.3.1:** every experiment was re-verified against its run files. Evidence for each went into `results/`, with
  `scripts/export_results.py` and a test that recomputes the headline numbers. Groundedness was corrected to the
  package's own measurement (0.886).
- **v3.3:** `policy-rag chat`; conversation memory (follow-up rewriting) built and evaluated three times with
  follow-up dialogue test sets and `evaluate-dialogues`, and not adopted, so it is off by default; resuming from a
  saved run. Single questions are handled exactly as in v3.2 (confirmed on a T4).
- **v3.2:** the system as a Python package with configs, a command line, tests and docs. Its answers
  are the same as the v3.1 notebook's. The single-notebook version is in the git history
  ([`insurance_policy_rag_v3_2.ipynb`](https://github.com/RamkrushnaSaner/insurance-policy-rag/blob/e8d1a6136e110ec1b848055882fe16837594b73e/notebooks/archive/insurance_policy_rag_v3_2.ipynb)).
- **v3.1 / v3.2 notebooks:** chunk file from the PDF, the bge-reranker-v2-m3 reranker, Qwen3-8B with budgeted
  thinking, a separate premium index, the 113-question test set with dev/test splits, and HHEM.
- **v2.x:** an earlier text-file pipeline with Mistral-7B, not part of this repository (compared in [docs/evaluation.md](docs/evaluation.md#compared-with-the-v26-baseline)).

## License

The code is released under the [MIT License](LICENSE). The models download from Hugging Face under their own licenses:
bge-small-en-v1.5 (MIT), bge-reranker-v2-m3, Qwen3-8B, Qwen3-Embedding-0.6B and HHEM-2.1-Open (Apache 2.0). The my:Optima Secure policy
document belongs to HDFC ERGO General Insurance Company Limited and is not distributed with this repository. The
development test set contains short phrases quoted from it as answer keys.
