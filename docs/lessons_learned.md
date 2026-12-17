# Lessons learned

What building a question-answering system for a health insurance policy taught us, in plain language.

**Most wrong answers were not the model's fault.** In the v3.4 evaluation, 42 of 76 failures happened before the
model ever saw the evidence it needed. That finding, and the 30 lessons below it, came from six and a half weeks of
work on the package (after earlier notebook versions), 14 experiments, 963 test questions and many ideas that did
not survive. This page is for anyone learning
RAG, technical or not.

Each lesson follows the same pattern:
- **We expected:** the reasonable assumption we started with.
- **What happened:** what the measurements showed, with the number.
- **What we do now:** the change, if there was one.
- **Try this:** what you can take to your own project.

Every number comes from the project's published results, and each lesson links to its evidence. Some numbers come
from the *development set*, the questions we tuned the system on; those flatter the system, and the page says so.

## Contents

- [RAG in one minute](#rag-in-one-minute)
- [The lessons at a glance](#the-lessons-at-a-glance)
- Lessons: [the document](#1-the-document) · [finding the right passages](#2-finding-the-right-passages) ·
  [tables and numbers](#3-tables-and-numbers) · [the model and its instructions](#4-the-model-and-its-instructions) ·
  [measuring honestly](#5-measuring-honestly) · [making decisions](#6-making-decisions) ·
  [running on free resources](#7-running-on-free-resources) · [safety and privacy](#8-safety-and-privacy)
- [Ideas we tried and set aside](#ideas-we-tried-and-set-aside)
- [Mistakes we made](#mistakes-we-made)
- [If you start a RAG project tomorrow](#if-you-start-a-rag-project-tomorrow)
- [What is still unsolved](#what-is-still-unsolved)
- [Words used on this page](#words-used-on-this-page)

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

## The lessons at a glance

| # | Lesson | In one line |
|---|---|---|
| 1 | [Read the PDF the way a person does](#lesson-1-read-the-pdf-the-way-a-person-does) | Columns, headers and tables break a plain text export |
| 2 | [Tables are not text](#lesson-2-tables-are-not-text) | Look up numbers with a query; don't search for them |
| 3 | [Keep a table with the words that explain it](#lesson-3-keep-a-table-with-the-words-that-explain-it) | A table's title, introduction and footnotes are part of it |
| 4 | [People don't use the document's words](#lesson-4-people-dont-use-the-documents-words) | Search by meaning *and* by exact words |
| 5 | [An answer often lives in several places](#lesson-5-an-answer-often-lives-in-several-places) | Bring the neighbours of a passage, not just the passage |
| 6 | ["Found" is not the same as "read"](#lesson-6-found-is-not-the-same-as-read) | Check what the model actually received |
| 7 | [A setting tuned for one model doesn't fit the next](#lesson-7-a-setting-tuned-for-one-model-doesnt-fit-the-next) | Re-check every cut-off when you swap a model |
| 8 | [Let the model choose; let code compute and check](#lesson-8-let-the-model-choose-let-code-compute-and-check) | Language to the model, exact work to code |
| 9 | [Ask the model to show its reading, then check it](#lesson-9-ask-the-model-to-show-its-reading-then-check-it) | Checking a reading beats guessing it |
| 10 | [One general rule beats many special cases](#lesson-10-one-general-rule-beats-many-special-cases) | A fix should work for questions you haven't seen |
| 11 | [Watch for new kinds of error, not only the score](#lesson-11-watch-for-new-kinds-of-error-not-only-the-score) | A higher score can hide a new mistake |
| 12 | [Thinking helps a small model, within a budget](#lesson-12-thinking-helps-a-small-model-within-a-budget) | Slower, but 7 answers better |
| 13 | [Instructions have side effects](#lesson-13-instructions-have-side-effects) | A safety sentence became a habit |
| 14 | [Follow-up questions are harder than they look](#lesson-14-follow-up-questions-are-harder-than-they-look) | Three attempts at memory, none good enough |
| 15 | [Find where each failure starts](#lesson-15-find-where-each-failure-starts) | Search, context, gate or answer? |
| 16 | [Your development score flatters you](#lesson-16-your-development-score-flatters-you) | About 12 points of optimism |
| 17 | [Small test sets give wide error bars](#lesson-17-small-test-sets-give-wide-error-bars) | 96% can mean anything from 87% to 99% |
| 18 | [Always say which questions a number comes from](#lesson-18-always-say-which-questions-a-number-comes-from) | 96% and 64% are both true |
| 19 | [Check the checker](#lesson-19-check-the-checker) | Automatic grading makes mistakes too |
| 20 | [A metric depends on how it is computed](#lesson-20-a-metric-depends-on-how-it-is-computed) | Same answers, 0.851 or 0.886 |
| 21 | [Make every run repeatable](#lesson-21-make-every-run-repeatable) | Seed, pin and cache |
| 22 | [Change one thing at a time](#lesson-22-change-one-thing-at-a-time) | Otherwise you can't say what helped |
| 23 | [Write the decision rule before you look](#lesson-23-write-the-decision-rule-before-you-look) | Don't move the goalposts |
| 24 | [A change that breaks as much as it fixes is not progress](#lesson-24-a-change-that-breaks-as-much-as-it-fixes-is-not-progress) | 14 fixed and 15 broken is a step sideways |
| 25 | [Reverting is a result, not a failure](#lesson-25-reverting-is-a-result-not-a-failure) | Write down what didn't work |
| 26 | [Don't publish a number you can't back](#lesson-26-dont-publish-a-number-you-cant-back) | Compute published numbers from saved files |
| 27 | [Free hardware is enough to build and learn, not to be fast](#lesson-27-free-hardware-is-enough-to-build-and-learn-not-to-be-fast) | Plan for slow runs and disconnects |
| 28 | [Give the system the least access that works](#lesson-28-give-the-system-the-least-access-that-works) | The model writes SQL; the database says no |
| 29 | [Keep some questions secret, even from yourself](#lesson-29-keep-some-questions-secret-even-from-yourself) | You can't un-read a test question |
| 30 | [The source document can be wrong](#lesson-30-the-source-document-can-be-wrong) | Some "failures" are the policy's fault |
| 31 | [Who writes the test matters](#lesson-31-who-writes-the-test-matters) | Our questions were not real users' questions |

## 1. The document

### Lesson 1: Read the PDF the way a person does

- **We expected:** a PDF is text. Export it, cut it into pieces, done.
- **What happened:** the policy is printed in two columns, with a header and footer on every page and tables in the
  middle of the text. A plain export reads straight across both columns and mixes the header into sentences. The
  text export used before v3.1 had no premium tables at all and lost a list.
- **What we do now:** the text is read from the page layout:
  - column by column, with headers and footers dropped and tables extracted on their own;
  - the pieces (*chunks*) follow the policy's own sections, clauses and exclusion codes;
  - the build stops if any character on a page is unaccounted for.

  362 of 373 running-text sentences reach the chunks; the other 11 sit inside tables, which are stored separately.
  On new questions, no failure was traced to reading or chunking the document.
- **Try this:** before you tune anything, open a few chunks next to their PDF pages and read them. Count what got
  lost.

*Evidence:* [complex_documents.md](complex_documents.md#the-layout-and-the-structure).

### Lesson 2: Tables are not text

- **We expected:** cut tables into text like everything else, and search will find the right row.
- **What happened:** the premium tables hold 2,912 figures in rows that look almost identical.
  - *In the baseline*, the rows that answered the premium questions ranked 36th to 75th in keyword search.
  - *In v3.4*, table questions were 58% correct on new questions, against 82% for text questions, and 26 of the 76
    failures were table facts that search never found.

  Finding one premium by search is like finding one phone number by flipping through pages that all look the same.
- **What we do now:** the three numeric tables are database tables. The model writes one SQL query, and code checks
  and runs it. That is like opening the phone book at the right name. In v3.6, 20 of 20 table questions were correct
  on new medium-difficulty questions.
- **Try this:** sort your facts into two kinds: things people *read* (rules, definitions) and things they *look up*
  (prices, limits by age). Things looked up belong in a table and a query, not in a search index.

*Evidence:* [final_evaluation.md](final_evaluation.md#5-failure-analysis),
[complex_documents.md](complex_documents.md#thousands-of-figures-read-with-sql).

### Lesson 3: Keep a table with the words that explain it

- **We expected:** a table answers a question on its own.
- **What happened:** it rarely does.
  - A premium depends on which Sum Insured options a plan offers, and those are printed elsewhere.
  - A footnote marked `*` applies only to the ages from 66 up. In v3.5 every footnote travelled with every row, and
    5 answers repeated the over-66 footnote as a condition for younger people.
- **What we do now:**
  - *Linked text:* every table is linked to the sentences that introduce or explain it, and those are read with it.
    Questions that only a table answers had every key fact in front of the model for 0 of 12 before the tables were
    used, and 12 of 12 once the linked text was always included (development set).
  - *Footnotes:* a marked footnote goes only with the rows that carry the mark. Critical errors fell from 18 to 12 of
    80 (development set).
- **Try this:** store a table's title, its introducing sentence and its footnotes with it, and record which rows each
  footnote belongs to.

*Evidence:* [experiment 8](experiments.md#8-table-route-retrieval),
[experiment 13](experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80).

## 2. Finding the right passages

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

### Lesson 5: An answer often lives in several places

- **We expected:** the passage that best matches the question holds the answer.
- **What happened:** in this policy, 49 of the 187 chunks point to another section or an annexure. A list is
  announced in one place ("as listed below") and printed after it. The knee question
  [above](#rag-in-one-minute) needs four separate parts.
- **What we do now:**
  - *Neighbours:* each chosen passage brings the text it depends on: the next part of its section and its parent
    section.
  - *Named sections:* a section named in the question goes first.
  - *Scope rules:* the instructions keep a condition with its own cover.

  In v3.6, every evidence passage reached the model for 30 of 30 new text questions. These rules were not measured
  one by one, only together.
- **Try this:** count how often your document says "see Section X" or "listed below". If it's often, retrieve the
  neighbours of a match, not just the match.

*Evidence:* [complex_documents.md](complex_documents.md#clauses-that-point-to-other-sections).

### Lesson 6: "Found" is not the same as "read"

- **We expected:** if search finds the right passage, the model sees it.
- **What happened:** between search and the model sits a selection step with a reading budget of 1,500 tokens.
  - *Lost in selection:* in v3.4, 15 failures on new questions were found by search but never read.
  - *Crowded out:* some evidence did not fit, because only 21% of the context was evidence and the rest went to
    passages without it.
  - *Cut by a score:* some evidence was cut by a score threshold ([lesson 7](#lesson-7-a-setting-tuned-for-one-model-doesnt-fit-the-next)).
- **What we do now:** both are measured for every question: was the evidence *among the passages found*, and was it
  *in the context*? Closing the gap is still open.
- **Try this:** save exactly what the model received for every question. Many "the model got it wrong" stories turn
  out to be "the model never saw it".

*Evidence:* [final_evaluation.md](final_evaluation.md#5-failure-analysis).

### Lesson 7: A setting tuned for one model doesn't fit the next

- **We expected:** the reranker's cut-off score of −5 keeps out noise.
- **What happened:** the cut-off had been chosen for an earlier reranker and was never recalibrated.
  - *One baseline failure:* the right passage ranked 5th but scored −6.24, so it was thrown away. Only 708 of the
    1,500 tokens of context were used, and the model then refused to answer.
  - *v3.4:* 9 of the 15 "found but not read" failures had scored below the cut-off.
- **What we do now:** recalibrating it is first on the list of context fixes; it has not been done yet.
- **Try this:** when you swap a model, re-check every number tuned for the old one: score cut-offs, budgets, how many
  passages you keep.

*Evidence:* [results/baseline/](../results/baseline/README.md#the-16-failures),
[final_evaluation.md](final_evaluation.md#root-causes-largest-first).

## 3. Tables and numbers

### Lesson 8: Let the model choose; let code compute and check

- **We expected:** either hand-written code finds the table values, or the model does everything.
- **What happened:** neither worked well.
  - *Hand-written lookup patterns* answered 58% of table questions on new questions (v3.4).
  - *Code that built the query from the model's request* was tried twice and reverted: 14, then 23 of 36 lookups
    passed.

  What worked was splitting the job:
  - *the model* writes one SQL query, because understanding the question needs language;
  - *code* checks it (one SELECT, policy tables only, at most 50 rows);
  - *a read-only login* runs it;
  - *code* does the arithmetic, so every figure in an answer is either printed in the policy or computed exactly.
- **What we do now:** 20 of 20 table questions correct on new medium questions, and 13 of 14 table lookups on the
  development set's core 80.
- **Try this:** give the model the decisions that need understanding. Give code everything that must be exact:
  running queries, arithmetic, limits.

*Evidence:* [CHANGELOG](../CHANGELOG.md#unreleased-v35-numeric-tables-as-sql),
[results/live_test_medium50/](../results/live_test_medium50/).

### Lesson 9: Ask the model to show its reading, then check it

- **We expected:** to check a query, compare it with the question using patterns: does the age match, the plan, the
  city tier?
- **What happened:** the pattern check caught 6 real mistakes, but it also refused 5 correct queries. Patterns can't
  foresee every way of writing a value: "15 lakh", "fifteen lakh" or "15,00,000"; an age in months; a city where the
  table needs a tier.
- **What we do now:** with each query, the model writes down which words of the question it read for each value.
  - *A worked example:* for "15 lakh", the model writes that it read those words as a Sum Insured of 1,500,000.
  - *The checks:* code confirms that those words are really in the question, that they mean that value (names
    matched loosely, numbers read from digits or words, lakh and crore understood), and that the query uses exactly
    those values.
  - *The result:* on the development set's core 80, 42 → 51 of 80, with critical errors 12 → 6.
- **Try this:** when a model produces something structured, ask it for the evidence behind each choice, in a form
  code can check.

*Evidence:* [complex_documents.md](complex_documents.md#the-questions-words-against-the-tables-values),
[experiment 13](experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80).

### Lesson 10: One general rule beats many special cases

- **We expected:** when a question fails, add a pattern or a word to a list that covers it.
- **What happened:** patterns fit the questions they were written for. The v3.4 table lookup was written with the 113
  development questions in view. On new questions, the table facts it could not reach caused 13 of 35 failures. A
  list of words can never be complete, because people can name any city or any amount.
- **What we do now:** fixes must be general.
  - *Footnotes:* one rule covers every marked footnote.
  - *Values:* one check covers every value a query uses.
  - *Names:* they are taken from the tables themselves, not from hand-made word lists.
- **Try this:** before writing a fix, ask: "would this also fix a question I haven't seen?" If it only fixes this
  one, look for the cause instead.

*Evidence:* [experiment 10](experiments.md#10-r1-table-cards-on-fresh-v3),
[how_it_works.md](how_it_works.md#3c-the-sql-step-v35-onwards-part-of-the-current-system-v36).

### Lesson 11: Watch for new kinds of error, not only the score

- **We expected:** a fix that raises the score is a good fix.
- **What happened:** fix 2 added ages as numbers next to the printed age bands. It raised the core-80 score from 42 to
  46, but the new columns misled one answer into a maximum renewal age the policy does not have: a new kind of
  mistake. The reading check of lesson 9 later reached 51 without those columns.
- **What we do now:** fix 2 was undone. For every change, we read the answers it broke, not only the total.
- **Try this:** after a change, list the answers that went from right to wrong and read each one. A new *kind* of
  error matters more than one point of score.

*Evidence:* [CHANGELOG](../CHANGELOG.md#unreleased-v36-the-current-system).

## 4. The model and its instructions

### Lesson 12: Thinking helps a small model, within a budget

- **We expected:** "thinking", where the model reasons before it answers, is slow. Maybe we could skip it.
- **What happened:**
  - *Thinking off:* answers came 5 times faster (9.5 s instead of 47.4 s), but 7 correct answers were lost and none
    were gained (p = 0.016). Two new wrong yes/no answers appeared.
  - *Thinking on, budget reached:* when thinking hit its cap of 1,024 tokens, 3 of 8 answers were wrong, against 14
    of 239 otherwise. That is an association, not proof: hard questions also make for long thinking.
- **What we do now:** thinking stays on, capped at 1,024 tokens, after which the model is told to answer.
- **Try this:** on documents full of conditions and exceptions, test reasoning on and off on the same questions before
  you trade accuracy for speed.

*Evidence:* [experiment 5](experiments.md#5-thinking-off),
[final_evaluation.md](final_evaluation.md#the-answer-stage-read-one-by-one-judgement).

### Lesson 13: Instructions have side effects

- **We expected:** telling the model "if the answer cannot be found, reply 'Not specified in the provided policy
  text.'" would keep it honest.
- **What happened:** the model started using that sentence as an opening line.
  - *Disowned answers:* in v3.4, 9 answers applied the right rule but opened with the refusal sentence, disowning a
    correct answer.
  - *A preface, not a refusal:* in 10 of the 11 answers that opened with it, an explanation followed.
  - *False premises:* when the context held the answer, questions built on a false premise were answered wrongly 5
    times in 14, against 12 times in 233 otherwise.
- **What we do now:** a reworded instruction is on the list of ideas. It has to be tested on unseen questions first,
  so it has not been changed yet.
- **Try this:** read a sample of answers looking for habits your instructions created, not only for wrong facts.

*Evidence:* [final_evaluation.md](final_evaluation.md#the-answer-stage-read-one-by-one-judgement).

### Lesson 14: Follow-up questions are harder than they look

- **We expected:** to rewrite a follow-up such as "Does it apply after an accident?" into a complete question using
  the conversation, then answer it as usual.
- **What happened:** three versions in three runs, and none was significantly better than no memory (final run: 21
  against 19 of 32, p = 0.73). Each fix moved the failure somewhere else:

  | Run | How the rewrites failed |
  |---|---|
  | 1 | they copied figures from earlier answers (4 of 18) |
  | 2 | they used vague names such as "the policy" |
  | 3 | they pointed "it" at the wrong thing, or were garbled (8 of 27) |

  Asked as complete questions, the same follow-ups were right 32 times out of 32.
- **What we do now:** memory is off, and each question is answered as typed.
- **Try this:** test the rewriting step on its own. If complete questions score far higher than rewritten ones, the
  rewriter is the bottleneck, not the search or the answer.

*Evidence:* [experiment 6](experiments.md#6-conversation-memory), [results/memory/](../results/memory/).

## 5. Measuring honestly

### Lesson 15: Find where each failure starts

- **We expected:** a wrong answer means the model needs a better prompt.
- **What happened:** placing each failure at the *first* stage that lost what the answer needed told another story.
  - *The baseline:* 8 of 16 failures never had the evidence in front of the model.
  - *v3.4, 76 failures on new questions:* search 26, context selection 15, the relevance gate 1, and the answer 34.

  All 26 search failures were table facts. That is why v3.5 rebuilt the tables, not the prompt.
- **Try this:** for every failure, ask in order: was the evidence *found*? Was it *in the context*? Did the *gate* let
  the question through? Only then blame the *answer*.

*Evidence:* [experiment 1](experiments.md#1-baseline), [final_evaluation.md](final_evaluation.md#5-failure-analysis).

### Lesson 16: Your development score flatters you

- **We expected:** the score on our 113 development questions predicts real performance.
- **What happened:** v3.4 scored 89.4% on that set and 77.5% on 329 questions written afterwards. That is about 12
  points of optimism from having read the set and tuned on it.
- **What we do now:** decisions are made on questions written after the system was built. Some sets are held back
  unread, such as 47 of the 127 questions of the SQL set.
- **Try this:** split your questions before you start, and don't look at the test part until a decision is due.

*Evidence:* [experiment 12](experiments.md#12-evaluation-of-v34-on-every-question-set).

### Lesson 17: Small test sets give wide error bars

- **We expected:** 88 test questions are plenty.
- **What happened:**
  - *Detecting a change:* 88 questions can reliably detect only a difference of about 15 points.
  - *Reading a score:* 48 of 50 sounds like 96%, but the 95% interval runs from 87% to 99%.
  - *Proving a gain:* R1 fixed 6 table questions and broke 2 (p = 0.29). To be convincing, it would have needed about
    10 fixed.
- **What we do now:** every result comes with an interval. Two systems are compared only on the questions where they
  disagree (McNemar's test), reported as "fixed" and "broken".
- **Try this:** report "15 fixed, 3 broken" rather than "39 → 51". It shows how much really changed.

*Evidence:* [experiment 1](experiments.md#1-baseline), [experiment 11](experiments.md#11-final-round-r1-against-v34-on-fresh-v4).

### Lesson 18: Always say which questions a number comes from

- **What happened:** v3.6 scores 96% on 50 new medium questions and 64% on the development set's core 80. Both are
  true, and neither is "the accuracy".
  - *The medium set* has no trick or multi-step questions.
  - *The core 80* is full of them, and the fixes were found on it.
- **Try this:** put the question set next to every number you publish, including in a README.

*Evidence:* [README](../README.md#results).

### Lesson 19: Check the checker

- **We expected:** automatic checks against written answer keys are objective.
- **What happened:** the checker made mistakes of its own.
  - *Wrong verdicts:* the first checks marked 5 correct answers wrong and missed 1 false statement.
  - *Words, not claims:* one check passed an answer that used the key's words ("24-month", "list") in the very
    sentence that denied them.
  - *Formatting:* bold text hid a refusal from the refusal check.
  - *Strict keys:* one of the two v3.6 medium-set failures was a correct answer worded differently from the key.
  - *Agreement with a person:* on blind labels, agreement was only kappa 0.52 on one set. So R1, which looked better,
    was not adopted: its scores could not be trusted.
- **What we do now:** checks are corrected when they disagree with a careful reading for a clear reason, and compared
  with a person's blind labels.
- **Try this:** have a person grade a sample blind, compare with your automatic grader, and fix the grader before you
  believe it.

*Evidence:* [experiment 2](experiments.md#2-correcting-the-checks), [experiment 10](experiments.md#10-r1-table-cards-on-fresh-v3),
[CHANGELOG](../CHANGELOG.md#unreleased-v37-the-policy-calculator-in-progress).

### Lesson 20: A metric depends on how it is computed

- **What happened:** the baseline's groundedness, the share of each answer supported by its context, scored by
  HHEM, was first published as 0.851. Measured again with the package, it was 0.886. The answers were the same; only
  the way they were split into sentences differed. HHEM also flags correct paraphrases, so its "unsupported" rate is
  an upper estimate.
- **Try this:** record exactly how a metric was computed (code version, settings, splitting) next to every number.

*Evidence:* [experiment 1](experiments.md#1-baseline), [results/baseline/](../results/baseline/README.md).

### Lesson 21: Make every run repeatable

- **We expected:** a language model gives different answers every time, so results can't be reproduced.
- **What happened:** three things made runs repeatable:
  - *seeding:* the randomness is seeded from each prompt;
  - *pinning:* the models are fixed to exact versions;
  - *caching:* every reply is stored under its prompt.

  Three separate sessions rebuilt the same contexts and prompts for all 113 questions and reached the same verdicts.
- **Try this:** seed, pin and cache from day one. It is what lets you say "this change caused that difference".

*Evidence:* [experiment 4](experiments.md#4-reproduction).

## 6. Making decisions

### Lesson 22: Change one thing at a time

- **What happened:**
  - *v3.1* changed three things at once: chunks from the PDF, a new reranker and a new answer model. It went from 11
    to 17 of 24 questions, with 6 fixed and none broken, but nobody can say which change mattered.
  - *v3.4:* the gain on everyday wording (20 → 25 of 28) arrived together with a new table lookup, so it can't be
    credited to the new embeddings alone.
- **What we do now:** an experiment changes one thing. The embedding test changed only the embedding model.
- **Try this:** if several things must change, change them in steps and measure each step.

*Evidence:* [experiment 3](experiments.md#3-v26-against-v31), [experiment 9](experiments.md#9-neon--table-route-full-answers).

### Lesson 23: Write the decision rule before you look

- **We expected:** to look at the results, then decide.
- **What happened:** R1, a searchable card for every table row, did better on table questions in both rounds: +8 by
  the checks and +4 by a person. But the rule fixed in advance asked for *significantly* better, and it wasn't.
  Combining the two rounds afterwards would have meant choosing the test after seeing the answers. So R1 was not
  adopted.
- **What we do now:** most experiments (5 to 11) fixed their rule before any answer was generated, and the last two
  rounds also fingerprinted it.
- **Try this:** write "we adopt X if ..." in a file, save it, then run. If the result is close, the rule decides,
  not your hopes.

*Evidence:* [experiments 10 and 11](experiments.md#11-final-round-r1-against-v34-on-fresh-v4).

### Lesson 24: A change that breaks as much as it fixes is not progress

- **What happened:** the policy calculator (v3.7) made fewer critical errors (4 against 6). But it fixed 14 answers
  and broke 15, and scored 49 and then 50 of 80, against v3.6's 51.
- **What we do now:** it is not merged. It needs another round of fixes, measured on questions it was not built on.
- **Try this:** read the list of broken answers as carefully as the list of fixed ones. Every broken answer was right
  before your change.

*Evidence:* [experiment 13](experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80).

### Lesson 25: Reverting is a result, not a failure

- **What happened:** three merged approaches were reverted because they missed criteria set in advance, and five
  other ideas were measured and set aside ([the table below](#ideas-we-tried-and-set-aside)). Each one taught us
  something the next version used.
- **Try this:** keep a written record of what did not work and why. It saves the next person, often you, from trying
  it again.

### Lesson 26: Don't publish a number you can't back

- **What happened:**
  - *Withdrawn figures:* earlier documents quoted results for the hard-question set (about 5 of 15 right). The
    outputs behind them were not kept, so the figures can't be checked. They were withdrawn and are now listed as
    unverifiable.
  - *Small miscounts:* drafts of this documentation had them too, such as a median off by 0.1 and a count off by one.
    They were caught by recomputing the numbers.
- **What we do now:** every results folder stores the scores per question and a fingerprint (sha256) of each input,
  and a test recomputes the headline numbers.
- **Try this:** produce published numbers from saved files with a script, never by hand.

*Evidence:* [experiments.md](experiments.md#not-run-or-not-verifiable),
[`tests/test_published_results.py`](../tests/test_published_results.py).

## 7. Running on free resources

### Lesson 27: Free hardware is enough to build and learn, not to be fast

- **What happened:** everything ran on one free Colab T4 GPU (16 GB). The 8-billion-parameter model was loaded in
  4-bit, next to the embedding model and the reranker, with a peak of 9.7 GB. The costs were time and interruption:
  - *Long runs:* a fresh run of 80 questions took 5.5 hours.
  - *Slow answers:* the median answer takes 75 s, and 145 s for table questions.
  - *Disconnects:* Colab sessions drop.
- **What we do now:**
  - runs go in batches;
  - notebooks resume where they stopped, reusing every reply already made;
  - each result is saved after every question.
- **Try this:** design for interruption from the start. Save after every step, and make a rerun skip finished work.

*Evidence:* [free_and_open_resources.md](free_and_open_resources.md#working-within-a-free-t4).

## 8. Safety and privacy

### Lesson 28: Give the system the least access that works

- **What happened:** the model writes SQL, and a model can write a harmful query by mistake.
- **What we do now:** several layers stop it.
  - *Before running:* code accepts only one SELECT on the policy tables, with listed functions and at most 50 rows.
  - *While running:* a database login that can only read those tables runs it, with a 5-second timeout.
  - *Around each run:* the live test confirms both logins are read-only and fingerprints the database.
  - *Passwords:* they live in Colab secrets, never in code.
- **Try this:** assume the model will one day write something harmful, and make sure the database can't let it.

*Evidence:* [db/README.md](../db/README.md), [how_it_works.md](how_it_works.md#3c-the-sql-step-v35-onwards-part-of-the-current-system-v36).

### Lesson 29: Keep some questions secret, even from yourself

- **What happened:** once you've read a question while tuning, you can't un-read it ([lesson 16](#lesson-16-your-development-score-flatters-you)).
- **What we do now:**
  - *Unseen questions:* blind sets are never used for tuning, and 47 questions of the SQL set are held back.
  - *Private files:* question sets and keys that quote the policy stay private, and results publish only scores and
    the fingerprint of each private file.
  - *Overlap check:* every publish is checked for 7-word overlaps with the private files. It once caught an example
    question written for the README that came too close to a private test question; the example was replaced
    before publishing.
- **Try this:** keep a locked test set, and check what you publish against it with a script.

### Lesson 30: The source document can be wrong

- **What happened:** the policy contradicts itself in at least three places. For example, Annexure B's title says
  non-medical items are not covered, while Section 4.3 pays them. Four v3.4 answers followed the title and failed the
  checks; a person judged two of them correct.
- **What we do now:** the contradictions are recorded, and answers that follow one side are read by hand. Handling
  them well is unsolved.
- **Try this:** when the system "fails" the same way again and again, check whether the document itself disagrees with
  your answer key.

*Evidence:* [evaluation.md](evaluation.md#questions-without-a-single-right-answer).

### Lesson 31: Who writes the test matters

- **What happened:** the questions and answer keys were written by the AI assistant that helped build the system.
  That made them consistent and quick to produce. But they may share its blind spots, and they are not real users'
  questions.
- **What we do now:** a person labelled 96 answers blind across two sets, and every result names this limit.
- **Try this:** collect real users' questions as early as you can, and have a person grade a sample.

*Evidence:* [experiments 10 and 11](experiments.md#10-r1-table-cards-on-fresh-v3).

## Ideas we tried and set aside

Each idea was built, measured on questions it had not been tuned on (where possible), and then set aside:

| Idea | Result | Decision | What it taught |
|---|---|---|---|
| Thinking off, for speed | 7 answers lost, 0 gained (p = 0.016) | not adopted | lesson 12 |
| Conversation memory, three versions | final run 21 vs 19 of 32 follow-ups (p = 0.73) | off by default | lesson 14 |
| A search card for every table row (R1), two rounds | table questions 24 vs 20 on fresh v4, judged by a person (p = 0.29) | not adopted | lessons 19, 23 |
| The SQL step's question for a missing detail no longer ending the answer | missed its success criteria on the development set | reverted (#12) | lesson 25 |
| Table requests checked and built by code (two versions) | 14, then 23 of 36 lookups on the 100-question SQL set | reverted (#14, #16) | lesson 8 |
| Ages also as numbers (fix 2) | 46 of 80, against 51 for v3.6 without it; one invented renewal age | not adopted | lesson 11 |
| The policy calculator in the pipeline, two runs | 49 and 50 of 80, against v3.6's 51; 14 fixed, 15 broken | not merged yet | lesson 24 |

## Mistakes we made

| Mistake | What it cost | What catches it now |
|---|---|---|
| Three changes in one version (v3.1) | no way to say which change helped | one change per experiment |
| Lookup patterns written while looking at the questions | table facts missed on new questions | fixes must be general; decisions on new questions |
| Trusting the checks before checking them | 5 correct answers marked wrong, 1 false statement missed | blind labels from a person |
| A formatting blind spot in the grader | bold text hid a refusal | the checks read answers without bold markers |
| A cut-off carried over from an older reranker | evidence thrown away while the context was half empty | not yet: recalibration is the next context fix |
| A notebook not tested at the edges | the live test's chart crashed at exactly 100% correct | edge cases (all right, all wrong) tested before release |
| Figures quoted without their saved outputs | the figures had to be withdrawn | scores per question, and tests that recompute them |
| A public example too close to a private question | caught before publishing | a 7-word overlap check on every publish |

## If you start a RAG project tomorrow

1. **Read your document as a person would**, and count what text extraction loses (lesson 1).
2. **Separate facts people read from values they look up**, and put the values in tables (lesson 2).
3. **Write test questions before you build**, some in your users' words, each with an answer key and the passages
   that hold the evidence. Lock part of them away (lessons 4, 16, 29).
4. **Build the simplest system first and measure it.** It is your baseline.
5. **Save what happens at every stage for every question**: passages found, context, gate decision, answer
   (lessons 6, 15).
6. **Seed, pin and cache**, so a run can be repeated (lesson 21).
7. **Write the decision rule before each experiment, and change one thing** (lessons 22, 23).
8. **Prefer fixes that would help unseen questions**; avoid word lists (lesson 10).
9. **Let code do exact work**: queries, arithmetic, limits (lesson 8).
10. **Check your grader against a person** before you trust it (lesson 19).
11. **Give the model the least access that works** (lesson 28).
12. **Publish every number with its question set and an interval** (lessons 17, 18, 26).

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
| Thinking | the model reasoning step by step, hidden, before it writes the answer |
| 4-bit | a way to store a model's weights in less memory, so a large model fits on a small GPU |
| SQL | the language for asking a database for exact rows |
| Development set | questions used while building and tuning; scores on them are optimistic |
| Fully correct | every key fact present, no critical error, nothing cut off, and no opening that says the policy doesn't give the answer |
| Critical error | a serious mistake: a wrong table value, a known false statement, a wrong yes/no, a figure not in the context, or answering a question the policy doesn't cover |
| 95% interval | the range the true score is likely in, given how few questions were asked |
| p (McNemar) | how likely a difference this large would be by chance, counting only the questions where two systems disagree |
| Kappa | agreement between two graders, corrected for chance: 1 is perfect, 0 is chance |
| sha256 | a fingerprint of a file: any change to the file changes it |
