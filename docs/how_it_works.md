# How it works

This guide follows one question through the system, stage by stage. For each stage it says what the code does, where
it is, and why it is built that way. Where a design choice came from a measurement, the measurement is given. It
describes the baseline ([`configs/default.yaml`](../configs/default.yaml)), which needs no database, and says where
later versions differ. The current system, v3.6 ([`v36.yaml`](../configs/experiments/v36.yaml)), changes four things:
the chunk file (sections 0 and 3c), the embedder and the store for its vectors (both in section 1), and the SQL
step (section 3c). The examples assume a built baseline:

```python
from policy_rag import RAGSystem
rag = RAGSystem.from_config("configs/default.yaml")
```

## The idea in one paragraph

A language model answers well from text it can see, and badly from what it half-remembers. Retrieval-augmented
generation (RAG) therefore splits the job in two. First, *retrieval* finds the few passages of the policy that hold
the answer. Then *generation* writes the answer from those passages only. Most of the engineering is in the first
half: if the right passage does not reach the model, no prompt can save the answer. In the evaluation, 8 of the 16
failures happened before the model saw anything ([evaluation.md](evaluation.md)).

## 0. Chunking the policy (offline)

`policy-rag chunk-pdf` ([`ingest/optima_secure_pdf.py`](../src/policy_rag/ingest/optima_secure_pdf.py)) reads the PDF
once and writes the chunk file.

- **Layout.** The prospectus is printed in two columns with running headers and footers. Words are grouped into
  horizontal bands. A band is read column by column only where both columns hold text, so full-width headings and
  tables keep their place in the reading order.
- **Structure.** Bold numbered lines become sections (`4.4 Plus Benefit`). Inside a section, lettered clauses
  (`a.`, `b.`, ...) and the exclusion codes (`Excl01`–`Excl18`) become units. A long section is split at clause
  boundaries, and only where a clause itself is too long, at sentence boundaries (about 320 tokens, at most 450).
- **Tables become sentences.** A plan table is pivoted into one line per plan
  ("Optima Secure: Base Sum Insured: ₹10 lakh; ..."). A premium table becomes one chunk per plan, city tier and
  5 age bands. A table cell on its own means little to a search engine; a self-describing line can be found and
  quoted.

Every chunk carries a `label` (`Section 4.4 - Plus Benefit`), which the model sees above the passage and which is
also searched. The baseline's chunk file has 208 chunks: 132 of policy text and 76 of premium tables. v3.5 and v3.6
use a 187-chunk file from a private ingestion bundle ([data/README.md](../data/README.md)): 109 chunks of text and
78 written from the non-numeric tables; the premium tables are not chunks there, but SQL tables (section 3c).

*Why from the PDF and not a text export:* the earlier text export had no premium tables and lost a list in Annexure B,
so questions about them could not be answered at all.

## 1. Search: two legs, one union

[`retrieval.py`](../src/policy_rag/retrieval.py)

```python
cands, routes = rag.pipeline.retrieve("Is cataract surgery covered in the first year?")
len(cands), routes
```

