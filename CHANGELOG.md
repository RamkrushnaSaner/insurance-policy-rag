# Changelog

## Unreleased: v3.7, the policy calculator

- **Grader: bold markers no longer hide a refusal** ([`evaluation/checks.py`](src/policy_rag/evaluation/checks.py),
  `plain_md`). An answer such as "the premium is **not specified** in the provided policy text" was not read as a
  refusal, because the bold markers broke the pattern; when it also quoted the figure, it passed. The refusal, hedge
  and yes/no checks now read the answer without `**` and `__`; the fact, figure and must-not checks are unchanged.
  Re-graded offline on the saved answers of the five v3.6 stages (no model calls; the re-grade with the old code
  reproduces every stored verdict): one verdict changes, a refusal that had passed. Measurement only: no change to
  the system. Used together with answer keys v1.2 (kept private with the test set), which make six items follow
  their own written pass and critical rules.
- **The rule file and its check** ([`calculator/rules.py`](src/policy_rag/calculator/rules.py), `policy-rag
  check-rules`; [docs](docs/adding_a_policy.md#4-a-rule-file-for-the-policy-calculator-v37)). Step 2 of the
  calculator: the policy's rules (tier by city, entry ages and family size, Sum Insured options per plan, tenure,
  the plans with printed premiums, every discount with its conditions and cap, check-up limits, the aggregate
  deductible and its waiver, and the Schedule of Benefits) are written once, in a YAML file per policy, each with its
  section, a status (stated, illustrated, not stated, conflict) and the policy's own words. `check-rules` reads the
  active version from the database and fails on any quote not in the ingested text, any number or name not in its
  rule's quotes, any value mapped to a printed column whose heading does not show it, and any table, column or
  printed cell that does not exist. The rule file quotes the policy, so it is kept private like the chunk file; the
  repository has the format, the check and tests with an invented policy. Nothing reads the rule file yet: no change
  to the system.

- **The calculator's engine** ([`calculator/engine.py`](src/policy_rag/calculator/engine.py), `details.py`,
  `tables.py`). Step 3 of the calculator: a question's details in (what is asked, the plan, places, ages, Sum
  Insured, policy type, deductible, tenure, discount conditions), a result block out, with no model call. Seven
  operations in a fixed order: resolve by rule (place to tier, age to printed row, Sum Insured to column), fill or
  ask (a detail not stated takes every value, up to 8 labelled figures; a premium without ages is always asked),
  look up the printed tables, check eligibility (each failed check is a stated condition), apply discounts (each
  kind in its own step; kinds the policy does not say how to combine are shown separately, with no single total),
  compare (a difference in words, a percentage from both sides, lowest and highest), and check the premise (a stated
  tier, Sum Insured or benefit the rules contradict). A place the rules do not list, read into a tier that lists its
  places by name, is sent back once, as the reading check does. Tested on an invented policy (50 tests, 6 of 6
  planted mistakes caught) and, privately, on the real rule file and tables against 30 figures read from the PDF,
  including both premium illustrations of Section 15 to the rupee. Nothing calls the engine yet: no change to the
  system.

- **The calculator in the pipeline** ([`calc_step.py`](src/policy_rag/calc_step.py),
  [`configs/experiments/v37.yaml`](configs/experiments/v37.yaml)). Step 4 of the calculator: under v37.yaml it takes
  the SQL step's place and keeps its exits. Every question gets one extraction call (prompt `calc_v1`): the model
  says what the question asks (a premium, a discount, a check-up limit, a benefit of a plan, eligibility, or
  `text_only`) and copies the details it states, each with the question's own words; it writes no SQL and no
  figure. Code checks that reading as the v3.6 reading check does (the words are the question's, a plan or a listed
  place is the one the words name, the numbers are the ones the words state) and sends a reply back with every
  problem found; a listed place read from other words, or an unlisted place read into Tier 1, is sent back once and
  accepted with a note when kept. The engine's result block is the first context passage and carries its own
  instruction to explain and not recompute, so the answer prompt is unchanged and cached answers to policy-text
  questions are reused. An answer with a figure that is in neither the block nor the question is replaced by the
  block written out plainly. At start-up the rule file is checked against the policy's words in the database. The
  printed tables are read with the app login (no SQL login needed). v36.yaml is unchanged.

