# Lessons learned

What building a question-answering system for a health insurance policy taught us, in plain language.

**Most wrong answers were not the model's fault.** In the v3.4 evaluation, 42 of 76 failures happened before the
model saw the evidence it needed. That is the first of the ten lessons below. They come from six and a half weeks of
work on the package (after earlier notebook versions), 14 experiments and 963 test questions, and they are written
for anyone learning RAG, technical or not.

Each lesson follows the same pattern:
- **We expected:** the reasonable assumption we started with.
- **What happened:** what the measurements showed, with the number.
- **What we do now:** the change we made.
- **Try this:** what you can take to your own project.

Every number comes from the project's published results, and each lesson links to its evidence. Some numbers come
from the *development set*, the questions we tuned the system on; those flatter the system, and the page says so.

## RAG in one minute

RAG (*retrieval-augmented generation*) turns a language model's exam into an open-book exam. Instead of answering
from memory, the system:
1. **looks up** the passages of the document that might answer the question (*retrieval*);
2. **picks** the best few and hands them to the model (the *context*);
3. **asks** the model to answer from those passages only (*generation*).

**An example.** Someone asks: *is a knee replacement after a road accident covered in the first year?* To answer
well, the system has to find four parts of the policy: the cover for hospital stays, the waiting period for named
procedures, the list of procedures printed under it, and the exception for accidents. It hands them to the model,
which writes the answer and names the sections it used.

Each of the three steps can fail quietly. The lessons below are mostly about how they fail, and how we found out.

## The ten lessons

