# Experiment: conversation memory (three runs)

**Question.** Can follow-up questions ("Does it apply after an accident?") be answered correctly by rewriting them
into complete questions from the conversation, before the usual search and answer?

**Method.** The `condense` step ([`memory.py`](../../src/policy_rag/memory.py)) asks Qwen3-8B, with thinking on, to
rewrite a follow-up from the last 3 turns; safety checks reject bad rewrites. Each run used conversations whose
follow-ups have a test-set question as their complete form, so the existing answer keys score them. Every follow-up
was answered three ways: as typed without memory, rewritten by memory, and as the complete question ("gold"). The
decision rule was fixed before each run: on the test split, the follow-ups that need the conversation must be fully
correct significantly more often with memory than without (McNemar exact test, p < 0.05), and no harm-check turn (a
follow-up that names its subject, or a topic switch) may become wrong. After each failed run the rewriter was changed
and **new** conversations were written before the next run; the third run was declared the last.

| Run | Date | Rewrite prompt | Conversations (version) | Deciding follow-ups | Right without memory | Right with memory | Fixed / broken | McNemar p | Harm-check turns made wrong |
|---|---|---|---|---|---|---|---|---|---|
| [1](run1/summary.md) | 27 Oct 2026 | `condense_v1` | [`practice`](../../testsets/optima_secure_followups_practice.json) (`861c4640a2`) | 16 | 11 | 12 | 2 / 1 | 1.0 | 0 of 6 |
| [2](run2/summary.md) | 27 Oct 2026 | `condense_v2` | [`practice2`](../../testsets/optima_secure_followups_practice2.json) (`fbf48a727e`) | 28 | 16 | 21 | 6 / 1 | 0.125 | 1 of 14 |
| [3](run3/summary.md) | 29 Oct 2026 | `condense_v3` | [`final`](../../testsets/optima_secure_followups.json) (`a9a5aa60b1`) | 32 | 19 | 21 | 5 / 3 | 0.73 | 0 of 12 |

Asked as complete questions, the same follow-ups were fully correct 15/16, 28/28 and 32/32 times. Run 1's set was
renamed after the run (it was then `optima_secure_followups.json`); the version hash identifies it.

**Decision: not adopted; memory is off by default** (`memory.enabled: false`). What each run showed:

1. Run 1: the set was too easy (11 of 16 already right without memory, so at most 5 could be fixed, and 5 fixed with
   none broken gives p = 0.0625), and 4 of 18 rewrites copied figures or sentences from earlier answers.