- **Calculator fix round 1, from the core-80 calc run** ([`calc_step.py`](src/policy_rag/calc_step.py),
  [`prompts.py`](src/policy_rag/prompts.py) `calc_v2`, [`calculator/engine.py`](src/policy_rag/calculator/engine.py)).
  The run with step 4 scored 49/80 against 51/80 (critical errors 6 to 2). When the engine answered a table question
  it was right 26 times in 33; the losses came from the reading before it. Each fix below is general and comes from
  what the run's records show:
  - *Routing* (prompt `calc_v2`, now in v37.yaml). `calc_v1` called text-only questions those "the policy's text
    answers", and the model sent 10 of the 55 table questions to text only, by where it thought the answer is
    written (the v3.6 SQL step, shown the tables, sent none). `calc_v2` decides by what is asked: calculate when any
    part of the question asks for one of the kinds, as the answer gets the policy's text as well. `calc_v1` is kept.
  - *Ask the model once before the person.* The model left out ages the question states, and the person was asked
    for them. A reply that would ask the person is now sent back once; a reply that keeps the detail out is accepted
    and the person is asked (the last reply allowed asks at once).
  - *Sent-back replies name both fixes.* Messages said only "copy the words exactly", and the model kept, for three
    replies, a detail the question does not state (and the words of one item of a list). Every problem now also
    says the item's own words, or leave the detail out.
  - *Tiers.* A tier written as a place ("a Tier 1 town") was looked up as an unlisted place and sent back to be read
    in the other tier, and one block showed the other tier's premiums. It is now read as a stated tier. A listed
    place read in another tier gets a correction line. Only the person asking is "self": one person at two ages is
    sent back to be given as an age range, which the engine compares.
  - *The block states only figures it uses.* An age in part years named the next row's premium, and that figure
    reached the person when the answer was replaced by the block (a critical error). The note now names no other
    row; a person whose age in part years is under the minimum age is said to be under it.
  - *The run file keeps every reply* of the extraction call with its thinking (`sql.replies`), so a reading can be
    checked against what the model wrote.
  - *A range of ages is listed within the same limit* as any other detail (`calculator.max_listed`). It was the one
    detail listed without it, and the first `calc2` attempt stopped while grading batch 1: the groundedness model
    ran out of GPU memory on one context of about 8,500 of its tokens, four times the longest before (a range over
    every printed age lists a premium per age: 17,500 characters for ages 0 to 99). A range compared by difference
    or percentage now shows only its two ends, the rows compared; a longer range otherwise is asked to be narrowed.
  - *Grading goes on when one sentence cannot be scored* ([`evaluation/grounding.py`](src/policy_rag/evaluation/grounding.py)):
    a sentence the groundedness model runs out of memory on even alone is left unscored (`grounding.not_scored`),
    instead of stopping the batch. Groundedness is a reported measure only; pass and critical verdicts do not use it.

  Replayed on the run's recorded readings with the real rule file and tables (no model calls): the old code gives
  the recorded block or question for all 43 answered or asked questions but the two kept after a send-back (the
  replay sends nothing back); the new code changes five of them, each as intended. Whether the model now reads the
  questions better is not measured yet: the core-80 calc stage is run again (notebook stage `calc2`) and judged by
  the same four checks.

## Unreleased: v3.6, system fixes from the core-80 review