| # | Lesson | In one line |
|---|---|---|
| 1 | [Find where each failure starts](#lesson-1-find-where-each-failure-starts) | Most failures happen before the model |
| 2 | [Read the document the way a person does](#lesson-2-read-the-document-the-way-a-person-does) | Columns, sections and cross-references carry meaning |
| 3 | [Tables are not text](#lesson-3-tables-are-not-text) | Look up numbers with a query; don't search for them |
| 4 | [People don't use the document's words](#lesson-4-people-dont-use-the-documents-words) | Search by meaning *and* by exact words |
| 5 | [Let the model choose; let code check and compute](#lesson-5-let-the-model-choose-let-code-check-and-compute) | Language to the model, exact work to code |
| 6 | [Fix causes, not questions](#lesson-6-fix-causes-not-questions) | A fix should work for questions you haven't seen |
| 7 | [Your score depends on the questions you ask](#lesson-7-your-score-depends-on-the-questions-you-ask) | 96% and 64% are both true |
| 8 | [Check the checker](#lesson-8-check-the-checker) | Automatic grading makes mistakes too |
| 9 | [Decide by a rule written before you look](#lesson-9-decide-by-a-rule-written-before-you-look) | One change at a time, and count what breaks |
| 10 | [Give the model the least access that works](#lesson-10-give-the-model-the-least-access-that-works) | The model writes SQL; the database says no |

### Lesson 1: Find where each failure starts

- **We expected:** a wrong answer means the model needs a better prompt.
- **What happened:** placing each failure at the *first* stage that lost what the answer needed told another story.
  - *The baseline:* 8 of 16 failures never had the evidence in front of the model.
  - *v3.4, 76 failures on new questions:* search 26, context selection 15, the relevance gate 1, and the answer 34.
  - *Found but not read:* in 9 of the 15 context failures, a cut-off score (−5) threw the evidence away. It had been
    set for an older reranker and never recalibrated. In one baseline failure, the right passage ranked 5th but was
    cut while only 708 of the 1,500 tokens of context were in use. In the other 6, evidence was crowded out.

  All 26 search failures were table facts. That is why v3.5 rebuilt the tables, not the prompt.
- **What we do now:** for every question we save the passages found, the context, the gate's decision and the
  answer. Each failure is placed at its first stage before anything is fixed.
- **Try this:** for every failure, ask in order: was the evidence *found*? Was it *in the context*? Did the *gate* let
  the question through? Only then blame the *answer*. And when you swap a model, re-check every cut-off tuned for the
  old one.

*Evidence:* [experiment 1](experiments.md#1-baseline), [results/baseline/](../results/baseline/README.md#the-16-failures),
[final_evaluation.md](final_evaluation.md#5-failure-analysis).

### Lesson 2: Read the document the way a person does

- **We expected:** a PDF is text. Export it, cut it into equal pieces, done.
- **What happened:**
  - *Layout:* the policy is printed in two columns, with a header and footer on every page and tables in the text.
    A plain export reads straight across both columns. The export used before v3.1 had no premium tables at all and
    lost a list.
  - *Cross-references:* 49 of the 187 chunks point to another section or an annexure. A list is announced in one
    place ("as listed below") and printed after it. The knee question [above](#rag-in-one-minute) needs four separate
    parts.
- **What we do now:**
  - *Reading:* the text is read column by column, with headers and footers dropped and tables extracted on their own.
    The build stops if any character on a page is unaccounted for.
  - *Pieces:* the chunks follow the policy's own sections, clauses and exclusion codes.
  - *Neighbours:* each chosen passage brings the text it depends on, such as the next part of its section or its
    parent section, and a section named in the question goes first.

  The results:
  - *Coverage:* 362 of 373 running-text sentences reach the chunks; the other 11 sit in tables, which are stored
    separately.
  - *Failures:* on new questions, no failure was traced to reading or chunking.
  - *Evidence:* in v3.6, every evidence passage reached the model for 30 of 30 new text questions.

  The neighbour rules were measured together, not one by one.
- **Try this:** open a few chunks next to their PDF pages and read them. Count how often your document says "see
  Section X"; if it's often, retrieve a match's neighbours, not just the match.

*Evidence:* [complex_documents.md](complex_documents.md#1-getting-the-document-into-searchable-form).

### Lesson 3: Tables are not text

- **We expected:** cut tables into text like everything else, and search will find the right row.
- **What happened:**
  - *Look-alike rows:* the premium tables hold 2,912 figures in rows that look almost the same. In the baseline,
    the rows that answered the premium questions ranked 36th to 75th in keyword search. In v3.4, table questions
    were 58% correct on new questions, against 82% for text questions.
  - *Tables need their words:* a premium depends on Sum Insured options printed elsewhere. A footnote marked `*`
    applies only to the ages from 66 up. When every footnote travelled with every row (v3.5), 5 answers repeated the
    over-66 footnote as a condition for younger people.

  Finding one premium by search is like finding one phone number by flipping through pages that all look the same.
- **What we do now:** the three numeric tables are database tables, read with a query
  ([lesson 5](#lesson-5-let-the-model-choose-let-code-check-and-compute)). That is like opening the phone book at the
  right name.
  - *Linked text:* each table is linked to the sentences that explain it.
  - *Footnotes:* a marked footnote goes only with the rows that carry the mark.
  - *The result:* in v3.6, 20 of 20 table questions were correct on new medium-difficulty questions.
- **Try this:** sort your facts into things people *read* (rules, definitions) and things they *look up* (prices,
  limits by age). Things that are looked up belong in a table and a query, stored with their title, introduction and
  footnotes.

*Evidence:* [final_evaluation.md](final_evaluation.md#5-failure-analysis),
[complex_documents.md](complex_documents.md#3-reading-tables-exactly).

### Lesson 4: People don't use the document's words

- **We expected:** a question about "delivery" finds the maternity section.
- **What happened:** in the baseline, it didn't: that evidence was never among the passages found. Everyday wording
  was the weak spot. 20 of 28 everyday questions were fully correct, against 59 of 66 in the policy's own wording,
  and 7 of the 8 failures that happened before the model were everyday questions.
- **What we do now:** two searches run side by side, then a third model sorts the results.
  - *Search by meaning* (Qwen3 embeddings) finds "kidney stones" when the policy says "calculus diseases".
  - *Search by exact words* (BM25) finds section numbers such as `4.7.1` and codes such as `Excl06`.
  - *A reranker* reads the question together with each passage and puts the best first.

  A better embedding model alone raised the share of questions whose evidence was in the top 10 from 0.955 to 0.993.
  In v3.6, 21 of 21 new everyday-wording questions were correct.
- **Try this:** write some test questions the way your users talk, not the way your document is written, and score
  them separately.

*Evidence:* [results/baseline/](../results/baseline/README.md#the-16-failures),
[experiment 7](experiments.md#7-qwen3-embeddings-from-neon).

### Lesson 5: Let the model choose; let code check and compute

- **We expected:** either hand-written code finds the table values, or the model does everything.
- **What happened:** neither worked well.
  - *Hand-written lookup patterns* answered 58% of table questions on new questions (v3.4).
  - *Code that built the query from the model's request* was tried twice and reverted: 14, then 23 of 36 lookups
    passed.
  - *A pattern check of the model's query* caught 6 real mistakes but refused 5 correct queries. Patterns can't
    foresee "fifteen lakh", "15,00,000", an age in months, or a city where the table needs a tier.
- **What we do now:** the job is split.
  - *The model* writes one SQL query. For each value it uses, it also writes down which words of the question it
    read: for "15 lakh", a Sum Insured of 1,500,000.
  - *Code* checks the query: one SELECT, policy tables only, at most 50 rows.
  - *Code* checks the reading: the words are in the question, they mean that value, and the query uses exactly those
    values.
  - *A read-only login* runs the query, and *code* does the arithmetic.

  In v3.6, 20 of 20 table questions on new medium questions were correct. On the development set's core 80, the
  reading check took 42 → 51 of 80, with critical errors 12 → 6.
- **Try this:** give the model the decisions that need understanding, and ask it to show the evidence for each in a
  form code can check. Give code everything that must be exact: running queries, arithmetic, limits.

*Evidence:* [complex_documents.md](complex_documents.md#the-questions-words-against-the-tables-values),
[experiment 13](experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80).

### Lesson 6: Fix causes, not questions

- **We expected:** when a question fails, add a pattern, or a word to a list, that covers it.
- **What happened:**
  - *Patterns fit what you've seen:* the v3.4 table lookup was written with the 113 development questions in view.
    On new questions, the facts it could not reach caused 13 of 35 failures.
  - *Word lists never end:* people can name any city or any amount.
  - *Fixes can add new errors:* fix 2 added ages as numbers next to the printed age bands. It raised the core-80
    score from 42 to 46, but misled one answer into a maximum renewal age the policy does not have. The general
    reading check of lesson 5 later reached 51 without it.
- **What we do now:**
  - *Footnotes:* one rule covers every marked footnote.
  - *Values:* one check covers every value a query uses.
  - *Names:* they are taken from the tables, not from word lists.

  Fix 2 was undone.
- **Try this:** before writing a fix, ask: "would this also fix a question I haven't seen?" After it, read every
  answer it broke.

*Evidence:* [experiment 10](experiments.md#10-r1-table-cards-on-fresh-v3),
[CHANGELOG](../CHANGELOG.md#unreleased-v36-the-current-system).

### Lesson 7: Your score depends on the questions you ask

- **We expected:** one accuracy number describes the system.
- **What happened:**
  - *Tuning flatters:* v3.4 scored 89.4% on the 113 questions it was tuned on, and 77.5% on 329 questions written
    afterwards. That is about 12 points of optimism.
  - *Difficulty matters:* v3.6 scores 96% on 50 new medium questions and 64% on the development set's core 80, which
    is full of trick and multi-step questions. Both are true; neither is "the accuracy".
  - *Small sets are blurry:* 48 of 50 sounds like 96%, but the 95% interval runs from 87% to 99%. 88 questions can
    reliably detect only a difference of about 15 points.
  - *Who writes matters:* the questions and keys were written by the AI assistant that helped build the system, not
    by real users.
- **What we do now:**
  - *Unseen questions:* decisions are made on questions written after the system was built. Some sets are held back
    unread, such as 47 of the SQL set's 127 questions.
  - *Context for every number:* each one is published with its question set and an interval.
  - *Comparisons:* two systems are compared by the answers fixed and broken (McNemar's test), such as "15 fixed,
    3 broken".
- **Try this:** split your questions before you start, and lock the test part away. Write some in your users' words.
  Put the question set next to every number you publish.

*Evidence:* [experiment 12](experiments.md#12-evaluation-of-v34-on-every-question-set), [README](../README.md#results).

### Lesson 8: Check the checker

- **We expected:** automatic checks against written answer keys are objective.
- **What happened:** the checks, the keys and even the document made mistakes.
  - *Wrong verdicts:* the first checks marked 5 correct answers wrong and missed 1 false statement.
  - *Words, not claims:* one check passed an answer that used the key's words ("24-month", "list") in the very
    sentence that denied them.
  - *Formatting:* bold text hid a refusal from the refusal check.
  - *Strict keys:* one of v3.6's two medium-set failures was a correct answer worded differently from its key.
  - *A self-contradicting document:* the policy contradicts itself in at least three places. Four v3.4 answers
    followed Annexure B's title, which contradicts Section 4.3, and failed the checks; a person judged two of them
    correct.
  - *Agreement with a person:* on one set of blind labels, agreement was only kappa 0.52. R1, which looked better,
    was not adopted, because its scores could not be trusted.
- **What we do now:** checks are corrected when they disagree with a careful reading for a clear reason, and compared
  with a person's blind labels.
- **Try this:** have a person grade a sample blind and compare. When the system "fails" the same way again and
  again, check whether the key, or the document itself, is wrong.

*Evidence:* [experiment 2](experiments.md#2-correcting-the-checks), [experiment 10](experiments.md#10-r1-table-cards-on-fresh-v3),
[evaluation.md](evaluation.md#questions-without-a-single-right-answer).

### Lesson 9: Decide by a rule written before you look

- **We expected:** to look at the results, then decide.
- **What happened:**
  - *Too many changes at once:* v3.1 changed the chunks, the reranker and the answer model together. It went from
    11 to 17 of 24 questions, but nobody can say which change mattered.
  - *A close call:* R1, a searchable card for every table row, did better on table questions in both rounds: +8 by
    the checks, +4 by a person. But the rule fixed in advance asked for *significantly* better, and it wasn't.
    Combining the rounds afterwards would have meant choosing the test after seeing the answers, so R1 was not
    adopted.
  - *A step sideways:* the policy calculator made fewer critical errors (4 against 6), but it fixed 14 answers and
    broke 15.
- **What we do now:**
  - *Rules first:* most experiments (5 to 11) fixed their rule before any answer was generated.
  - *Repeatable runs:* the randomness is seeded, the model versions pinned and the replies cached, so a difference
    can be traced to the one thing that changed.
  - *Recorded misses:* what misses its rule is reverted or left unmerged, and written down
    ([below](#ideas-we-tried-and-set-aside)).
- **Try this:** change one thing, write "we adopt X if ..." in a file, then run. Report the answers fixed and broken,
  not only the totals.

*Evidence:* [experiment 3](experiments.md#3-v26-against-v31),
[experiment 11](experiments.md#11-final-round-r1-against-v34-on-fresh-v4),
[experiment 13](experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80).

### Lesson 10: Give the model the least access that works

- **What happened:** the model writes SQL, and a model can write a harmful query by mistake.
- **What we do now:** several layers stop it.
  - *Before running:* code accepts only one SELECT on the policy tables, with listed functions and at most 50 rows.
  - *While running:* a database login that can only read those tables runs it, with a 5-second timeout.
  - *Around each test:* the live test confirms both logins are read-only and fingerprints the database.
  - *Passwords:* they live in Colab secrets, never in code.
- **Try this:** assume the model will one day write something harmful, and make sure the database can't let it.

*Evidence:* [db/README.md](../db/README.md), [how_it_works.md](how_it_works.md#3c-the-sql-step-v35-onwards-part-of-the-current-system-v36).

## Ideas we tried and set aside

Each idea was built, measured on questions it had not been tuned on (where possible), and then set aside:

| Idea | Result | Decision |
|---|---|---|
| Thinking off, for speed | 5 times faster, but 7 answers lost and none gained (p = 0.016) | not adopted |
| Conversation memory, three versions | final run 21 vs 19 of 32 follow-ups (p = 0.73) | off by default |
| A search card for every table row (R1), two rounds | table questions 24 vs 20 on fresh v4, judged by a person (p = 0.29) | not adopted |
| The SQL step's question for a missing detail no longer ending the answer | missed its success criteria on the development set | reverted (#12) |
| Table requests checked and built by code (two versions) | 14, then 23 of 36 lookups on the 100-question SQL set | reverted (#14, #16) |
| Ages also as numbers (fix 2) | 46 of 80, against 51 for v3.6 without it; one invented renewal age | not adopted |
| The policy calculator in the pipeline, two runs | 49 and 50 of 80, against v3.6's 51; 14 fixed, 15 broken | not merged yet |

## If you start a RAG project tomorrow

1. **Write test questions before you build**, some in your users' words, each with an answer key and the passages
   that hold the evidence. Lock part of them away (lessons 4 and 7).
2. **Read your document as a person would**, and count what text extraction loses (lesson 2).
3. **Separate facts people read from values they look up**, and put the values in tables (lesson 3).
4. **Build the simplest system first and measure it.** It is your baseline.
5. **Save what happens at every stage for every question**, and place each failure at its first stage (lesson 1).
6. **Let code do exact work**, and check what the model decides (lesson 5).
7. **Prefer fixes that would help unseen questions** (lesson 6).
8. **Check your grader against a person** before you trust it (lesson 8).
9. **Write the decision rule before each experiment, and change one thing** (lesson 9).
10. **Give the model the least access that works** (lesson 10).

## What is still unsolved

From the development set's core 80 (optimistic) and the live measurements:

| Problem | v3.6 |
|---|---|
| Questions with several valid readings, where each reading should be given | 2 of 12 |
| A table value combined with a rule from the text | 3 of 11 |
| Traps, such as false premises, unlisted places and values not printed | 15 of 22 |
| The policy's own contradictions | the one question about a conflict failed |
| The reranker's cut-off, set for an older model | not recalibrated |
| Speed on a free T4 | a median of 75 s per question |
| Real users, other policies, other languages | not measured |

## Words used on this page

| Word | Meaning |
|---|---|
| RAG | retrieval-augmented generation: look up passages, then have a model answer from them |
| Chunk | a passage of the document, about a paragraph long, that search can return |
| Embedding | a list of numbers that captures what a passage means, so similar meanings can be found |
| BM25 | classic keyword search: it scores passages by the words they share with the question |
| Reranker | a model that reads the question with each passage and scores how well the passage answers it |
| Context | the passages actually handed to the model for one question |
| Relevance gate | a check that refuses to answer when no passage scores high enough |
| SQL | the language for asking a database for exact rows |
| Development set | questions used while building and tuning; scores on them are optimistic |
| Fully correct | every key fact present, no critical error, nothing cut off, and no opening that says the policy doesn't give the answer |
| Critical error | a serious mistake: a wrong table value, a known false statement, a wrong yes/no, a figure not in the context, or answering a question the policy doesn't cover |
| 95% interval | the range the true score is likely in, given how few questions were asked |
| McNemar's test | compares two systems using only the questions where they disagree; a small p means the difference is unlikely to be chance |
| Kappa | agreement between two graders, corrected for chance: 1 is perfect, 0 is chance |