- **Dense search** embeds the question with [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5)
  (with BGE's query instruction in front) and finds the 32 most similar chunks by cosine similarity. It is exact
  search with FAISS `IndexFlatIP`: a few hundred chunks need no approximate index. Dense search can match wordings that share
  no words, such as an everyday "kidney stones" and the policy's "calculus diseases". Since v3.4 (and in v3.6) the
  embedder is [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) in fp16, and the chunk vectors
  are stored in Postgres with pgvector (`retrieval.dense_backend: pgvector`), still searched exactly.
- **BM25** finds the 32 chunks that share the most informative words with the question. It catches exact terms
  that embeddings blur, such as section numbers, "Excl06" or plan names. Its tokenizer keeps `4.7.1` and `excl06`
  intact.
- **Fusion.** The two lists are merged and ordered by reciprocal rank fusion (`1 / (60 + rank)`), but nothing is cut:
  every candidate goes to the reranker. The first stage is cheap and only has to *include* the evidence; the reranker
  decides what matters. In the baseline, 98% of evidence passages were among the candidates.

**Routed index (premium tables).** Chunks whose `index` field is `premium` are kept out of the two main lists and
searched as their own index, with 12 candidates per leg, but only when the question asks what the policy costs (the
pattern is in `retrieval.routed_indexes` in the config). The 76 premium chunks are near-identical rows of numbers.
In one BM25 index over all 208 chunks, the rows that answer the three premium questions of the test set (PR01, PR02,
N05) rank 36th to 75th, below the cut-off of 32; in their own small index they are found.

## 2. Reranking: read every candidate with the question

[`reranking.py`](../src/policy_rag/reranking.py)

A *bi-encoder* (the dense search) embeds the question and the passage separately. A *cross-encoder* reads them
together and outputs one relevance score, which is slower but much more precise.
[bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3) (568M parameters) scores every candidate,
40 to 73 per question in the baseline (median 49), in fp16, with batches sorted by length so little padding is wasted. It reads
`label: text`, so section and clause names count too. The scores are raw logits: higher means more relevant, and
0 is not a boundary.

## 3. Building the context

[`context.py`](../src/policy_rag/context.py)

```python
st = rag.pipeline.search("What is the Plus Benefit? Explain in detail.")
print(rag.context.format(st["groups"]))
```

The answer model gets at most 1,500 tokens of context, counted with its own tokenizer, labels included. The context
is filled in this order:

1. **Title pinning.** If every content word of a section heading appears in the question ("Plus Benefit",
   "Standard Exclusions"), that section and its sub-sections go first, at most two sections. A user who names a
   section wants that section, even when the reranker prefers a passage that only mentions it.
2. **Seeds.** Then the reranked chunks, best first, but only those scoring at least −5 (`seed_score_floor`). Weak
   chunks are not used as filler.
3. **Neighbours.** Each seed brings the text it depends on: the next chunk of the same section, or a sub-section,
   and once more when a chunk ends with "... as listed below:"; the previous chunk or the parent section; the other
   year of a plan table. A chunk that says "the following conditions are excluded:" is useless without the list
   after it.
4. **Budget.** Groups are added until the budget is used up. Each group reaches the model as one passage under its
   labels, such as `[Section 10 - Exclusions → Section 10.1 - Standard Exclusions]`.

Premium-table chunks are self-contained and get no neighbours. Neighbours never cross from one document into
another.

## 3b. Tables from the database (optional, v3.4)

[`tables.py`](../src/policy_rag/tables.py) · **Off by default** (`tables.enabled`; the experiment config
[`qwen3_text_tables.yaml`](../configs/experiments/qwen3_text_tables.yaml) turns it on). Needs a database at migration
002 with v3.4's data; v3.5 replaces it with the SQL step (3c).

With the text-only chunk file, the printed tables are not embedded: they are stored as typed tables in Postgres
(premium rates, claim-limit illustration, grace periods, check-up limits, deductible discounts, city tiers, the lists
of waiting-period conditions, non-payable items, Major Medical Illnesses, Global Health Cover benefits and
relationships, claim deadlines, grievance contacts, Sum Insured examples). The table route answers questions about
them before reranking:

1. **Route.** Patterns pick the kind of question; the fields (plan, age, Sum Insured, city or tier, year) are read
   from the question and checked against the tables. A plan without a premium table or an age that is not printed is
   explained, never guessed.
2. **Fixed SQL.** Parameterised queries over the active policy version; no SQL is generated. Every value keeps its
   table, row, column, page and printed cell (`trace()` checks they agree).
3. **Lists.** Keyword search on the lists' full-text indexes, with a precision rule: an item counts when all its
   distinctive words are in the question, when two or more are, or when the question's few distinctive words start
   the item's name. Words common to coverage questions ("charges", "covered") and words of a text section's title do
   not count, so "Does the policy pay for an ambulance?" is left to the ambulance cover's own section instead of a
   non-payable list item "Ambulance". "What are the conditions with a 24-month waiting period?" gets the whole list.
4. **Context.** The facts become the first passage, labelled `[Policy tables → Section …]`. The text chunks linked
   to those tables (the clause that introduces them, or one that refers to them, such as the cover that pays a
   list's items) join the search candidates and are placed in the context after the title-matched sections, whatever
   their score (up to `tables.max_linked_tokens`, 600 tokens; `tables.pin_linked_chunks`). When the route
   answered, the gate lets the question through even if no text passage scores high (not for single list items:
   they only add to the text, which must be relevant on its own).
5. **Check.** After generation, figures in the answer that are in neither the context nor the question are listed.
   When the tables gave the whole answer (a premium, a limit, a grace period), an answer with such a figure, or a
   refusal, is replaced by the answer written from the tables (`tables.on_unsupported_figures`).

A failure of the route (the database unreachable) is logged and the question is answered from the text alone.

## 3c. The SQL step (v3.5 onwards; part of the current system, v3.6)

[`sql_step.py`](../src/policy_rag/sql_step.py) · **Off by default** (`sql.enabled`). The configs
[`v35.yaml`](../configs/experiments/v35.yaml) and [`v36.yaml`](../configs/experiments/v36.yaml), the current
system, turn it on. Needs a database at migration 003 ([`db/README.md`](../db/README.md)).

In v3.5 only the three numeric tables stay tables: premiums, preventive health check-up limits and aggregate
deductible discounts, stored in their printed layout (one SQL row per printed row, one column per printed column,
the printed heading in each column's comment). Every other printed table becomes text chunks with vectors and is
searched like the rest of the policy. Instead of fixed queries, the answer model writes the SQL:

1. **Gate.** Words spot questions about a premium or cost, a check-up or a deductible; other wordings pass when the
   question's embedding is close enough to the tables' reference text (titles, headings, introducing sentences;
   threshold `sql.gate_similarity`, set by a fixed rule on dev questions). Only those get the SQL step (one more
   call of the answer model, with its configured settings, thinking included).
2. **Schema card.** Read from the database at start-up (schema `policy_sql`): each table's description, printed
   titles, pages, introducing sentence and footnotes; each column's type and printed heading; the values its text
   columns hold (ages as `'0' to '65', '66*' to '89*', '>=90*'`); two example rows. Nothing is written by hand.
3. **One JSON reply.** `query` (one SELECT), `ask` (a detail needed to choose the rows is missing and the rows for
   every choice would not fit in 8 rows: one question for the user), `not_in_tables` (the tables do not hold the
   value: an age, a Sum Insured or a plan that is not printed) or `text_only` (the question is about the wording).
4. **Checks before running** (sqlglot): one SELECT or WITH … SELECT; only the policy tables (unqualified names are
   qualified with `policy_sql`); only listed functions (no `pg_sleep`, no settings, no table functions); every
   selected value comes from a column (no constants); no locks, `INTO` or parameters; at most 50 rows.
5. **Running.** EXPLAIN, then the query, in a read-only session with a 5-second statement timeout, as a login that
   is only a member of `rag_sql`: it can read `policy_sql` and nothing else.
6. **Retries.** A reply that cannot be used (not JSON, refused SQL, a database error, a timeout, no rows, too many
   rows) is shown to the model with the reason, and a corrected reply asked for, up to two times.
6b. **The question check (v3.5)** ([`sql_checks.py`](../src/policy_rag/sql_checks.py), `sql.check_question`). v3.6
   replaces it with the reading check (6c). After the
   query runs, code compares its choices with the question, using only the schema card (printed headings, listed
   values, printed ages, the places of each tier). No word lists.
   - Each value column must be picked by an amount the question writes: the heading names it (`10 lakh`) or its
     printed condition (`<= 20 lakh`) covers it. An amount that picks a row (a deductible) must be written in the
     question and is not used again for a column.
   - A plan must be the one the question names; the longest name the card knows wins.
   - An age row must be the printed row of a number the question writes (months count as years).
   - A place the policy lists, or a tier the question states, must get its tier.
   - With no amount, plan or age in the question, the query must not choose one.

   A disagreement goes back to the model with the reason, through the retries above. A value the tables do not print
   (an amount no column prints, a plan the table does not list) is "not in the tables", decided by code. A place the
   policy does not list by name is the model's judgement: the rows are kept, and a note written by code says which
   tier was used and why. The note is in the rows' passage and is added to the end of the answer.
6c. **The reading check (v3.6)** ([`sql_reading.py`](../src/policy_rag/sql_reading.py), prompt `sql_v3`,
   `sql.reading_check`). The v3.5 question check re-read the question with patterns. On the core 80 it refused 5
   correct queries, and it also caught 6 real mistakes. In v3.6 the model's query reply also carries a `reading`:
   for every value the query uses to choose rows or columns, the column, the value and the question's own words for
   it. Code checks four things:
   - the words are in the question;
   - they mean the value: names are matched with rapidfuzz against the names the tables list, and numbers are read
     from digits or number words with text2num, with lakh and crore as units and months as years;
   - the query uses exactly the values read, and reads nothing the question does not state;
   - the tables print the value.

   It blocks only on evidence of a disagreement. A disagreement goes back to the model with the reason, through the
   retries above.
   - *Places and tiers:* a place the policy lists decides its tier, even when the question states another tier. A
     place the policy does not list, read into the tier that lists its places by name, is sent back once with the
     policy's rule.
   - *Words it cannot read* (a number in another language) become a note that the answer shows.
7. **Arithmetic in code.** The model only fetches numbers. Differences (two rows, or two amounts of one row),
   totals and amounts after a discount (an amount and a percentage from another table) are computed by code in
   Decimal from the returned rows, never by the model. A difference is always the higher amount minus the lower,
   naming both. When the query subtracts by itself (`a - b AS difference`), its sign depends only on the order the
   model wrote (-1,300 can mean "1,300 cheaper"), so code adds its size and which side is larger, each side described
   by its printed heading and the condition that picks its row.
8. **Result block.** The rows for the answer model's context, each value under its printed heading (amounts with
   Indian digit grouping, discounts with `%`), with the query, the printed titles, pages, introducing sentences and
   footnotes, and the calculations. Since v3.6, a footnote that starts with a mark (such as `*`) is kept only when a
   row read carries the mark: before, a premium for age 35 came with the footnote printed for the ages marked `*`. The text chunks linked to the tables (`read_with`, `introduced_by`, …) come with it, and
   `verify(answer)` lists figures in an answer that are in neither the rows, the passages nor the question.

Measured on its own question set with `policy-rag evaluate-sql` ([`sql_eval.py`](../src/policy_rag/evaluation/sql_eval.py)):
a dev half shapes the prompt and the gate, and a held-out half is run once against targets fixed before it. A
difference counts by its size, whichever way round it was subtracted.

The model never states a value the database did not return: a missing detail is asked for, a value the tables do not
hold is reported as such, and the figure check catches anything else.

**In the pipeline** (a graph node after the search, before reranking):

- **Rows returned:** the result block is the first context passage, labelled with where the rows are printed
  (`[Policy tables → Annexure C, pages 19-20]`), cut to `sql.max_tokens`. The text linked to the tables read
  becomes a search candidate and is placed in the context whatever its score (up to `sql.max_linked_tokens`), and
  the rows open the gate.
- **A detail is missing:** the step's question is the reply (route `ask`). In a conversation the user's next message
  completes the question, which is run again. In an evaluation run it counts as not answered (or as declined, for a
  question the policy does not answer).
- **No value in the tables** (`not_in_tables`, or no rows): a one-line note says so, and the text passages answer as
  usual. A question about how a rule works can be mistaken for one about a value, so the answer is never forced to
  decline.
- **Anything else** (skipped by the gate, text only, failed, database down): the text passages alone.
- **Figure check:** after the answer, figures that are in neither the context (rows, calculations, passages) nor the
  question are listed. With `sql.on_unsupported_figures: rows` such an answer is replaced by the rows written out
  plainly. A refusal is kept.

## 4. The gate: refuse without guessing

If the best reranker score is below −5 (`gate.min_score`), the pipeline answers *"Not specified in the provided policy
text."* without calling the model. On the held-out questions this score separates answerable from not-answerable
questions well (AUROC 0.95). Of the 19 not-answerable questions, the gate refused 5; the model declined 13 more by following the
prompt's instruction, and answered 1 that it should have declined.

## 5. The prompt

[`prompts.py`](../src/policy_rag/prompts.py) holds the template (`policy_analyst_v2_3`). Besides "use only the
context", it has scope rules that came from mistakes in earlier recorded answers:

- a condition, limit or exclusion applies only to the cover named in its own section;
- a list from another section must not be presented as part of the cover asked about;
- when a passage says a list is provided below, include the list;
- compare plans from the same year's table and name the year;
- if the context covers part of the question, answer that part and say what is not shown.

## 6. Generation: think, then answer

[`generation.py`](../src/policy_rag/generation.py)

[Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B) runs in 4-bit NF4 with fp16 compute (a T4 has no bfloat16). The
published run used 7.9 GB of GPU memory after loading its models and peaked at 10.3 GB. With *thinking* on, it first reasons in a hidden `<think>` block, which helps with conditions,
calculations and "is X covered if Y" questions.

- **Thinking budget.** At first a single 1,000-token limit covered thinking and answer together. In an early
  development run on the 15 hard questions, 6 ran out of tokens while still thinking and produced no answer at all
  (that run's outputs were not kept, so this is a development note, not a published result). Now generation runs in
  two phases. Phase 1 thinks until `</think>`, or for at most 1,024 tokens. At the limit, Qwen3's own budget sentence is
  appended ("Considering the limited time by the user, I have to give the solution based on the thinking directly
  now.") and the thinking block is closed. Phase 2 writes the answer with its own 1,000 tokens. In the baseline the
  median was 339 thinking tokens, the budget was reached 8 times, and no answer was cut off. The thinking is saved
  separately (`results.csv`) and never mixed into the answer.
- **Sampling, seeded.** Qwen advises against greedy decoding in thinking mode, because it loops. The recommended
  settings are temperature 0.6, top-p 0.95 and top-k 20. The random seed comes from a hash of the prompt and the
  settings, so the same question with the same context gives the same answer again.
- **Cache.** Every answer is stored in `runs/answer_cache.jsonl` under a key made of the prompt and all generation
  settings. Changing the model, the precision, the budgets or the decoding changes the key, so an old answer is never
  reused by mistake. Repeating a run costs nothing.

## 7. The pipeline graph

[`pipeline.py`](../src/policy_rag/pipeline.py) wires the steps as a [LangGraph](https://github.com/langchain-ai/langgraph)
state graph: `condense → retrieve → tables → sql → ask | rerank → gate → answer | no_answer`. `tables` does
nothing unless the table route is on (section 3b, v3.4), and `sql` nothing unless the SQL step is on (section 3c);
when the SQL step asks for a missing detail, its question is the reply (`ask`). Each node reads and writes one shared state
(question, candidates, scores, context groups, answer, generation record, errors). `condense` does nothing unless
earlier turns of a conversation are passed (next section). On CUDA out-of-memory, the answer node retries once with a
1,000-token context. Errors are recorded in the state instead of stopping a long evaluation run.

The graph is deliberately linear. Further steps are new nodes and edges in the same graph. The v3.7 policy
calculator (pull request #26) is built this way: a node in the SQL step's place. It is not merged, because on the
core 80 it was not better than v3.6 ([experiments.md](experiments.md#13-sql-tables-the-v36-fixes-and-the-calculator-on-the-core-80)).

## 7b. Follow-up questions (conversation memory)

[`memory.py`](../src/policy_rag/memory.py) · **Off by default.** Three evaluations did not show a significant gain
([results/memory/](../results/memory/)); switch it on for experiments with
`--set memory.enabled=true` or `rag.set_memory(True)`. With memory off, the `condense` node passes every question
through unchanged.

```python
rag.set_memory(True)
chat = rag.new_conversation()
rag.ask("What is the waiting period for kidney stones?", conversation=chat)
r = rag.ask("Does it apply if the problem is caused by an accident?", conversation=chat)
r.standalone   # e.g. "Does the waiting period for kidney stones apply if the problem is caused by an accident?"
```

A follow-up such as *"does it apply after an accident?"* means nothing to a search engine: it has no topic. The
`condense` node therefore rewrites it into a complete question before anything else happens:

1. A `Conversation` (owned by the caller: `rag.ask(..., conversation=...)`, `rag.chat()`, `policy-rag chat`) keeps
   the turns. For each new question it hands the pipeline the last 3 turns: each turn's complete question and the
   first 400 characters of its answer (`memory` in the config).
2. A question that does not point back to the conversation (no "it", "that", "they", "the first one", and no start
   such as "And ..." or "What about ...") is complete: it skips the rewrite and goes straight to search, with no
   model call (`memory.skip_complete`, `needs_rewrite` in [`memory.py`](../src/policy_rag/memory.py)).
3. Otherwise the answer model gets a short rewrite prompt (`condense_v3` in
   [`prompts.py`](../src/policy_rag/prompts.py)): replace each word that points back with the exact name of what it
   points to (never "the policy" or "the plan"), take what is asked from the user's earlier question when it is left
   out ("And for X?"), keep every other word and detail, take figures only from the user's questions, and don't
   answer. Two invented examples show the form. It runs with the generator's configured settings, thinking
   included, except that the answer of a rewrite is capped at 64 tokens (`memory.max_new_tokens`): a rewrite is one
   line. It goes through the answer cache, so a repeated rewrite costs nothing.
   Guards reject a rewrite that is empty, longer than 400 characters, cut off at the cap, looks like an answer
   ("Yes, ..."), contains a figure the user did not type or drops one the user typed, adds nothing specific (only
   "the policy", "the plan", ...), or repeats 8 or more words in a row from an earlier answer that the user never
   typed (`memory.copy_words`). The question is then searched as typed. Answers may supply only a name ("it" -> "the
   Plus Benefit"). These rules come from the two evaluations so far
   ([results/memory/](../results/memory/)).
4. Only the complete question is searched, reranked and answered. The answer prompt has exactly the same form as for
   a single question and never contains the conversation, so answers still come from the policy text alone. The
   rewritten question is shown (`searched as:`) so a wrong rewrite is visible.

The first question of a conversation, and every question asked without one, skips the rewrite completely, so the
test-set evaluation and its cache keys are unchanged. The conversation keeps its document filter across turns.

*Why this design:* putting the whole conversation into the answer prompt would make every prompt longer on a T4 and
let the model answer from its own earlier answers instead of the policy. A running summary needs a model call every
turn and drops details such as the plan or the year. Rewriting only the question keeps the grounded pipeline as it is
and costs one extra model call per follow-up that points back.

## 8. Several documents

[`corpus.py`](../src/policy_rag/corpus.py) gives every chunk the id of its document. Sections are keyed by
`(document, section id)`, so two policies can both have a "Section 3.1". A question can be limited to some
documents. With more than one document loaded, labels start with the policy name and the prompt gets one extra rule.
See [adding_a_policy.md](adding_a_policy.md).

## What is set by hand

Nothing returns a stored answer: every answer is generated from retrieved text or rows read from the database. The
only fixed outputs are the refusal sentence and the notes written by code. Several rules were written by hand for
this document and are applied without being learned:

| Where | What |
|---|---|
| Runtime | The SQL step's gate words for the three numeric tables and its closeness threshold (0.678, set by a fixed rule on dev questions), the SQL checks' allowed functions and row limit, the reading check's number units (lakh, crore, months as years), title-pinning stopwords, the "provided below" pointer rule, thresholds and budgets, and the prompts' scope rules. v3.4 only: the table route's question patterns. The baseline only: the premium-routing patterns |
| Chunker (offline) | Page-layout constants (header/footer bands, column gutter), heading, clause and exclusion patterns, table detection by plan names, MAX/HARD token sizes |
| Evaluation | The test sets, the plan-table checker (plan names, Section 2.1 values) and the evidence-removed question list |

## Where to go next

- [complex_documents.md](complex_documents.md): each difficulty of the policy, what handles it, and the evidence.
- [lessons_learned.md](lessons_learned.md): what building the system taught us, in plain language.
- [evaluation.md](evaluation.md): how the system is measured, and every failure of the baseline.
- [extending.md](extending.md): swap a model or a component, add a check, run an experiment.
- [adding_a_policy.md](adding_a_policy.md): the chunk-file format, and what another policy needs.