- **Fix 1: a footnote reaches the answer only for the rows it is printed for** ([`sql_step.py`](src/policy_rag/sql_step.py),
  `scope_footnotes`). Before, the SQL step's block printed every footnote of every printed table it read, so a
  premium for any age came with "*Only for Renewal Purposes", which the policy prints only for the ages marked *
  (66 and above); the answer model repeated it as a condition of the premium (5 core-80 answers). Now a footnote
  that starts with a mark applies only when a row read carries the mark: in a returned value or a value the query
  chose rows by. When the query neither returns nor chooses rows by the marked column, the footnote is kept with
  its scope stated. A footnote without a mark still applies to the whole table. Replayed on the core-80 run's 35
  answered queries: the renewal footnote stays for the 3 that read a marked age (66*, 70*, >=90*) and is dropped
  for the 23 that read ages up to 65. No schema change, no prompt change.
- **Fix 3: the SQL step's reading, checked by code** ([`sql_reading.py`](src/policy_rag/sql_reading.py), prompt
  `sql_v3`, `sql.reading_check`; [`configs/experiments/v36.yaml`](configs/experiments/v36.yaml)). The v3.5 question
  check re-read the question with patterns (digits only, plan names spelled exactly, any listed place anywhere in the
  question taken as where the person lives, every amount taken as a Sum Insured) and refused 5 correct core-80
  queries; it also caught 6 real mistakes. Now the model's query reply carries a `reading`: for every value it
  uses to choose rows or columns, the column, the value and the question's own words for it. Code checks that the
  words are in the question, that they mean the value (names matched with rapidfuzz against the names the tables
  list, word for word; numbers from digits or number words with text2num; lakh and crore as units; months as
  years), that the query uses exactly the values read and reads nothing the question does not state, and that the
  tables print the value. It blocks only on evidence of a disagreement; words it cannot read (a number in another
  language) become a note the answer shows. Rehearsed on a local copy of the tables (as migration 003 made them) with the model's own
  first queries from the core-80 run: the 5 refused queries pass and the 6 mistakes are still caught. Misspellings
  generated from the tables' own plan and place names (294) are matched to their name except one ('nrc' for NCR,
  read as an unlisted place); no other place or plain word matched a listed name. Off by default: `v35.yaml` and
  the published results are unchanged. `rapidfuzz` and `text2num` join the `db` extra.
  - **Second version, after the first core-80 run of fix 3** (47/80 against fix 1's 46/80; the four questions it
    was made for passed: a misspelt plan, an age range next to a tier number, a budget, an age in months). The run
    showed four faults of the check itself, each fixed in code; the prompt `sql_v3` is unchanged, so the model's
    first replies are the same.
    1. Words read with a column of a table the query does not read were refused (the plan, or the Sum Insured read
       with the premium table's column, for a deductible discount): 3 correct answers lost. Now any table's column
       is accepted in the reading, and the Sum Insured and the plan read with any table's column choose the
       discount column too (one policy has one Sum Insured).
    2. A tier the question stated was put above the place it named: a question that gave a listed place the wrong
       tier pushed a correct query to the wrong tier (a critical error). Now a place the policy lists decides its
       tier: a query that reads that tier is accepted, with a note that the question's tier differs; a query that
       reads the stated tier is sent back once with the policy's rule, and if kept, accepted with a note.
    3. A place the policy does not list, read into the tier that lists its places by name, only got a note, and a
       city not on the list was priced as Tier 1. Now the query is sent back once with the rule (every place not
       listed is in the tier for all others); a reply that keeps the tier (a listed place under another name, or a
       town inside a listed region) is accepted with the note as before.
    4. The check ran after the query, so a query with no rows got only "no rows", and the check's message naming
       the printed age row (an age printed with a mark, or covered by the last row '>=N*') never reached the model
       (1 answer and 1 more SQL-step result lost). Now the check runs first; a value the query compares with a listed column that the tables
       do not list is named with the printed value closest to it (also in the "no rows" message); a database error
       found while the check refuses is added to the same message.
    Also: the message "read every column it could mean" names the columns; a note is written for each place with
    its own tier only (two contradictory notes before); no note on the Sum Insured when the query reads every
    column. Replayed on the 88 SQL replies of the run (local copy of the tables, migration 003): of the first
    replies, the one with a wrongly stated tier now passes, the one reading the wrong discount column is told the
    right one, the two discount queries whose reading gave no Sum Insured are still sent back (now naming the
    columns), the three with an unlisted age row get the printed row, and three that read an unlisted place as
    Tier 1 are sent back once (two wrong, one an old name of a listed city).
- **Not included: fix 2, the printed age also as numbers** (migration 004, PR #19, parked). Tested on core-80
  after fix 1: the SQL step used the new `age_from` / `age_to` columns in 2 of 80 queries, the question they were
  for (premiums after age 85) still failed, and in one answer the SQL step's alias `age_to AS max_age` led the answer
  model to state a maximum renewal age the policy does not have. The stage's other changes were run-to-run
  variation of the regenerated SQL replies (7 of 33 queries identical). Numbers for ages belong with query templates
  written by code (correction C3 of the system review), not with model-written SQL; the migration was undone.

## Unreleased: v3.5, numeric tables as SQL (step 4 of the v3.5 plan)

Nothing changes unless a config asks for it; the SQL step is not yet in the pipeline (step 6).

- **Migration 003** ([`db/migrations/003_numeric_tables_sql.sql`](db/migrations/003_numeric_tables_sql.sql)), byte for
  byte the file applied to the development database: drops the typed tables of 001 and 002; keeps the three numeric
  tables (premiums, check-up limits, deductible discounts) as SQL tables in their printed layout; schema
  `policy_sql` with views of the active version, the reference text of each table and the printed column headings;
  group `rag_sql` (reads `policy_sql` only); the chunk link `read_with`. Every other printed table is now text
  chunks with vectors.
- **SQL step** ([`sql_step.py`](src/policy_rag/sql_step.py), `sql.*`, off by default): a gate for premium,
  check-up and deductible questions; a schema card read from the database; a prompt (`prompts.SQL_TEMPLATES`,
  `sql_v1`) asking the answer model for one JSON reply (`query`, `ask`, `not_in_tables`, `text_only`); sqlglot checks
  (one SELECT, policy tables only, listed functions only, no constants, no locks or INTO, at most 50 rows); EXPLAIN
  then the query, read-only with a 5-second timeout, as a `rag_sql` login (`SQL_DATABASE_URL`); up to two corrected
  replies; a result block with printed headings, pages and footnotes, the linked text and a figure check.
- `Database.query_columns` (column names and rows, SQL sent as it is); a statement that fails on a working
  connection (e.g. cancelled at the timeout) is no longer run a second time on a new connection.
- `sql.enabled` and `tables.enabled` cannot both be on (after 003 the table route has nothing to read).
- `sqlglot>=27,<31` joins the `db` extra (tested with 27.29 and 30.31).
- **SQL step evaluation** (step 5; [`evaluation/sql_eval.py`](src/policy_rag/evaluation/sql_eval.py),
  `policy-rag evaluate-sql`, [`configs/experiments/v35_sql_step.yaml`](configs/experiments/v35_sql_step.yaml)):
  runs the SQL step on its own question set (kept private: it holds the policy's figures) and grades each reply
  by type: lookups and calculations must return the expected printed values (a calculation's result computed in
  SQL), questions missing a detail must be asked back, values the tables do not hold must be declined, wording
  questions must not be blocked, and other questions must be skipped by the gate. Rows without the expected
  values, or for a value the tables do not hold, are critical. The held-out half is fingerprinted, and its
  targets are part of the question set, fixed before it runs. Saved rows keep numbers as numbers, and text
  cells (a printed age) never count as values. 28 tests.
- **SQL step, revised after the first dev run** (dev half of the question set only; the held-out half was not run).
  The first run (prompt `sql_v1`) passed 10/18 lookups and 0/7 calculations, with 6 critical rows. Causes and changes:
  - results of calculations were not computed (6 of 7 returned only the inputs): prompt `sql_v2` asks for the result
    as its own column, with its inputs;
  - lakh read as the wrong column or amount (50 lakh as `si_500000`, 5 lakh as 50,000): the card writes amounts of a
    lakh or more with their lakh/crore value (`Sum Insured 5,000,000 (50 lakh)`), lists the values of columns that
    hold few (deductible amounts, limits, discounts), and the prompt gives the conversion;
  - an age compared as a text range (`BETWEEN '66*' AND '89*'`, 26 rows): ages are listed as separate values
    (`'66*', '67*', ... '89*'`), and the checks refuse BETWEEN, <, > on text columns;
  - a general city classification instead of the policy's tiers, an amount outside a column's printed amounts
    (30 lakh read as "20, 25 & 50 Lakhs"), a column split at 20 lakh read on the wrong side, a wording question
    declined as not in the tables: one rule each in `sql_v2`;
  - the gate missed all 4 loosely worded questions. No word list foresees every wording, so the gate gains a second
    half instead of more words: closeness (cosine, with the v3.4 embedder) between the question and the tables'
    reference text (descriptions, printed titles, introducing sentences, column headings), recorded for every
    question. Its threshold (`sql.gate_similarity`) is set by a rule fixed before the run (`evaluate-sql
    --calibrate-gate`): the lowest threshold at which at most 10% of the questions not about the tables pass, with
    the dev questions about the tables as positives and, as negatives, the dev controls and the 113-question
    development set without the sections the tables come from or link to. The held-out half is never used. The word
    list keeps its words and one general rule: a common money word ("cost", "price", "pay") with a plan name or an
    age.
  - the prompt's rules use invented example values, so no rule is written for one question, and one rule covers
    every category the tables list (plans, tiers and their places, policy types): never an outside classification.
  - `sql_v1` is kept for the record; `sql.template` defaults to `sql_v2`.
- **Arithmetic in code** (after the held-out run of step 5, where the calculations missed their target): the model
  only fetches the numbers; code computes, in Decimal, from whatever rows come back:
  - with two rows, the difference of each amount column (higher minus lower, naming both rows) and the total;
    with up to 8 rows, the total;
  - in one row, the difference of two amount columns of the same table (two Sums Insured);
  - in one row, an amount less a percentage from another table (a premium after a discount), and the amount
    taken off.

  Amount and percent columns are recognised by their printed headings; columns that chose the rows (= or IN in the
  query) and columns the model computed are never calculated with. The calculations go into the result block, so
  the figure check accepts them, and grading counts them. Aliases made in subqueries now keep their printed
  heading. The prompt is unchanged (`sql_v2`).
  - Replayed on the saved runs (same model replies, code added; not a test, since the change was made after
    seeing them): held-out calculations 3/7 → 6/7, dev run 1 0/7 → 6/7. The two critical held-out rows are
    unchanged: one difference with the opposite sign (S045) and one amount outside a column's printed amounts
    (S075, the coverage check, planned for later).
  - The change will be judged on new questions (the table questions of the fresh set in step 7).
- **Differences by size** (after the held-out run of step 5):
  - Grading: a calculated difference counts by its size, whichever way round it was subtracted. The test set's
    order of subtraction was arbitrary, and two held-out answers had the right amount with the opposite sign
    (S044, S045). The owner accepted this correction after the run: step 5's held-out
    result is calculations 5/7 with 1 critical row (S075), and every target is met (as run: 3/7 with 2 critical
    rows). No dev result changes.
  - The SQL step: when the query subtracts by itself (`a - b AS difference`), code adds the size of the result and
    which side is larger, each side described by its printed heading and the condition that picks its row
    (`difference = Rs -1,300 is (Sum Insured 500,000 ... where ... tier = 2 ...) minus (... tier = 1 ...): the
    second is larger, by Rs 1,300`). The answer no longer has to read a sign, and the figure check accepts the size.
    Replayed with arithmetic in code (not a test): held-out calculations 7/7, 1 critical row (S075). Judged with
    arithmetic in code on the fresh set's table questions in step 7.
- **The SQL step in the pipeline** (step 6; [`configs/experiments/v35.yaml`](configs/experiments/v35.yaml)): a graph
  node after the search.
  - When rows come back, the result block is the first context passage, the text linked to the tables read is pinned
    after it, and the rows open the gate.
  - When a detail is missing, the step's question is the reply (route `ask`); in a conversation, the next message
    completes the question.
  - When the tables hold no value, a one-line note says so and the text passages answer (never a forced decline).
  - Figures of an answer that are in neither the context nor the question are replaced by the rows written out
    plainly (`sql.on_unsupported_figures: rows`).
  - Evaluation runs record what the step did per question, count an `ask` as not answered (as declined when the
    policy does not answer), and read the printed cells of the numeric tables as part of the document.
  - `v35.yaml`: the 187-chunk file, Qwen3 vectors in Postgres, the SQL step with prompt `sql_v2` and gate closeness
    0.678 as frozen in step 5.
- **Repository brought up to date:** README, `data/README.md`, `db/README.md`, the v3.4 database configs and
  `docs/how_it_works.md` say what v3.5 changes and that v3.4 needs a database with v3.4's data (the project's Neon
  database moved to v3.5 on 16 November 2026; v3.4's data stays on a snapshot branch). Removed: the archived
  single-notebook version (v3.2; still in the git history, linked from the README) and `requirements.txt` (the
  same as `pip install -e ".[models,ingest]"`; `requirements-lock.txt` stays). References to merged branches now
  name the release instead.
- Tests: 51 without a database (gate, card, reply parsing, SQL checks, retries, result block, config), 4 opt-in tests
  on a Postgres at migration 003 (`POLICY_RAG_TEST_DATABASE_URL_V35`: card, answers, the `rag_sql` login's
  permissions, the timeout). CI keeps a database at 002 for v3.4 and one at 003 for v3.5, and installs the `db`
  extra in the unit-test job.
- **Measurement corrections** (Critical 1 of the v3.5 correction plan; nothing changes in how questions are answered):
  - Checks: a known-false pattern inside a denied clause does not count ("does not apply to ..."); a section named
    in a clause that excludes it is not off scope (copying its text still is); an amount in lakh or crore also
    matches its digit forms. Re-scored without new answers: the v3.5 development run 91 → 94/113 (G05, X01, T01),
    v3.4 on the development set 101 → 102/113 (L04), v3.4 on the four fresh sets unchanged
    ([evaluation.md](docs/evaluation.md#check-corrections-november-2026)).
  - The thinking text is saved for every answer. Before, it was erased whenever the model ended its thinking by itself,
    so only the 7 to 8 traces per run that hit the budget survived.
  - Comparing a change with its baseline loads the baseline's answer cache (`--resume-from`), so answers the change
    did not touch stay identical; between sessions, 10 of 31 identical prompts had given different answers.
- **Reverted: the SQL step's question no longer ends the answer** (Critical 2 of the correction plan, pull request
  #11). It missed its success criteria, and by the plan's rule a step that misses them is reverted. When the SQL step
  asks for a missing detail, the reply is again only its question:
  - The 113 questions scored 95 (94 before): M02 was answered, and no other answer changed.
  - Of the 14 premium questions without an age, S053 quoted the policy's example premiums for ages 65 and 75 without
    their 10 lakh Sum Insured. S051, S054 and S058 said things the policy contradicts: that Mumbai is not covered, that
    there is no Optima Super Secure plan, and that the tables state only 10 lakh.
  - When the step asked by mistake on a question about how a benefit works, the answer ended with an unrelated
    question (G09, M02).
  - The model's choice to ask cannot tell a figure question missing a detail from a benefit question. Critical 3 (code
    checks on each table request) is to make that distinction before the reply to a missing detail is changed again.
- **Reverted: table requests** (Critical 3, pull request #13, `sql.mode: request`; off by default, so no configured run
  changed). It missed its success criteria on the 100-question SQL set: lookups 14 of 36, missing-age questions asked
  1 of 14, median 93 s a question, though no wrong figure reached an answer (0 critical). Code refused 84 of the model's
  replies:
  - 51 were broken JSON: the request nests five levels and the model closed the lookup one brace short; the
    correction message did not say where, so the second reply repeated it. Re-balancing the brackets alone makes 48 of
    them valid, and in the 35 premium requests among them the plan, age, tier and amount were all right.
  - 20 named a field by its column (`tier_cities`, `deductible_inr`), which the prompt listed beside the fields; 4 gave
    a place as its tier ("Tier 2"), which code refused; 4 used `after_discount` for a plain discount question.
  - In 11 of the 14 missing-age questions the model replied `text_only` itself, and the check before asking said "no"
    on 2 of the 3 it saw.
  The form and its checks failed, not the model's reading of the questions; the corrections come as a new pull request.
- **Reverted again: corrected table requests** (pull request #15, `sql.mode: request`, off by default, so no
  configured run changed). Better than #13 on the same 100-question SQL set, but it missed every success criterion:
  - 2 critical: two NCR places got Tier 2 premiums. The model gave the place without its meaning, and code
    took a place with no meaning as "every other place". That default was code's mistake, not the model's.
  - 11 of the 33 executed lookups failed. 6 of the 14 missing-age questions replied `text_only` instead of asking.
  - Median 51.7 s a question against 44 s. A question with one reply took 43.5 s; 23 of 88 needed a second.
    Correction (23 Nov): the 44 s came from the development run's 17 SQL-step questions. On this 100-question set,
    `sql_v2` itself took a median of 58 s (dev half) and 56 s (held-out half) a question, so 51.7 s was not slower than
    the step it would replace. The other three criteria were missed regardless.
  - On the development set, G09 (a plan comparison) was asked for an age: the check before asking said yes.

  What worked: no broken JSON (0 of 111 replies) and no column names. Lookups passed 23 of 36 (14 before), missing-age
  questions asked 8 of 14 (1 before), and the median fell from 93 s.

  What failed: none of the 89 lookup replies used the `"<field>_value"` key. The model wrote one key per field, and 37
  times put the table's value there ("Tier 2", "<= 20 lakh", ">=90*", "1 crore" for a range) where the question's
  words were asked, so code refused it.

- **The SQL step checks each query against the question** ([`sql_checks.py`](src/policy_rag/sql_checks.py),
  `sql.check_question`, on; P2 of the roadmap). The model still writes the SQL (`sql_v2`). After the query runs, code
  compares the query's columns, plan, age and tier with what the question states, using only the schema card.
  - A disagreement goes back to the model with the reason.
  - A value the tables do not print is "not in the tables", decided by code.
  - A place the policy does not list by name keeps its rows, and a note written by code says which tier was used.
  - The validator now records every column a query reads and every literal it compares a column with.

  Replayed on every saved `sql_v2` query (the SQL set's two runs and the development run, 53 answered queries):
  - all 45 correct ones are kept, including the 33 executed lookups;
  - S042 (50 lakh read from the "up to 20 lakh" column) is sent back;
  - S075 (40 lakh, which no column prints) becomes "not in the tables";
  - T01 (one Sum Insured column chosen for a question that states none) is sent back;
  - PR02 (Pune read as Tier 1) is not prevented: its answer now says that Tier 1 assumes the place lies in one of
    the listed Tier 1 places.

  15 new tests (14 with an invented card, 1 on Postgres).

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
  ([docs/evaluation.md](docs/evaluation.md#conversation-memory)).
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
