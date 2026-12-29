# Insurance Policy RAG

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/RamkrushnaSaner/insurance-policy-rag/blob/main/notebooks/colab_quickstart.ipynb)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

This system answers questions about a health insurance policy (HDFC ERGO **my:Optima Secure**) from the policy
alone.
- **Text:** it searches the policy's text.
- **Tables:** it reads the printed premium, check-up and deductible tables with SQL, which code checks.
- **Answers:** it cites the sections it used. When the policy has no answer, it says so; when a detail is missing (an
  age, a city), it asks for it.

It runs on open models on a free Colab T4 GPU, with no paid API. The repository also holds the evaluation behind
every published number.

> The answers come from a language model. They can be incomplete or wrong, so check them against the policy wording.
> This project does not give insurance advice.

## Status

| Version | Configuration | State |
|---|---|---|
| **v3.6, current** | [`configs/experiments/v36.yaml`](configs/experiments/v36.yaml) | In use since 4 December 2026; the live-system test of 8 December ran it. It needs the database at migration 003 ([`db/`](db/)). It is not released yet: the package version is 3.4.1 |
| v3.7, in progress | pull request [#26](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/26) | The policy calculator. Not merged: it is not better than v3.6 on the development set yet |
| v3.4.1, last release | [`configs/experiments/qwen3_text_tables.yaml`](configs/experiments/qwen3_text_tables.yaml) | Evaluated on 329 new questions ([report](docs/final_evaluation.md)) |
| Baseline | [`configs/default.yaml`](configs/default.yaml) | Needs no database. The quick start uses it |

## Results

| Question set | Questions | Fully correct | 95% CI | Notes |
|---|---|---|---|---|
| **v3.6, new medium questions** ([evidence](results/live_test_medium50/)) | 50 | **48 (96%)**: text 28/30, tables 20/20 | 87–99% | never tuned on; no critical error |
| **v3.6, SQL set core 80** ([evidence](results/core80_stages/)) | 80 | **51 (64%)** | 53–73% | development questions: v3.6's fixes were found on them |
| v3.4, four fresh sets ([report](docs/final_evaluation.md)) | 329 | 255 (77.5%) | 73–82% | the earlier system |

An answer is **fully correct** when:
- it gives every key fact;
- it makes no critical error: no wrong value, no false statement, no wrong yes/no and no figure missing from the
  context;
- it is not refused or hedged.

It must also decline when the policy has no answer, and ask when a detail is missing. The sets differ in their
questions and difficulty, so their numbers are not comparable.

**Where v3.6 is strong**
- *Table lookups:* 20 of 20 on the new questions, and 13 of 14 on the development set.
- *Finding text:* every evidence passage reached the model for all 30 new text questions.
- *Declining and asking* (development set): 4 of 4 questions the policy cannot answer were declined, and 4 of 4 with
  a missing detail were asked back.

**Where it fails**
- *Several valid readings:* it gives every reading for only 2 of 12 such questions.
- *A table value combined with a rule:* 3 of 11.
- *Traps:* 15 of 22.
- *Speed:* a median of 75 s per question on a T4, and 145 s for table questions.

**How far to trust the numbers**
- *The keys:* the AI assistant that built the system wrote the questions and the answer keys.
- *The checks:* they are rules, and agreed with a person's blind labels at kappa 0.52–0.75.
- *Precision:* 50 questions give a 95% interval of 87–99% around the 96%.

[docs/experiments.md](docs/experiments.md) has every experiment and its decision.

## How it works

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

- **Search:** dense search over Qwen3-Embedding vectors (stored in Postgres with pgvector), plus BM25.
- **The SQL step:** a table question goes to the SQL step. Qwen3-8B writes one query and names the words of the
  question it used for each value. Code checks both, and a read-only login runs the query. Arithmetic is done in
  code.
- **Ranking:** a cross-encoder reranks the passages.
- **The gate:** it refuses when nothing relevant was found.
- **The answer:** Qwen3-8B, loaded in 4-bit, thinks within a 1,024-token budget, then answers from the rows and
  passages it was given.

[docs/how_it_works.md](docs/how_it_works.md) follows one question through every stage.

## Quick start

**On Google Colab (free T4 GPU).** Open [`notebooks/colab_quickstart.ipynb`](notebooks/colab_quickstart.ipynb) with
the badge above, choose *Runtime → Change runtime type → T4 GPU*, and run the cells. It runs the baseline, which
needs no database.

**Locally** (Linux with a CUDA GPU, about 16 GB):

```bash
git clone https://github.com/RamkrushnaSaner/insurance-policy-rag.git
cd insurance-policy-rag
python -m venv .venv && source .venv/bin/activate
pip install torch                       # the build for your CUDA version: https://pytorch.org/get-started/locally/
pip install -e ".[models,ingest]"

policy-rag chunk-pdf path/to/prospectus.pdf data/policy_chunks.json   # see data/README.md
policy-rag ask "What is the waiting period for pre-existing diseases?"
policy-rag chat                         # several questions in a row; /help lists the commands
```

From Python:

```python
from policy_rag import RAGSystem

rag = RAGSystem.from_config("configs/default.yaml")
r = rag.ask("Is a knee replacement after a road accident covered in the first year?")
r.answer, r.sources, r.route        # the answer, the passages it read, "answer", "no_answer" or "ask"
```

The first answer downloads the models (roughly 20 GB, an estimate).

**The current system (v3.6)** needs three things that are not in this repository:
- the 187-chunk file `data/policy_text_chunks_v35.json`;
- a Postgres database at migration 003 holding the policy's load;
- two read-only logins, set as `DATABASE_URL` and `SQL_DATABASE_URL` ([`db/README.md`](db/README.md)).

The chunk file and the load come from a private ingestion bundle ([`data/README.md`](data/README.md)). With them:

```bash
pip install -e ".[models,db]"
policy-rag ask --config configs/experiments/v36.yaml \
    "How much does Optima Secure cost a year for a 28-year-old in Indore, with a Sum Insured of 15 lakh?"
```

[`notebooks/live_system_test_medium50.ipynb`](notebooks/live_system_test_medium50.ipynb) tests v3.6 end to end on
Colab, read-only.

## Evaluate

```bash
policy-rag evaluate --name baseline                       # the 113-question development set: about 2 hours on a T4
policy-rag evaluate --name retr --mode retrieval          # search, rerank and context only: minutes
policy-rag compare runs/baseline/run.json runs/candidate/run.json --splits test   # paired test and decision rule
```

[docs/evaluation.md](docs/evaluation.md) covers how answers are checked, the metrics and statistics, the separate
evaluations of the SQL step and of conversation memory, and how to reproduce a run.

## Documentation

| Document | What it covers |
|---|---|
| [How it works](docs/how_it_works.md) | Every stage, the reasoning behind each design choice, and what is set by hand |
| [Evaluation](docs/evaluation.md) | How answers are checked, the metrics, the statistics and decision rule, running and reproducing an evaluation |
| [Experiments](docs/experiments.md) | Every experiment (objective, method, result, decision), what has not been run, and ideas not yet built |
| [v3.4 evaluation](docs/final_evaluation.md) | The last release, on 329 new questions (the earlier system) |
| [Reading a complex policy](docs/complex_documents.md) | How the system handles cross-references, tables, footnotes and everyday wording, with the evidence and what still fails |
| [Built with free and open resources](docs/free_and_open_resources.md) | The open stack and its licences, and what the project took |
| [Lessons learned](docs/lessons_learned.md) | The ten most important lessons from building the system, in plain language for beginners, with the evidence for each |
| [Adding a policy](docs/adding_a_policy.md) | A chunk file, a config, a test set and a rule file for another policy; several policies at once |
| [Extending](docs/extending.md) | Swapping a model, adding a component, running the tests |
| [Results](results/README.md) | The published evidence (scores only) behind every number, and how to rebuild it |
| [Changelog](CHANGELOG.md) | Every version |

## Project layout

```
src/policy_rag/      the package: search, reranking, context, the SQL step, generation, the pipeline, the CLI
  evaluation/        checks, metrics, groundedness, statistics, the runners
  ingest/            PDF -> chunk file (my:Optima Secure layout)
  calculator/        v3.7's rule file and engine (not in the pipeline yet)
configs/             default.yaml (the baseline) and experiments/ (v3.4, v3.5, v3.6, experiment configs)
db/                  the Postgres + pgvector schema (migrations 001-003)
testsets/            the public question sets (113 development questions, follow-up dialogues, hard questions)
results/             published evidence, scores only
notebooks/           Colab quick start; the live-system test
scripts/             rebuild results/ from the private run files
tests/               516 tests, no GPU needed (49 need a Postgres)
docs/                the documentation above
```

## Limitations

- **One policy, in English.** The question sets, the checks and the chunker are specific to my:Optima Secure.
  Another policy is unmeasured.
- **Harder questions.** Several valid readings, table values combined with rules, and calculations beyond one
  difference or discount are weak points (above). The v3.7 calculator is being built for the calculations.
- **Speed.** Thinking and the SQL step make answers slow on a T4. That is fine for testing, but slow for live use.
- **The evaluation.** The questions and keys were written by the AI assistant, and the checks match words, not
  claims. One of the two medium-set failures is a correct answer that the key's wording did not accept.
- **Context selection.** Evidence that scores below the reranker floor (−5) is never read. The floor was set for an
  earlier reranker and has not been recalibrated.
- **The policy contradicts itself in places** (for example on walking aids, and on the smallest Sum Insured of Optima
  Super Secure), so some questions have no single right answer.
- **No conversation memory.** It was evaluated three times and never helped significantly, so each question is
  answered as typed. The exception is a question back from the SQL step, which the next message completes.

## Built with free and open resources, for a complex document

Every model is open-weight, and every library and the database are open source. Everything runs on Colab's free T4
and Neon's free tier, with no spend on compute, the database or APIs.

A policy rarely answers a question in one place: an answer often needs a cover, an exclusion, a waiting period and a
table from different sections. How the system handles that:

| Difficulty | What the system does | Result |
|---|---|---|
| Clauses that point to other sections (49 of the 187 chunks name another section or an annexure) | Sections named in the question, neighbouring passages and the text linked to a table are read together | every evidence passage reached the model for 30 of 30 new text questions (v3.6) |
| Everyday words against the policy's terms | Search by meaning (Qwen3 vectors in pgvector) and by exact words (BM25), then a reranker | 21 of 21 new everyday-wording questions correct (v3.6) |
| 2,912 printed premium figures, and two smaller numeric tables | SQL tables: the model writes the query and states its reading of the question; code checks both and does the arithmetic | table questions: 58% correct in v3.4 → 20 of 20 in v3.6 (two sets of new questions) |
| Footnotes for some rows only; lakh and crore; cities and tiers | Footnotes kept only with their rows; the model's reading checked by code | 39 → 51 of 80 development questions, critical errors 18 → 6 (v3.5 → v3.6) |
| Questions the policy does not answer | A relevance gate and a refusal rule | 29 of 29 declined (v3.4, new questions) |

[Reading a complex policy](docs/complex_documents.md) covers each difficulty, its evidence and what still fails.
[Built with free and open resources](docs/free_and_open_resources.md) covers the stack, its licences and the effort
behind it. No proprietary model has answered the same questions, so no comparison with one is claimed.

## Lessons learned

[Lessons learned](docs/lessons_learned.md) gives the ten most important lessons from building this system, written
in plain language for beginners. Each says what we expected, what happened (with the number), what we do now, and
what to try in your own project. Five of them:

- **Most wrong answers were not the model's fault.** In v3.4, 42 of 76 failures on new questions happened before the
  model saw the evidence.
- **Tables are not text.** Table questions went from 58% correct with search and hand-written patterns (v3.4) to 20 of
  20 with SQL the model writes and code checks (v3.6), on new questions.
- **Your score depends on the questions you ask.** v3.4 scored 89.4% on the questions it was tuned on, and 77.5% on
  new ones.
- **Check the checker.** The automatic grader marked correct answers wrong, and once passed a wrong answer that used
  the key's words in the sentence that denied them.
- **Decide by a rule written before you look.** A candidate that did better in two rounds was not adopted, because it
  missed the rule fixed in advance.

## License

The code is released under the [MIT License](LICENSE). The models download from Hugging Face under their own
licences: bge-small-en-v1.5 (MIT); bge-reranker-v2-m3, Qwen3-8B, Qwen3-Embedding-0.6B and HHEM-2.1-Open (Apache
2.0). The my:Optima Secure policy document belongs to HDFC ERGO General Insurance Company Limited and is not
distributed with this repository. The development question set quotes short phrases from it as answer keys.
