# Changelog

## Unreleased: v3.7, the policy calculator (in progress)

The calculator is meant to answer calculation questions with code instead of model-written SQL. The model fills in a
question's details (plan, places, ages, Sum Insured, discounts), and an engine applies the policy's rules from a
checked rule file.

- **The rule file and its check** ([#23](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/23), [#24](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/24); `policy-rag check-rules`,
  [docs](docs/adding_a_policy.md#4-a-rule-file-for-the-policy-calculator-v37)).
  - *What it holds:* the policy's rules in one YAML file per policy: tiers, entry ages, Sum Insured options,
    discounts, check-up limits and the deductible. Each rule has its section, a status and the policy's own words.
  - *The check:* `check-rules` fails on any quote, number, name or printed cell the ingested policy does not contain.
  - *Privacy:* the file quotes the policy, so it is kept private. The repository has the format, the check and tests
    with an invented policy.
- **The engine** ([#25](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/25); [`calculator/`](src/policy_rag/calculator/)). Seven operations, with no model call:
  1. resolve each detail by the rules;
  2. fill in or ask for what is missing;
  3. look up the printed tables;
  4. check eligibility;
  5. apply discounts in order;
  6. compare;
  7. check the question's premise.

  Tested on an invented policy (50 tests) and, privately, against 30 figures read from the policy, including both
  premium illustrations to the rupee.
- **The calculator in the pipeline** ([#26](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/26), open, [`v37.yaml`](https://github.com/RamkrushnaSaner/insurance-policy-rag/blob/v3.7-calculator-step/configs/experiments/v37.yaml)
  on its branch): 49/80 and then 50/80 on the core 80, against v3.6's 51 (14 fixed, 15 broken), with fewer critical
  errors (4 against 6). It is not merged ([experiment 13](docs/experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80)).
- **Grader: bold markers no longer hide a refusal** ([#22](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/22)). The refusal, hedge and yes/no checks read answers
  without `**` and `__`. One verdict changed across the five v3.6 stages: a refusal that had passed. It is used with
  the private answer keys v1.2.
- **Evaluation and documentation** ([#27](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/27), [#28](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/28), [#29](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/29), [#30](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/30), [#31](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/31), [#32](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/32)).
  - *The live-system test notebook* and its first result: v3.6 on 50 new medium questions, 48/50 (95% CI 87–99%),
    with a median of 74.6 s per question ([`results/live_test_medium50/`](results/live_test_medium50/)).
  - *The core-80 results* of every SQL-table stage, re-graded the same way ([`results/core80_stages/`](results/core80_stages/)).
  - *The repository brought up to date* with v3.6.
  - *[Built with free and open resources](docs/free_and_open_resources.md).*
  - *[Reading a complex policy](docs/complex_documents.md):* how the system handles an interconnected policy, with
    the evidence for each part and what still fails.
  - *[Lessons learned](docs/lessons_learned.md):* the ten most important lessons, in plain language, each with its
    evidence; the list of ideas set aside moved there from the free-and-open page.
  - *A shorter README*, with its long sections moved into `docs/`, and an evaluation guide reduced to the method.
  - *An audit of the published numbers* against the private run files on hand: statements the data did not support
    were corrected, CI now runs every database test, and `stats.mde` uses its `alpha` and `power` arguments (the
    defaults give the same results).

## Unreleased: v3.6, the current system

Two fixes found by reading v3.5's answers on the SQL set's core 80. Together they take v3.5's 39/80 (18 critical) to
**51/80 (6 critical)**: 15 fixed, 3 broken, McNemar p = 0.008, on the questions the fixes came from
([experiment 13](docs/experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80)). On 50 new
medium questions, v3.6 answers 48 ([experiment 14](docs/experiments.md#14-live-system-test-v36-on-50-medium-questions)).

- **Fix 1: a footnote only for the rows it is printed for** ([#18](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/18); `sql_step.scope_footnotes`). A premium
  for any age used to come with the footnote printed for ages 66 and above, and 5 answers repeated it as a
  condition. Now a footnote that starts with a mark is kept only when a row read carries the mark.
- **Fix 3: the model's reading, checked by code** ([#21](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/21); prompt `sql_v3`, [`sql_reading.py`](src/policy_rag/sql_reading.py),
  [`v36.yaml`](configs/experiments/v36.yaml)). With each query the model gives, for every value it uses, the
  question's own words.
  - *What code checks:* that the words are in the question and mean the value (names matched with rapidfuzz, numbers
    read with text2num), and that the query uses exactly those values.
  - *What it replaces:* v3.5's pattern-based question check, which refused 5 correct queries.
  - *The second version:* after the first core-80 run, four faults of the check itself were fixed. A listed place
    now decides its tier, and an unlisted place read into a named-places tier is sent back once.
  - *Dependencies:* `rapidfuzz` and `text2num` join the `db` extra.
- **Not adopted: fix 2, ages also as numbers** ([#19](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/19), migration 004, closed). It scored 46/80, and the new
  columns misled one answer into a maximum renewal age the policy does not have. The migration was undone.

## Unreleased: v3.5, numeric tables as SQL

v3.4's weak point was table questions (58% correct on new questions). v3.5 keeps the three numeric tables as SQL
tables, read with SQL that the answer model writes and code checks.

- **Migration 003** ([`db/migrations/003_numeric_tables_sql.sql`](db/migrations/003_numeric_tables_sql.sql)).
  - *What it keeps and drops:* it drops v3.4's typed tables and keeps premiums, check-up limits and deductible
    discounts in their printed layout (schema `policy_sql`, views of the active version).
  - *Logins:* a login group, `rag_sql`, that can read only those tables.
  - *Other tables:* every other printed table became text chunks (187 in all).
  - *The data:* the project's Neon database moved to v3.5's data on 16 November 2026. v3.4's data stays on a
    snapshot branch.
- **The SQL step** ([#4](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/4), [#6](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/6), [#7](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/7), [#8](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/8), [#9](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/9);
  [`sql_step.py`](src/policy_rag/sql_step.py), [`v35.yaml`](configs/experiments/v35.yaml)).
  - *The gate:* words, plus closeness to the tables' reference text (threshold 0.678, set by a rule fixed before the
    run).
  - *The reply:* the model reads a schema card and replies with one query, a question for the user, "not in the
    tables" or "text only".
  - *The checks:* sqlglot checks the query (one SELECT, policy tables only, listed functions, at most 50 rows), and
    the `rag_sql` login runs it with a 5-second timeout. Up to two corrected replies are allowed.
  - *Arithmetic in code:* differences, totals and discounts are computed by code, and a difference is stated by its
    size.
  - *In the pipeline:* the rows are the first passage and open the gate, and a question back for a missing detail is
    the reply.
- **The SQL step's own evaluation** ([#5](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/5); `policy-rag evaluate-sql`). It grades each query reply against
  expected printed values on a private 100-question set.
- **Measurement corrections** ([#10](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/10)).
  - *The checks:* a denied statement is not a stated one, naming a section to exclude it is not using it, and an
    amount in lakh matches its digits. The development-set scores moved by one to three answers
    ([details](docs/evaluation.md#check-corrections-november-2026)).
  - *Thinking text:* it is saved for every answer.
  - *Comparisons:* a comparison reuses the baseline's answer cache.
- **The question check by patterns** ([#17](https://github.com/RamkrushnaSaner/insurance-policy-rag/pull/17); [`sql_checks.py`](src/policy_rag/sql_checks.py)). Code compared
  each query's plan, age, tier and columns with the question. v3.6 replaced it with the reading check.
- **Tried and reverted**, each because it missed success criteria fixed in advance:
  - *The SQL step's question not ending the answer:* #11, reverted by #12.
  - *Table requests checked and built by code,* in two versions: #13 and #15, reverted by #14 and #16. Lookups passed
    14 and then 23 of 36 on the 100-question SQL set.

## 3.4.1 (15 November 2026)

**No change to the system.** Retrieval, prompts, models and the system's configs are unchanged. This release
contains the repaired checks, the last decision, the evaluation of v3.4 on every question set, and a cleaned-up
repository.

### Evaluation

- **Final round: R1 not adopted, v3.4 stays.** The last candidate, R1 (a search card for every printed table row;
  branch `r1-candidate`), was judged on two new question sets under rules fixed before any answer:
  - on fresh v3, the checks failed their check against a person (kappa 0.52);
  - on fresh v4, the gain on table questions, judged by a person, was not significant (6 fixed, 2 broken,
    p = 0.29).

  R1 did remove every search failure of a fact printed only in a table (13 of 13). Details:
  [docs/experiments.md](docs/experiments.md) (10 and 11).
- **Evaluation of v3.4 on every question set** ([docs/final_evaluation.md](docs/final_evaluation.md),
  [`results/final_evaluation/`](results/final_evaluation/)).
  - **Accuracy:** 255/329 = 77.5% fully correct on new questions (95% CI 73–82%), against 101/113 on the
    development set it was tuned on.
  - **By question kind:** table questions 49/84, text questions 177/216.
  - **Where the 76 failures counted by the checks started:** search 26 (all facts printed only in a table), context
    15, gate 1, the answer 34.
  - **The 34 answer-stage failures, read one by one:** 17 clear model errors.

### Checks

**Grader repairs** (evaluation only; no change to retrieval, prompts or models). Reading the answers behind the
experiment's verdicts showed the deterministic checks failing correct answers and passing hedges; each repair is a
general rule, applied alike to every run, and is to be validated against new human labels.

- **Amount abbreviations:** "5 L" (lakh) and "25k" are read as amounts, as the tables print them. The same figure
  check decides when the table route replaces an answer (`tables.on_unsupported_figures`), so an answer that says
  "Rs. 5 lakh" where the table prints "5 L" is no longer replaced.
- **Ages without their unit:** "N years" is supported when N is an age said in the question ("I'm 35") or printed in
  a table line about age ("Age ... (in Years): 75").
- **Plan-table checker:** bold marks and "Rs." no longer break a statement, so "**Rs. 20 lakh** (Year 1)" is read as
  Year 1; "20 L" is read as 20 lakh. Base Sum Insured and Restore amounts are no longer checked against the
  illustration's assumed 10 lakh (the plans offer 5 lakh to 2 crore).
- **Word forms in key facts:** phrases without digits also match other word forms with the small words (a, the, of,
  on, for, ...) left out. "not" and "no" are always kept; figures and regular expressions still match exactly.
- **Hedges:** an answerable question's answer that opens by saying the policy text does not give the answer ("Not
  specified in the provided policy text.", "The policy text does not explicitly list ...") is not fully correct,
  whatever follows (new issue kind `hedge`), except where the reference answer itself says so.

### Repository

- **README:** the headline is now v3.4's accuracy on new questions. The 113-question results are labelled as
  development-set results, the diagram shows v3.4, and the limitations follow the final evaluation.
- **New:** [`scripts/export_final_evaluation.py`](scripts/export_final_evaluation.py) rebuilds
  `results/final_evaluation/` from the private run files with this repository's checks, and three tests recompute its
  numbers.
- **Updated:**
  - [`results/README.md`](results/README.md) lists every results folder and private run file;
  - [docs/experiments.md](docs/experiments.md) adds experiment 12, the decision records' fingerprints, and what was
    not run;
  - [docs/evaluation.md](docs/evaluation.md) says what "held out" meant for the development set.
- **Removed:** `configs/experiments/larger_context.yaml` and `configs/experiments/dense_only.yaml`. Neither was ever
  run, and nothing referred to them.

## 3.4.0 (3 November 2026)

Postgres on Neon for the search (pgvector) and for the policy's tables (typed tables answered with fixed SQL).
Nothing changes unless a config asks for it: [`configs/default.yaml`](configs/default.yaml) is still the published
baseline; [`configs/experiments/qwen3_text_tables.yaml`](configs/experiments/qwen3_text_tables.yaml) is the database
version. **Evaluated** ([`results/neon_tables/`](results/neon_tables/)): 78/88 fully correct on test against the
baseline's 79/88 (p = 1.0): adopted as not worse, not shown better; more evidence reaches the model (66 against 63 of
67 test questions), and table-only questions 8 → 9 of 12.

- **Stored vectors** (`retrieval.dense_backend: pgvector`, `database.*`): the dense leg reads the chunk vectors of
  the active policy version from Postgres instead of computing them at start-up. Exact inner-product search, same
  ranking as FAISS. Start-up refuses a database whose active chunks are not exactly the chunk file's (matched by
  `chunk_uid`), lack a vector, or were embedded by another model or revision. The connection string comes from an
  environment variable (`DATABASE_URL`), sessions are read-only, and a dropped connection (Neon suspends idle
  computes) is reopened once. Needs `pip install -e ".[db]"`.
- **Embedder settings** `revision`, `dtype`, `normalize`, `padding_side` (all off by default), for
  Qwen3-Embedding-0.6B in half precision on a T4.
- **Experiment configs** [`qwen3_text_faiss.yaml`](configs/experiments/qwen3_text_faiss.yaml) and
  [`qwen3_text_pgvector.yaml`](configs/experiments/qwen3_text_pgvector.yaml): Qwen3 over the text-only chunk file,
  vectors in memory or from the database.
- Tests: stored-vector search, start-up checks, reconnects and the embedder settings with stand-ins (24 tests), plus
  3 opt-in tests against a real Postgres (`POLICY_RAG_TEST_DATABASE_URL`). Config fingerprints change because the
  new settings are part of every config.
- **Table route** ([`tables.py`](src/policy_rag/tables.py)): questions about premiums, claim limits, instalment grace
  periods, check-up limits, deductible discounts and city tiers are answered from the typed tables with fixed,
  parameterised SQL. Fields (plan, age, Sum Insured, city or tier, year, frequency) are read from the question and
  checked against the tables: a plan without a premium table, an age or Sum Insured that is not printed, an unknown
  plan are explained, never guessed. Differences are computed in Decimal; every value keeps its table, row, column,
  page and printed cell; `verify()` lists figures in an answer that are not in the facts. Tests: 35 on an invented
  policy, plus 18 opt-in tests that compare the SQL with the in-memory stand-in on a real Postgres.
- **Table route, lists and procedures** (needs migration 002): waiting-period conditions, non-payable items, Major
  Medical Illnesses, Global Health Cover benefits and relationships (a whole list, or the items a question names,
  found by keyword search with a precision rule), claim deadlines, grievance contacts and the Sum Insured examples.
  Each answer carries the printed cells behind it (`evidence_text`) and the text chunks linked to its tables.
- **Table route in the pipeline** (`tables.*`, off by default;
  [`qwen3_text_tables.yaml`](configs/experiments/qwen3_text_tables.yaml) turns it on): a new graph node puts the
  table facts first in the context, adds the linked chunks to the search candidates and places them in the context
  whatever their score (`tables.pin_linked_chunks`, at most `tables.max_linked_tokens`); the gate passes when the
  tables answered (except for single list items); a complete table answer replaces a model answer that has a figure
  not in the context, or that refuses. A failing route is logged and the text alone is used. With tables off, the
  pipeline's results are unchanged (checked question by question on the 113 test questions).
- **Evaluation with tables:** records keep the table passage, a summary of the route (no policy text) and the cells
  behind it; those cells count as evidence for search recall, context recall and facts in context, and the printed
  tables (and the table passage) count as part of the document, so a missing fact that the tables hold is not
  blamed on the chunk file. Runs report how many questions the route answered and every fallback.
- The table passage's first line now closes its parenthesis ("Policy tables (exact values read from the database).").
- Tests: 31 on the invented lists, 16 on the pipeline and evaluation with tables, and 20 more opt-in database tests.
- **Database schema in the repo** ([`db/`](db/)): migrations 001 and 002, byte for byte the files applied to the
  development database (checksums in [`db/README.md`](db/README.md)); no policy text.
- **CI against Postgres:** a second job applies the migrations to a Postgres 18 + pgvector service and runs the 41
  database tests (pgvector search and table route SQL) that are skipped without a database.
- Table route SQL sorts text in byte order (`COLLATE "C"`), so its results do not depend on the database's
  collation (CI's `en_US` sorts `p10-t1` before `p1-t5`); Global Health Cover benefits are listed in section order
  (4.9 before 4.10). No change on the development database, whose collation is `C.UTF-8`.
- `evaluation.grounding_revision` pins the HHEM model's commit (HHEM runs code from its repository). The default
  config pins `de9a5e6b…`, the commit that graded the Step 8b run; `null` loads the latest.

## 3.3.1 (29 October 2026)

Every experiment re-verified against its run files; no change to how the system answers.

- **Evidence published** in [`results/`](results/) for every experiment, scores only (no policy text): baseline,
  reproduction on a T4, thinking off, v2.6 against v3.1, and the three conversation-memory runs. Each folder records
  the sha256 of the private run file it was built from.
- [`scripts/export_results.py`](scripts/export_results.py) rebuilds those files from run files;
  [`tests/test_published_results.py`](tests/test_published_results.py) recomputes the headline numbers from them
  (80 tests in total).
- [docs/experiments.md](docs/experiments.md): objective, method, result, limitations and evidence for each
  experiment, and what has not been run or cannot be verified.
- **Corrected:** groundedness of the baseline is 0.886 (28.3% of answers with an unsupported sentence), the package's
  own measurement on a T4, the same in three sessions. The earlier 0.851 (33.7%) was the v3.1 notebook's measurement
  with a different sentence splitter. Rebuilding the baseline files changed nothing else.
- **Added to the thinking-off results:** groundedness compared on the same 69 answers (0.940 with thinking, 0.930
  without: no clear change).
- **Labelled as unverified:** the hard-question figures from an early development run (outputs not kept), the
  model download size and the answer model's memory use (estimates).
- **Corrected in 3.3.0's notes:** the 64-token cap shortened rewrites, but the longest rewrite in the final run still
  took 5.5 minutes, because thinking itself is slow.

## 3.3.0 (29 October 2026)

An interactive chat, and conversation memory for follow-up questions such as "Does that apply to day care treatment
too?", built and evaluated three times. **Memory is off by default:** it helped some follow-ups but never
significantly (final run: 21 of 32 right with memory, 19 without; 5 fixed, 3 broken), so it is not adopted. It can
be switched on for experiments (`--set memory.enabled=true`, `rag.set_memory(True)`).

### How memory works (when switched on)

- A `Conversation` keeps the last turns of a chat: for each one, the complete question that was searched and the
  start of the answer (by default the last 3 turns and the first 400 characters of each answer).
- When a question asked inside a conversation points back to it ("it", "that", "the first one", "And for ...?"), a
  new first step (`condense`) asks the same Qwen3-8B model, with thinking on and the usual settings (the rewrite's
  answer capped at 64 tokens), to rewrite it into a question that can be understood on its own. A complete question
  skips this step. The complete question is searched and answered as before. The answer prompt does not contain the conversation,
  so every answer is still based only on the retrieved policy text.
- The rewrite is checked before it is used; the question as typed is used instead when the rewrite is empty, too long,
  cut off, looks like an answer (a refusal, "yes"/"no"), contains a figure the user did not type or drops one the
  user typed, names nothing specific (only "the policy", "the plan"), or repeats 8 or more words in a row from an
  earlier answer. Earlier answers may only supply a name ("it" -> "the Plus Benefit"). The reason is logged.
- Rewrites are cached like answers, so a repeated conversation costs no model calls.
- A conversation keeps its document choice between turns, and can be saved to and loaded from a JSON file.

### Added

- `policy_rag.memory` (`Conversation`, `Turn`, `QuestionRewriter`, `check_rewrite`) and `policy_rag.chat`.
- `RAGSystem.new_conversation()`, `RAGSystem.ask(..., conversation=...)`, `RAGSystem.chat()`,
  `RAGSystem.set_memory()`; `Answer.standalone` holds the rewritten question.
- Commands `policy-rag chat` (`/new`, `/doc`, `/save`, `/history`, `/help`, `/quit`; `--load` a saved chat) and
  `policy-rag evaluate-dialogues`.
- `memory` config section and the rewrite templates `condense_v3` (default), `condense_v2` and `condense_v1`
  (second and first runs).
- [`testsets/optima_secure_followups.json`](testsets/optima_secure_followups.json): the final deciding set, 44
  conversations with 44 later turns (32 follow-ups that leave out their subject, 6 self-contained follow-ups,
  6 topic switches), each scored with an existing test-set question's answer key; checked when loaded. The sets of
  the first and second runs are kept as practice sets (`optima_secure_followups_practice.json`, `..._practice2.json`).
- Dialogue evaluation comparing `no_memory`, `memory` and `gold` with a fixed decision rule
  ([results/memory/](results/memory/)).
- `--resume-from` (for `evaluate` and `evaluate-dialogues`) also accepts a `run.json`, whose records hold every
  generated answer.
- 41 tests (72 in total).

### Unchanged

- Questions asked without a conversation (the command `ask`, `evaluate`, and `rag.ask(question)`): same graph path,
  same prompts, same cache keys and the same results as v3.2. Verified with the notebook equivalence checks, the
  108 real cache keys of the v3.1 run, and on a Colab T4 (all 113 answers from the v3.1 cache, 97/113).
- Generator settings: thinking stays on (`enable_thinking: true`, `think_budget: 1024`, `max_new_tokens: 1000`,
  sampling as before), for answers and for rewrites; only a rewrite's answer is capped (`memory.max_new_tokens: 64`).

### Documentation

- README, [how it works](docs/how_it_works.md#7b-follow-up-questions-conversation-memory),
  [evaluation](docs/evaluation.md) (memory evaluation, thinking-off experiment, real-model retrieval check) and
  [extending](docs/extending.md).

### Evaluation

- First run (Colab T4, `condense_v1`, the practice set): **not adopted**. 16 deciding follow-ups: 11 right without
  memory, 12 with it (2 fixed, 1 broken, p = 1.0). The set was too easy to show a gain (at most 5 could be fixed) and
  4 of 18 rewrites copied figures or sentences from earlier answers, which caused the broken turn. Both are fixed:
  the `condense_v2` prompt, the stricter checks, and a new deciding set written before any run with them.
- Second run (`condense_v2`, practice set 2): **not adopted**. 28 deciding follow-ups: 16 right without memory, 21
  with it (6 fixed, 1 broken, p = 0.125), and one self-contained follow-up made wrong. Copying from answers was gone;
  vague rewrites ("the policy" instead of the cover's name) and rewording of complete questions were the problems.
  Fixed with `condense_v3`, skipping complete questions, two more checks and the 64-token cap.
- Final run (`condense_v3`, the final set): **not adopted**. 32 deciding follow-ups: 19 right without memory, 21 with
  it (5 fixed, 3 broken, p = 0.73); no complete question made worse. The rewriter often chose the wrong referent for
  "it" or "that" ("can they no longer do that?" became "... no longer Incorporate an additional Waiting Period?").
  Memory ships switched off (`memory.enabled: false`).

### Limitations

- Memory is not adopted and is off by default; with it off, every question in a chat is answered as typed.
- Follow-ups that point back only through "the" ("the papers", "the emergency-only one") are not recognised and are
  answered as typed.
- A follow-up whose missing piece is a figure from an earlier answer ("when he reaches that age") is searched as typed,
  because rewrites may take figures only from the user's questions.
- When switched on, each follow-up that points back costs one more model call with thinking (a median of 44 s on a
  T4 in the final run, at most 5.5 minutes; before the 64-token cap the longest rewrites took 6.4 and 14.4 minutes);
  complete questions cost nothing extra.
- Only the last 3 turns are used, and answers are cut to 400 characters; something said earlier can be lost.
- A wrong rewrite that passes the checks leads to a correct answer to the wrong question; the reply shows the
  question that was searched ("searched as: ...") so the user can see it.
- Conversations live in memory unless saved with `/save` or `Conversation.save()`.

## 3.2.0 (24 October 2026)

- The v3.2 notebook as a Python package (`policy_rag`): typed YAML configs with `extends` and `--set` overrides,
  a component registry and plugins, several policy documents with routing, a command line
  (`chunk-pdf`, `info`, `ask`, `evaluate`, `compare`, `agreement`), a Colab quick start, tests and documentation.
- Retrieval, prompts, cache keys and checks equal to the notebook; the v3.1 answers re-scored with the corrected
  checks: 97/113 fully correct (79/88 on the test split).

## Before 3.2.0 (notebooks, not in this repository's history)

- **v3.1 and v3.2 notebooks** (October 2026): chunks from the PDF, the bge-reranker-v2-m3 reranker, Qwen3-8B with
  budgeted thinking, a separate premium index, the 113-question development set with dev and test splits, and HHEM.
  The v3.2 notebook is in the git history
  ([`insurance_policy_rag_v3_2.ipynb`](https://github.com/RamkrushnaSaner/insurance-policy-rag/blob/e8d1a6136e110ec1b848055882fe16837594b73e/notebooks/archive/insurance_policy_rag_v3_2.ipynb)).
- **v2.x:** a text-file pipeline with Mistral-7B-Instruct-v0.3. On the 24 shared development questions, v3.1 fixed 6
  and broke none (11 → 17, p = 0.031; [`results/v2_6_vs_v3_1/`](results/v2_6_vs_v3_1/)).
