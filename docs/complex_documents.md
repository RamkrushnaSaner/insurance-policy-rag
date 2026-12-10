# Reading a complex policy with open models

A health insurance policy is not a list of separate facts. One answer often needs a cover, its conditions, an
exclusion, a waiting period and a table, each printed in a different section. A footnote may apply to some rows of a
table only. Amounts are written in lakh and crore, and in a few places the policy contradicts itself.

This page shows how the project handles that with free and open components only. For each difficulty of the
my:Optima Secure policy it gives what the system does and what was measured. Each section links to the evidence for
its numbers, and where a design choice was not measured on its own, the page says so. The stack, its licences and
the effort behind it are in [Built with free and open resources](free_and_open_resources.md).

## At a glance

| Difficulty | What the system does | Result, and the questions it was measured on |
|---|---|---|
| A two-column PDF, with tables inside the text | A chunker reads the page layout and keeps sections, clauses and exclusion codes whole | 362 of 373 running-text sentences reach the chunks; the other 11 are inside tables, which are extracted separately (v3.4; v3.6 uses the same text chunks) |
| Clauses that point to other sections | Sections named in the question, neighbouring passages and the text linked to a table are added to what the model reads | every evidence passage reached the model for all 30 new text questions (v3.6, medium set) |
| Tables that need the text around them | Every printed table is linked to the text that explains it, and that text is read with the table | table-only questions with every key fact in the context: 0 → 12 of 12 (v3.4, development set) |
| Everyday words against the policy's terms | A search by meaning and a search by exact words, then a reranker that reads the question with each passage | search by meaning: recall@10 0.955 → 0.993 with Qwen3 vectors; 21 of 21 everyday questions correct (v3.6, medium set) |
| Thousands of printed figures | The numeric tables are SQL tables. The model writes one query, code checks it, a read-only login runs it, and code does the arithmetic | table questions: 58% correct in v3.4 → 20 of 20 in v3.6 (two different sets of new questions) |
| Footnotes that apply to some rows only | A marked footnote goes with a row only when the row carries the mark | critical errors 18 → 12 on 80 questions (development set) |
| Lakh, crore, ages in months, a city instead of a tier | The model states the question's words for each value it uses, and code checks them | 42 → 51 of 80, critical errors 12 → 6 (development set) |
| Conditions and exceptions inside long clauses | Qwen3-8B thinks before it answers | without thinking: 7 answers lost, none gained, p = 0.016 (development set) |
| A wrong figure is worse than none | Arithmetic in code; every figure in an answer is checked against the context | 1 answer in 311 with a figure not in its context, a correct subtraction (v3.4); none in 50 (v3.6) |
| Questions the policy cannot answer, or that lack a detail | A relevance gate and a refusal rule; the SQL step asks for a missing age or city | declined 29 of 29 (v3.4, new questions); asked back 4 of 4 (v3.6, development set) |
| A policy that contradicts itself | Nothing specific yet: the conflicts are recorded, and answers that follow one side are read by hand | **not solved**: the one development question about a conflict failed (v3.6) |