2. Run 2: copying was gone, but rewrites were often vague ("the policy" instead of the cover's name), and a complete
   question was reworded and lost its key detail (Q28.2).
3. Run 3: complete questions were no longer touched, but 8 of 27 rewrites pointed at the wrong thing or were garbled.

Pooled over the three runs (not a test fixed in advance): 13 fixed, 5 broken, McNemar p = 0.096. Median rewrite time
with thinking on: 47.6 s, 38.1 s and 43.8 s; the longest rewrites took 382 s, 862 s and 330 s.

**Limitations.** One rewrite model (Qwen3-8B, 4-bit). Sets of 16 to 32 deciding follow-ups, written for this
policy by the AI assistant that built the system, not by real users. Each run's conversations were new when its
rewriter was designed (the practice sets are earlier runs' conversations), but the rewriter was redesigned three
times, which raises the chance that one run passes by luck; none passed. The full write-up is below.

**Files per run.** `summary.md` (decision, counts and every turn: the question asked, the question searched, the
three verdicts and the issues found), `turns.csv` (the same per turn), `source.json` (the private `dialogues.json`
it was built from). No answers are included.

## The full write-up

Memory (v3.3) is evaluated on its own conversations, because the 113 questions are all single questions. Turn 1 is a
question; each later turn's complete form is a test-set question, so the existing answer keys score it.
`policy-rag evaluate-dialogues --name memory` answers every later turn three ways:

| Condition | What is asked | Role |
|---|---|---|
| `no_memory` | the follow-up as typed, without the conversation | what the system did before memory |
| `memory` | the system's own rewrite | what memory does |
| `gold` | the complete test-set question | the best a rewrite can achieve (usually cached from a full run) |

Each rewrite is also checked against keywords: the name of what the follow-up refers to (`subject`), and for topic
switches, earlier-topic terms it must not pull in.

### First run: not adopted

Evidence: [`results/memory/run1/`](../memory/run1/summary.md).

Colab T4, 27 October 2026, rewrite prompt `condense_v1`, conversations now in
[`testsets/optima_secure_followups_practice.json`](../../testsets/optima_secure_followups_practice.json) (version
`861c4640a2`; 16 test follow-ups decide). Rule fixed beforehand: follow-ups significantly more often fully correct with
memory (McNemar exact, p < 0.05) and no topic switch made wrong.

| Test split | Without memory | With memory | Complete question |
|---|---|---|---|
| Follow-ups that decide (16) | 11 | 12: 2 fixed (D01.2, D11.2), 1 broken (D23.2), p = 1.0 | 15 |
| Topic switches (6) | 4 | 4, all left unchanged | 4 |

**Decision: do not adopt.** Two reasons, both fixed for the next run:

1. **The conversations were too easy.** 11 of the 16 follow-ups still named their subject ("Does it pay for gloves and
   food charges in a hospitalization claim?") and were answered correctly without memory. Only 5 could be fixed, and
   5 fixed with none broken gives p = 0.0625: the rule could not be passed even by perfect rewrites.
2. **The rewriter copied from earlier answers.** The prompt allowed adding an "amount" from the conversation, and the
   figure guard accepted figures from earlier answers. 4 of 18 rewrites took figures or sentences from an answer, one
   with a wrong figure (D02.2: "up to 60 days after discharge"; post-hospitalization is 180 days), one pasting most of
   the previous answer into the question (D23.2, the turn memory broke: the answer repeated a figure not in its
   context).

Also seen: the remaining misses were not rewrite failures alone. In D09.3 and D10.2 the rewrite was right and the
evidence was retrieved, but the answer said a fact was not shown (the test-set wording was answered correctly); in
D22.2 the rewrite dropped "premium", so the premium tables were not searched. A rewrite took a median of 48 s
(thinking on), one 6.4 minutes; a follow-up takes about twice as long as a single question. Single questions were
unchanged in the same session: all 113 answers came from the published run's cache.

### Changes after the first run

- Rewrite prompt `condense_v2`: replace "it", "that", "the first one" with the name it stands for, keep what is asked
  (premium, waiting period, documents), take figures only from the user's questions and nothing else from answers.
- Guards: a figure must appear in the user's questions (not in answers); a rewrite repeating 6 or more words in a row
  from an earlier answer, which the user never typed, is rejected (`memory.copy_words`). Replayed on the first run's
  rewrites, these reject exactly the four that copied from answers (D02.2, D12.2, D22.2, D23.2) and none of the others.
- Known cost of the stricter figure rule: a follow-up whose missing piece is a figure from an answer ("when he reaches
  that age") is searched as typed.

### Second run: not adopted

Evidence: [`results/memory/run2/`](../memory/run2/summary.md).

Colab T4, 27 October 2026, `condense_v2`, conversations now in
[`testsets/optima_secure_followups_practice2.json`](../../testsets/optima_secure_followups_practice2.json) (version
`fbf48a727e`, written before the run). Single questions were unchanged in the same session (all 113 answers from the
cache, 97/113).

| Test split | Without memory | With memory | Complete question |
|---|---|---|---|
| Follow-ups that need the conversation (28) | 16 | 21: 6 fixed, 1 broken (Q13.2), p = 0.125 | 28 |
| Self-contained follow-ups (8) | 8 | 7: Q28.2 made wrong | 8 |
| Topic switches (6) | 6 | 6 | 6 |

**Decision: do not adopt.** Copying from answers was gone (no rewrite took a figure or sentence from an answer), but:

1. **Vague rewrites.** The model often replaced "it" with a general word instead of the name: "What does it not pay
   for?" became "What does the policy not pay for?" (the organ donor cover was meant), and "how long is it valid?"
   became "how long is the approval valid?" (cashless pre-authorization; the answer was then refused: the broken turn).
   5 of the 7 failures. The v2 prompt listed "the plan, cover, benefit" as kinds of names, and the model used those
   words literally.
2. **Complete questions were reworded.** 7 of the 14 self-contained follow-ups and topic switches were changed; in
   Q28.2 "my 3-year-old" became "the dependent child" and the answer flipped to a wrong "yes".

Also: the copied-words check rejected a long cover name (harmless here), and one rewrite took 14 minutes (thinking
and the answer ran to their limits). Median rewrite time 38 s.

### Changes after the second run

- **Complete questions are not rewritten** (`memory.skip_complete`): a question without a word that points back
  ("it", "that", "they", "the first one", or a start such as "And ..." / "What about ...") goes straight to search,
  with no model call. Tuned on the 113 single questions (none sent to the rewriter) and the two practice sets (46 of
  their 48 follow-ups that need the conversation recognised; none of their 12 topic switches sent). It does not
  recognise follow-ups that point back only through "the" ("the papers") or "the emergency-only one".
- **Rewrite prompt `condense_v3`:** name the exact cover, benefit, condition, plan or person, never "the policy" or
  "the plan"; keep every other word and detail of the question; two invented examples.
- **Checks:** a rewrite must keep the figures the user typed and must add something specific (one that only adds
  "the policy", "the plan", "the cover" is rejected); the copied-words limit is 8 words, so long cover names pass.
- **Rewrite answer capped at 64 tokens** (`memory.max_new_tokens`; the thinking budget and all other generation
  settings unchanged); a rewrite cut off at the cap is not used. Rewrites with the cap have their own cache keys.
- Replayed on the second run's rewrites, the new rules avoid both turns memory made wrong: Q28.2 is not sent to the
  rewriter, Q13.2's vague rewrite is rejected.

### Final run: not adopted

Evidence: [`results/memory/run3/`](../memory/run3/summary.md).

[`testsets/optima_secure_followups.json`](../../testsets/optima_secure_followups.json) (version `a9a5aa60b1`), written
and frozen after the changes above and before any run with them: 44 conversations, 44 later turns, all on the test
split, each the complete form of a test question answered correctly in the published baseline.

| Kind | Turns | Notes |
|---|---|---|
| `follow_up`, `after_refusal` | 32 | written as people ask them; 28 contain a word that points back, 4 refer back only implicitly ("Is there a similar window if I am late renewing?") and are answered as typed |
| `self_contained` | 6 | 2 of them start with "So" or say "they", so they reach the rewriter |
| `topic_switch` | 6 | asked exactly as in the test set |

35 of the 44 complete questions were also used in a practice set, in different conversations and wording; the
practice sets were used to design the changes, never this set.

**Decision rule (the same, fixed before the run):** on the 32 follow-ups that need the conversation, memory must be
fully correct significantly more often than without it (McNemar exact, p < 0.05), and no `self_contained` or
`topic_switch` turn may become wrong; this was the last attempt.

Colab T4, 29 October 2026, `condense_v3`. Single questions were unchanged in the same session (all 113 answers from
the cache, 97/113).

| Test split | Without memory | With memory | Complete question |
|---|---|---|---|
| Follow-ups that need the conversation (32) | 19 | 21: 5 fixed (R08.2, R16.2, R26.2, R28.2, R31.2), 3 broken (R01.2, R17.2, R21.2), p = 0.73 | 32 |
| Self-contained follow-ups (6) | 5 | 5 | 6 |
| Topic switches (6) | 6 | 6, all unchanged | 6 |

**Decision: do not adopt; memory ships switched off** (`memory.enabled: false`). The fixes worked as intended:
complete questions were never reworded (14 turns skipped the rewriter; the one harm-check turn it saw changed only
"they" to "the insurer"), no rewrite copied
figures from an answer, and the 64-token cap held (median rewrite 44 s; the longest, 5.5 minutes, was spent
thinking). But the rewriter often chose the wrong
thing or garbled it: "After how many years can they no longer do that?" (the insurer's action on non-disclosure)
became "... no longer Incorporate an additional Waiting Period?", "Are there covers it doesn't apply to?" became
"Are there Individual Policies or Family Policies the Aggregate Deductible doesn't apply to?", "What is it,
exactly?" (Home Health Care) became "What is cashless approval for Home Health Care, exactly?". 8 of the 27 rewrites
pointed at the wrong thing or were garbled, which broke 3 answers and kept 5 others wrong.

### What the three runs show

| Run | Prompt | Follow-ups that decide | Right without memory | Right with memory | Fixed / broken | p | Harm-check turns made wrong |
|---|---|---|---|---|---|---|---|
| 1 | `condense_v1` | 16 | 11 | 12 | 2 / 1 | 1.0 | 0 of 6 |
| 2 | `condense_v2` | 28 | 16 | 21 | 6 / 1 | 0.125 | 1 of 14 |
| 3 | `condense_v3` | 32 | 19 | 21 | 5 / 3 | 0.73 | 0 of 12 |

- Memory helps some follow-ups, but never significantly: each fix to the rewriter removed one failure and exposed
  another (copying from answers, then vague names, then wrong referents). Pooled over the three runs (not a test
  fixed in advance) it fixed 13 follow-ups and broke 5, p = 0.096.
- Many follow-ups are answered correctly as typed (11 of 16, 16 of 28, 19 of 32): the search still finds the right
  passage from the words that remain, so there is less to gain than expected.
- The limit is the rewriter: Qwen3-8B (4-bit) with thinking resolves "it" and "that" unreliably on this document.
  Untried options: a stronger rewrite model, using the sections retrieved in the previous turn instead of a text
  rewrite, or asking the user which benefit they mean.

The code stays: `policy-rag chat`, `rag.ask(..., conversation=...)` and the dialogue evaluation work, and memory can
be switched on for experiments (`--set memory.enabled=true`, `rag.set_memory(True)`); the evaluation turns it on by
itself. With memory off, a conversation still keeps its document choice, and every question is answered as typed.