The question sets differ. *New questions* were written after the system was built and never used to tune it; the
*development set* is where changes were found, so its numbers are optimistic
([evaluation.md](evaluation.md#the-question-sets)).

## What makes this policy hard

Measured on the policy and its 187-chunk file. Both are private, because they hold the policy's text; the counts
below hold none of it.

- **Layout.** 26 pages in two columns, with a running header and footer on every page and tables inside the text.
- **Structure.** 70 sections, with numbered sub-sections, lettered clauses and 18 exclusion codes (`Excl01`–`Excl18`).
- **Cross-references.** 49 of the 187 chunks name another section or an annexure, 78 references in all. Six covers
  (home care, the costs before and after a hospital stay, organ donor, air ambulance and daily cash) refer back to the
  main hospital cover in Section 3.1.
- **Tables.** 27 printed tables over 32 page parts. The premiums alone are 4 printed tables (2 plans × 2 city tiers)
  of 91 ages × 8 Sum Insured columns: 2,912 figures in near-identical rows. 9 tables carry footnotes, 12 in all.
- **Amounts and places.** Amounts in lakh and crore, with Indian digit grouping (30,00,000). The premium depends on a
  city tier, which the places listed in the policy decide.
- **Contradictions.** At least three places where the policy disagrees with itself
  ([the list](evaluation.md#questions-without-a-single-right-answer)).

**An example.** Take the quick start's question: *is a knee replacement after a road accident covered in the first
year?* It is an illustration: the public hard-question set has a similar question, which is not scored. A careful
reader needs four parts of the policy:
1. the cover for hospital stays (Section 3.1);
2. the waiting period for named illnesses and procedures (`Excl02`, in Section 10.1);
3. that exclusion's list of procedures, printed below it, where a knee replacement falls under the policy's wording
   for joint replacement;
4. the exception for accidents inside that exclusion, and the separate first-30-days waiting period (`Excl03`), which
   has the same exception.

No single passage holds the whole answer. The rest of this page is about questions like this one.

## 1. Getting the document into searchable form

### The layout and the structure

- **Problem.** A plain text export reads straight across both columns, mixes the running header into sentences and
  flattens tables. The text export used before v3.1 had no premium tables at all and lost a list in Annexure B.
- **What the system does.** The text is read from the PDF's own text layer with pdfplumber, so every character stays
  as printed.
  - *Reading order:* a line that crosses the middle of the page is full width. Between full-width lines, the left
    column is read before the right, and a paragraph that runs on into the next column or page is joined up.
  - *Headers and footers:* lines repeated in the same place on at least half the pages are left out.
  - *Tables:* each table's area, found from its ruling lines, is kept out of the text and extracted on its own:
    32 page parts, 4,408 cells.
  - *Units:* a chunk never mixes sections. Inside a section, lettered clauses and the exclusion codes are units.
    Blocks are packed up to about 320 tokens, and only a block longer than 450 tokens is cut, at sentence ends.
  - *Labels:* every chunk carries a label such as `Section 4.4 - Plus Benefit`. The model sees it above the passage,
    and the search reads it too.
  - *Checks:* the extraction stops if any character on a page is unaccounted for, and the chunking stops if any text
    was changed.

  The chunking rules are those of the repository's chunker,
  [`ingest/optima_secure_pdf.py`](../src/policy_rag/ingest/optima_secure_pdf.py). The chunk file used since v3.4
  comes from a private ingestion bundle that also extracts the tables ([data/README.md](../data/README.md)).
- **Evidence** (v3.4, on the PDF and the chunk file;
  [final_evaluation.md](final_evaluation.md#6-chunking-ingestion-embeddings-and-indexing)).
  - *Coverage:* 362 of 373 sentences of the running text reach the chunks. The other 11 are inside tables that text
    extraction flattens, and those tables are extracted separately.
  - *Splits:* none of the 219 text evidence passages of the 329 new questions was split across two chunks.
  - *Failures:* none of the failures measured started in ingestion or chunking.

### Tables written as sentences

- **Problem.** A cell on its own ("10 L") means nothing to a search engine. In v3.4 the largest cause of failure on
  new questions was a fact printed only in a table: 26 of 76 failures were lost in search, every one of them a table
  fact ([final_evaluation.md](final_evaluation.md#5-failure-analysis)).
- **What the system does** (v3.5 onwards). Every table except the three numeric ones is written out as sentences
  from its printed cells:
  - *Tables of facts and worked examples:* one chunk per printed row (for two tables, per printed column), starting
    with the table's heading line (section, title, page and the sentence that introduces the table).
  - *Lists:* one chunk per list, with its introducing sentence and every item in printed order. The list chunk
    carries the sentence above the list, so an exception written there travels with the list.
  - *The result:* 21 tables and lists became 78 of the 187 chunks.
  - *The checks:* the build stops unless every number printed in a table is in its chunks, and no chunk holds a
    number that the table, its notes or its introduction does not print.
- **Evidence.** The same idea, a searchable card for every table row, was tested earlier as R1: it removed all 13
  search failures of facts printed only in a table, in two rounds of new questions
  ([experiments 10 and 11](experiments.md#10-r1-table-cards-on-fresh-v3)). v3.5 uses it for the non-numeric tables;
  that change was not measured on its own.

## 2. Finding everything an answer needs

### Everyday words and the policy's terms

- **Problem.** People ask in their own words, and the policy uses its own terms: "delivery" for maternity, "kidney
  stones" for calculus diseases. Exact terms matter too: section numbers, plan names, exclusion codes.
- **What the system does.** It runs two searches, then one reranker
  ([how_it_works.md](how_it_works.md#1-search-two-legs-one-union)).
  - *Search by meaning:* Qwen3-Embedding-0.6B vectors, stored in Postgres with pgvector.
  - *Search by exact words:* BM25, with a tokenizer that keeps `4.7.1` and `excl06` whole.
  - *Merging:* the two lists are merged by reciprocal rank fusion, and nothing is cut.
  - *Reranking:* bge-reranker-v2-m3 reads the question together with every candidate and orders them.
- **Evidence.**
  - *The baseline* (BGE-small vectors) was weaker on everyday wording: 20 of 28 fully correct, against 59 of 66 in
    policy wording ([results/baseline/](../results/baseline/README.md#the-16-failures)). The question about delivery
    never found the maternity section.
  - *Qwen3 vectors,* on the same questions, everything else unchanged: recall@10 of the search by meaning
    0.955 → 0.993 ([experiment 7](experiments.md#7-qwen3-embeddings-from-neon)).
  - *v3.4* on the same development set: everyday wording 25 of 28, policy wording 56 of 66. The table route changed
    at the same time, so this is not the vectors alone.
  - *New questions:* 74.5% everyday against 76.2% policy wording in v3.4 (329 questions), and 21 of 21 everyday
    questions correct in v3.6 (medium set).

### Clauses that point to other sections

- **Problem.** A search that returns only the passages that best match the question misses what they depend on: the
  list "below", the parent section, or the main cover a benefit refers back to.
- **What the system does.** The context builder ([how_it_works.md](how_it_works.md#3-building-the-context)) fills
  1,500 tokens in this order:
  1. *Named sections:* when every content word of a section heading is in the question, that section and its
     sub-sections go first (at most two).
  2. *Best passages:* the reranked passages scoring at least −5. Weak passages are never used as filler.
  3. *Neighbours:* each passage brings the text it depends on. That is the next chunk of its section, and once more
     when a chunk ends by pointing to a list below; the previous chunk or the parent section; and the other year of a
     plan table.

  The prompt adds scope rules: a condition applies only to the cover named in its own section, a list from another
  section is not presented as part of the cover asked about, and a list that a passage says follows is included.
- **Evidence.** These rules came from mistakes in earlier answers and were not measured one by one. What was measured
  is whether the evidence reached the model:
  - *v3.4, 329 new questions:* every key fact was in the context for 85.3% of answerable questions, and 15 failures
    were found by the search but not read. Questions spanning several sections: 5 of 8.
  - *v3.6, medium set:* every evidence passage reached the model for 30 of 30 text questions (context recall 1.00).
  - *Still open:* a long list can be crowded out of the budget, and evidence scoring below −5 is never read.

### Tables that need the text around them

- **Problem.** A table rarely answers on its own. A premium depends on the Sum Insured options a plan offers, which
  are printed elsewhere; a list of items is paid by a cover described in another section.
- **What the system does.** Every printed table is linked to the text that explains it, found from the PDF's reading
  order: the sentence that introduces it, text in the same clause, its notes, and text elsewhere that refers to it.
  - *Links:* 21 of the 27 tables are tied to text that introduces or refers to them; the other 6 are described only
    by their caption or heading. A few links are set by hand, each with its reason: the premium pages, for example,
    carry no text of their own, and only one section points to them.
  - *`read_with` (v3.5):* this link names text an answer from a numeric table must be read with, such as the Sum
    Insured options of each plan (11 links).
  - *In the context:* when the SQL step reads a numeric table (v3.5 onwards), or the table route read a table (v3.4),
    the linked text is placed in the context whatever its search score. Since v3.5 the other tables are chunks of
    their own section, searched like the rest of the text.
- **Evidence.** Experiment 8, on the 12 development questions that only a table answers: every key fact in the
  context for 0 → 11 of 12 with the tables, and 12 of 12 once the linked text was always placed in the context
  ([experiment 8](experiments.md#8-table-route-retrieval)).

## 3. Reading tables exactly

### Thousands of figures, read with SQL

- **Problem.** The 2,912 premium figures sit in near-identical rows, which a search engine struggles to tell apart.
  In the baseline, where premium rows
  were text chunks, the rows that answered the premium questions ranked 36th to 75th in one BM25 index over the
  whole policy. In v3.4, with fixed queries chosen by hand-written patterns, 58% of table questions were correct on
  new questions (49 of 84).
- **What the system does** (v3.5; [how_it_works.md](how_it_works.md#3c-the-sql-step-v35-onwards-part-of-the-current-system-v36)):
  - *Tables as printed:* premiums, check-up limits and deductible discounts are Postgres tables in their printed
    layout, with each column's printed heading in its comment.
  - *The model's reply:* a schema card read from the database shows the model each table, its headings, the values
    its columns hold and its footnotes. The model replies with one SQL query, a question about a missing detail,
    "not in the tables" or "text only".
  - *Checks:* code checks the query with sqlglot (one SELECT, policy tables only, listed functions, at most 50 rows).
    A login that can read only these tables runs it, with a 5-second timeout, and the model gets up to two
    corrected tries.
  - *Arithmetic:* differences, totals and discounts are computed by code in exact decimals, never by the model, so a
    figure in the answer is either printed or computed exactly.
- **Evidence.** In v3.6, 20 of 20 table questions on the medium set were correct (14 with the first query, 5 after
  one send-back, 1 after two), and 13 of 14 table lookups on the development set's core 80
  ([results/live_test_medium50/](../results/live_test_medium50/), [results/core80_stages/](../results/core80_stages/)).

### Footnotes that apply to some rows only

- **Problem.** A mark such as `*` ties a footnote to some rows only: in the premium tables, the ages from 66 up. v3.5
  passed every footnote with every row, and 5 answers repeated it as a condition for ages it does not concern.
- **What the system does** (fix 1, v3.6). A footnote that starts with a mark is kept only when a row read carries that
  mark.
- **Evidence.** On the core 80: 39 → 42 of 80, and critical errors 18 → 12 (development set, one run each,
  [experiment 13](experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80)).

### The question's words against the table's values

- **Problem.** A question may write "15 lakh", "fifteen lakh" or "15,00,000"; give an age in months; or name a city
  where the table needs a tier. v3.5 compared each query with the question using patterns, which caught 6 real
  mistakes but also refused 5 correct queries.
- **What the system does** (fix 3, v3.6; [`sql_reading.py`](../src/policy_rag/sql_reading.py)). With its query, the
  model states, for every value it uses, the question's own words for it. Code then checks four things:
  1. the words are in the question;
  2. they mean that value: names are matched with rapidfuzz against the names the tables list, and numbers are read
     from digits or words with text2num, with lakh and crore as units and months as years;
  3. the query uses exactly those values;
  4. the tables print the value.

  A place the policy lists decides its tier, even when the question states another tier. A disagreement goes back to
  the model with the reason. The names come from the tables, not from word lists.
- **Evidence.** On the core 80, adding the reading check took 42 → 51 of 80 and critical errors 12 → 6. From v3.5 to
  v3.6: 15 fixed, 3 broken, p = 0.008. These are development results: the fixes were found on these questions.

## 4. Answering carefully

### Conditions and exceptions

- **Problem.** Most answers turn on a condition, a limit or an exception inside a long clause, or on a qualifier at
  the end of a sentence.
- **What the system does.** Qwen3-8B, in 4-bit, reasons in a hidden block of up to 1,024 tokens, then writes the
  answer. Its sampling is seeded from the prompt, so the same question with the same context gives the same answer.
- **Evidence.** With thinking off, the development test split went from 79 to 72 of 88: 7 answers lost, none gained,
  p = 0.016, and two new wrong yes/no answers ([experiment 5](experiments.md#5-thinking-off)). Thinking does not fix
  everything: on v3.4's new questions, read one by one, 8 answers still missed or misread a qualifier that was in
  front of them.

### Figures that must not be invented

- **Problem.** In an insurance answer, a wrong amount is worse than no amount.
- **What the system does.** The model never does arithmetic (above). After each answer, code lists every figure that
  is in neither the context nor the question. With the SQL step, such an answer is replaced by the rows written out
  plainly.
- **Evidence.** In v3.4, 1 of 311 answered new questions had a figure not in its context, and that figure was a
  correct subtraction. In v3.6, none of the 50 medium-set answers had one.

### Knowing when not to answer

- **Problem.** Some questions have no answer in the policy. Others lack a detail, such as an age or a city, that
  decides the answer.
- **What the system does.**
  - *Relevance gate:* if the best reranker score is below −5, the reply is a fixed refusal sentence, and the model is
    not called.
  - *The prompt:* it tells the model to say what the context does not show.
  - *The SQL step:* it asks one question back when a detail is missing and the rows for every choice would not fit.
- **Evidence.**
  - *v3.4, new questions:* 29 of 29 not-answerable questions declined; the gate refused 2 of 300 answerable ones.
  - *v3.6, core 80:* 4 of 4 declined, and 4 of 4 missing details asked back.

### A policy that contradicts itself

- **Problem.** Annexure B's title says non-medical items are not covered, while Section 4.3 pays them; there are two
  more conflicts ([the list](evaluation.md#questions-without-a-single-right-answer)).
- **What the system does.** Nothing specific yet. The conflicts are recorded in the evaluation guide, and answers
  that follow one side are read by hand before they are counted as wrong.
- **Evidence.** In v3.4, four answers followed Annexure B's title and failed the checks; a person labelling blind
  judged two of them correct. The core 80 has one question whose answer should point out a conflict, and v3.6 failed
  it with a critical error. This is not solved.

## What is still hard

From the same evidence (core 80 is the development set, so these are optimistic):

| Question kind | v3.6 |
|---|---|
| Several valid readings, where every reading should be given | 2 of 12 |
| A table value combined with a rule from the text | 3 of 11 |
| Traps, such as false premises, unlisted places and values not printed | 15 of 22 |
| A false premise to correct | 2 of 4 (and 9 of 17 in v3.4, new questions) |
| Speed on a T4 | a median of 75 s per question, 145 s for table questions |

One of the two medium-set failures cites a section number that does not exist, although both parts of the answer are
right. The reranker floor of −5 was set for an earlier reranker and has not been recalibrated.

## How the work was done

The numbers above come from a way of working more than from any single component:

- **Trace each failure to where it started.** The v3.4 evaluation placed every one of its 76 failures at the first
  stage that lost what the answer needed: search 26 (all table facts), context 15, gate 1 and the answer 34. That
  pointed v3.5 at the tables.
- **Fix causes, not questions.** Fix 1 is one rule for every marked footnote, and fix 3 one check for every value a
  query uses. Neither lists words, places or questions.
- **Decide by rules fixed before the run.** Where possible, judge on questions the change was not built on. What
  missed was reverted or left unmerged: three reverted pull requests, fix 2 (ages as numbers) and the policy
  calculator (twice) ([experiments.md](experiments.md)).
- **Publish the evidence.** The results folders hold scores, never question or policy text, and the sha256 of their
  private inputs. [`tests/test_published_results.py`](../tests/test_published_results.py) recomputes the headline
  numbers from them.

## The free components, and what each one does here

| Component | The difficulty it handles |
|---|---|
| pdfplumber | the two-column layout, headings, clauses and table positions |
| rank_bm25 | exact terms: section numbers, exclusion codes, plan names |
| Qwen3-Embedding-0.6B | everyday words against the policy's terms |
| bge-reranker-v2-m3 | judging each passage with the question, which picks out the passage that answers it |
| PostgreSQL + pgvector, on Neon's free tier | the vectors, the numeric tables in their printed layout, the links between tables and text, and read-only logins |
| sqlglot | checking every query before it runs |
| rapidfuzz, text2num | checking the model's reading of names, numbers, lakh, crore and months |
| Qwen3-8B, in 4-bit with thinking | conditions and exceptions, the SQL query and its reading, and the answer |
| LangGraph | the pipeline: search, SQL step, rerank, gate, answer |
| HHEM-2.1-Open | groundedness, in the evaluation only |

All of it runs on one free Colab T4 GPU (16 GB); the peak was 9.7 GB per question in v3.6.

## What this page does not claim

**It does not claim performance comparable to proprietary systems.** No proprietary model or commercial RAG product
has answered these questions, so there is nothing to compare. A fair comparison would give a proprietary model the
same questions and the same retrieved passages and rows, and grade its answers with the same checks. That has not
been run. The results above also cover one policy, in English, with questions and answer keys written by the AI
assistant that built the system ([how far to trust the numbers](../README.md#results)).
