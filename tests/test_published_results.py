"""The headline numbers in README.md and docs/ recomputed from the published evidence in results/.

These files hold scores only (no policy text), so the numbers can be checked without the policy, the models or a GPU.
If a result file is rebuilt (scripts/export_results.py) and a number changes, this test fails until the documents
are updated too.
"""
import json
import statistics
from collections import Counter

import pandas as pd
import pytest

from policy_rag.evaluation.stats import mcnemar_exact, wilson

from conftest import ROOT

R = ROOT / "results"


def flag(s):
    return s.astype(str).str.lower() == "true"


def counts(df, split=None):
    d = df if split is None else df[df.split == split]
    return int(flag(d.fully_correct).sum()), len(d)


def test_baseline_headline():
    pq = pd.read_csv(R / "baseline" / "per_question.csv")
    assert counts(pq) == (97, 113) and counts(pq, "test") == (79, 88) and counts(pq, "dev") == (18, 25)
    lo, hi = wilson(79, 88)
    assert (round(100 * lo), round(100 * hi)) == (82, 95)
    lo, hi = wilson(97, 113)
    assert (round(100 * lo), round(100 * hi)) == (78, 91)
    answerable = pq[flag(pq.answerable)]
    refused = answerable[answerable.gate.eq("no_answer") | answerable.issues.fillna("").str.contains("model refused")]
    assert len(answerable) == 94 and len(refused) == 4
    not_answerable = pq[~flag(pq.answerable)]
    assert (int(flag(not_answerable.fully_correct).sum()), len(not_answerable)) == (18, 19)
    assert int((pq.critical.fillna("") != "").sum()) == 2
    fails = pq[~flag(pq.fully_correct)]
    assert fails.first_failing_stage.value_counts().to_dict() == {"generation": 8, "context": 7, "retrieval": 1}
    ans = pq[flag(pq.answerable)]
    every, policy = ans[flag(ans.everyday_wording)], ans[~flag(ans.everyday_wording)]
    assert counts(every) == (20, 28) and counts(policy) == (59, 66)
    sc = pd.read_csv(R / "baseline" / "scorecard.csv").set_index("measure")
    assert sc.loc["groundedness (supported sentences, HHEM)", "all"] == "0.886"
    assert sc.loc["hallucination rate (answers with an unsupported sentence)", "all"] == "28.3%"
    assert sc.loc["seconds per answer, median", "test"] == "46.2"
    assert sc.loc["tokens per second / peak GPU memory (GB)", "all"] == "6.09 / 10.26"


def test_thinking_off():
    p = pd.read_csv(R / "thinking_off" / "paired.csv")
    t = p[p.split == "test"]
    lost = t[flag(t.fully_correct_baseline) & ~flag(t.fully_correct_candidate)].id.tolist()
    gained = t[~flag(t.fully_correct_baseline) & flag(t.fully_correct_candidate)].id.tolist()
    assert sorted(lost) == sorted(["P02", "C02", "K01", "K08", "D06", "D07", "PR03"]) and gained == []
    assert round(mcnemar_exact(len(lost), len(gained)), 4) == 0.0156
    assert counts(pd.read_csv(R / "thinking_off" / "per_question.csv"), "test") == (72, 88)


def test_v2_6_against_v3_1():
    p = pd.read_csv(R / "v2_6_vs_v3_1" / "paired.csv")
    assert len(p) == 24 and set(p.split) == {"dev"}
    assert int(flag(p.fully_correct_baseline).sum()) == 11 and int(flag(p.fully_correct_candidate).sum()) == 17
    fixed = int((~flag(p.fully_correct_baseline) & flag(p.fully_correct_candidate)).sum())
    broken = int((flag(p.fully_correct_baseline) & ~flag(p.fully_correct_candidate)).sum())
    assert (fixed, broken) == (6, 0) and round(mcnemar_exact(broken, fixed), 4) == 0.0312


@pytest.mark.parametrize("run, n, without, with_, gold, fixed, broken, p, harm, harm_broken", [
    ("run1", 16, 11, 12, 15, 2, 1, 1.0, 6, 0),
    ("run2", 28, 16, 21, 28, 6, 1, 0.125, 14, 1),
    ("run3", 32, 19, 21, 32, 5, 3, 0.7266, 12, 0),
])
def test_memory_runs(run, n, without, with_, gold, fixed, broken, p, harm, harm_broken):
    t = pd.read_csv(R / "memory" / run / "turns.csv")
    t = t[t.split == "test"]
    need, hc = t[t.kind.isin(["follow_up", "after_refusal"])], t[t.kind.isin(["self_contained", "topic_switch"])]
    nm, m, g = flag(need.correct_no_memory), flag(need.correct_memory), flag(need.correct_gold)
    assert (len(need), int(nm.sum()), int(m.sum()), int(g.sum())) == (n, without, with_, gold)
    assert (int((m & ~nm).sum()), int((~m & nm).sum())) == (fixed, broken)
    assert round(mcnemar_exact(broken, fixed), 4) == p
    assert (len(hc), int((flag(hc.correct_no_memory) & ~flag(hc.correct_memory)).sum())) == (harm, harm_broken)


def test_t4_sessions_reproduce_the_published_answers():
    s = pd.read_csv(R / "reproduction" / "t4_sessions.csv")
    checks = s[s.run != "no_thinking"]
    assert len(checks) == 3 and (checks.answers_generated == 0).all() and (checks.answers_identical == 113).all()
    assert (checks.contexts_identical == 113).all() and (checks.fully_correct == 97).all()
    for col in ("candidates_identical", "rerank_scores_identical", "contexts_identical", "gate_identical"):
        assert (s[col] == 113).all(), col                                      # all four T4 runs, thinking off too
    assert (checks.groundedness_mean == 0.886).all()
    assert int(s[s.run == "no_thinking"].contexts_identical.iloc[0]) == 113          # retrieval reproduced


def test_every_result_folder_names_its_sources():
    for f in R.rglob("*source.json"):
        info = json.loads(f.read_text())
        assert info["inputs"] and all(len(i["sha256"]) == 64 for i in info["inputs"]), f


TABLE_ONLY = ["G05", "G07", "G09", "L07", "C01", "C04", "X15", "N05", "T01", "PR01", "PR02", "AB02"]


def test_neon_tables_against_the_baseline():
    new = pd.read_csv(R / "neon_tables" / "per_question.csv").set_index("id")
    assert counts(new.reset_index()) == (100, 113) and counts(new.reset_index(), "test") == (78, 88)
    assert counts(new.reset_index(), "dev") == (22, 25)
    p = pd.read_csv(R / "neon_tables" / "paired.csv")
    t = p[p.split == "test"]
    fixed = sorted(t[~flag(t.fully_correct_baseline) & flag(t.fully_correct_candidate)].id)
    broken = sorted(t[flag(t.fully_correct_baseline) & ~flag(t.fully_correct_candidate)].id)
    assert fixed == ["AB01", "PR02", "X01", "X02", "X12"] and broken == ["C02", "D06", "F01", "L04", "L07", "M04"]
    assert mcnemar_exact(len(broken), len(fixed)) == 1.0
    tab = p[flag(p.table_only)]
    assert sorted(tab.id) == sorted(TABLE_ONLY)
    assert (int(flag(tab.fully_correct_baseline).sum()), int(flag(tab.fully_correct_candidate).sum())) == (8, 9)
    base = pd.read_csv(R / "baseline" / "per_question.csv").set_index("id")
    ids = base.index[base.split == "test"]
    g = pd.DataFrame({"a": base.loc[ids, "groundedness_hhem"], "b": new.loc[ids, "groundedness_hhem"]}).dropna()
    assert (len(g), round(g.a.mean(), 3), round(g.b.mean(), 3)) == (75, 0.895, 0.9)
    assert (round(100 * (g.a < 1).mean(), 1), round(100 * (g.b < 1).mean(), 1)) == (25.3, 24.0)
    six = pd.read_csv(R / "embedder_qwen3" / "per_question.csv").set_index("id")
    pop = six.index[(six.split == "test") & flag(six.answerable) & (six.evidence_in_text_file == 1)]
    assert len(pop) == 67 and int((base.loc[pop, "context_recall"] == 1).sum()) == 63
    assert int((new.loc[pop, "context_recall"] == 1).sum()) == 66
    ans = new[flag(new.answerable)]
    assert counts(ans[flag(ans.everyday_wording)].reset_index()) == (25, 28)
    assert counts(ans[~flag(ans.everyday_wording)].reset_index()) == (56, 66)
    sc = pd.read_csv(R / "neon_tables" / "scorecard.csv").set_index("measure")
    assert sc.loc["seconds per answer, median", "all"] == "49.2"
    assert sc.loc["tokens per second / peak GPU memory (GB)", "all"] == "6.39 / 12.53"
    assert sc.loc["groundedness (supported sentences, HHEM)", "all"] == "0.873"
    info = json.loads((R / "neon_tables" / "comparison_source.json").read_text())
    assert info["decision"] == "MERGE IN STEP 9: not worse than the baseline"
    assert info["decision_rule_fixed_before_the_run"] is True


def test_embedder_and_table_route_retrieval():
    six = pd.read_csv(R / "embedder_qwen3" / "per_question.csv")
    pop = six[(six.split == "test") & flag(six.answerable) & (six.evidence_in_text_file == 1)]
    assert (len(pop), int((pop.bge_context_recall == 1).sum()), int((pop.qwen3_context_recall == 1).sum())) == (67, 64, 64)
    assert (round(pop["bge_dense_recall@10"].mean(), 3), round(pop["qwen3_dense_recall@10"].mean(), 3)) == (0.955, 0.993)
    eight = pd.read_csv(R / "table_route_retrieval" / "per_question.csv").set_index("id")
    t = eight.loc[TABLE_ONLY]
    assert flag(t.table_in_context_on).all()
    assert (int((t.facts_in_context_off == 1).sum()), int((t.facts_in_context_on == 1).sum())) == (0, 11)
    p67 = eight.loc[pop.id]
    assert (int((p67.context_recall_off == 1).sum()), int((p67.context_recall_on == 1).sum())) == (64, 65)
    others = eight[flag(eight.answerable) & ~eight.index.isin(TABLE_ONLY)]
    assert not (others.context_recall_on < others.context_recall_off).any()
    assert not (others.facts_in_context_on < others.facts_in_context_off).any()
    assert not flag(eight[~flag(eight.answerable)].table_in_context_on).any()


FRESH = ["fresh_v1", "fresh_v2", "fresh_v3", "fresh_v4"]


def test_final_evaluation_accuracy():
    pq = pd.read_csv(R / "final_evaluation" / "per_question.csv")
    by_set = {s: (int(flag(d.fully_correct).sum()), len(d)) for s, d in pq.groupby("set")}
    assert by_set == {"dev_v3": (101, 113), "fresh_v1": (55, 72), "fresh_v2": (44, 62), "fresh_v3": (88, 107),
                      "fresh_v4": (68, 88)}
    f = pq[pq.set.isin(FRESH)]
    assert (int(flag(f.fully_correct).sum()), len(f)) == (255, 329)
    assert int(flag(f.fully_correct_checks).sum()) == 253
    lo, hi = wilson(255, 329)
    assert (round(100 * lo), round(100 * hi)) == (73, 82)
    labelled = f[f.person_label.fillna("") != ""]
    assert len(labelled) == 33 and set(labelled.set) == {"fresh_v4"}
    assert int((labelled.person_label == "correct").sum()) == 21
    strata = {s: (int(flag(d.fully_correct).sum()), len(d)) for s, d in f.groupby("stratum")}
    assert strata == {"table": (49, 84), "text": (177, 216), "not_answerable": (29, 29)}
    ans = f[flag(f.answerable)]
    every, policy = ans[flag(ans.everyday_wording)], ans[~flag(ans.everyday_wording)]
    assert (int(flag(every.fully_correct).sum()), len(every)) == (117, 157)
    assert (int(flag(policy.fully_correct).sum()), len(policy)) == (109, 143)
    assert (int(flag(ans.declined).sum()), len(ans)) == (50, 300)
    assert not flag(ans[flag(ans.declined)].fully_correct).any()
    fails = f[~flag(f.fully_correct_checks)]
    assert fails.first_failing_stage.value_counts().to_dict() == {"generation": 34, "retrieval": 26, "context": 15,
                                                                  "gate": 1}


def test_final_evaluation_retrieval_attribution_and_cost():
    pq = pd.read_csv(R / "final_evaluation" / "per_question.csv")
    f = pq[pq.set.isin(FRESH)]
    ans = f[flag(f.answerable) & f.search_recall.notna()]
    assert len(ans) == 300 and int((ans.search_recall == 1).sum()) == 248 and int((ans.context_recall == 1).sum()) == 237
    assert int(flag(ans.all_key_facts_in_context).sum()) == 256
    text = ans[ans["rerank_recall@1"].notna()]
    assert len(text) == 211
    assert [round(text[f"first_stage_recall@{k}"].mean(), 2) for k in (5, 10, 20, 64)] == [0.89, 0.94, 0.97, 0.99]
    assert [round(text[f"rerank_recall@{k}"].mean(), 2) for k in (1, 3, 5, 10)] == [0.84, 0.92, 0.94, 0.96]
    assert round(text.mrr10.mean(), 2) == 0.89 and round(ans.context_precision.mean(), 2) == 0.21
    assert int((f.context_tokens > 1500).sum()) == 67
    tab = f[f.stratum == "table"]
    assert int(flag(tab.table_route_complete).sum()) == 30
    cited = ans[~flag(ans.refused)]
    assert (int(flag(cited.cites_a_section).sum()), len(cited)) == (277, 297)
    c = cited[flag(cited.cites_a_section)]
    assert int((c.citations_not_in_context > 0).sum()) == 0
    assert int(flag(c.cites_a_section_holding_the_answer).sum()) == 254
    answered = f[~flag(f.refused)]
    assert len(answered) == 311 and int(answered.issue_kinds.fillna("").str.contains("unsupported_figures").sum()) == 1
    g = answered[answered.groundedness_hhem.notna()]
    assert (len(g), round(g.groundedness_hhem.mean(), 3), int(flag(g.hhem_flagged).sum())) == (305, 0.758, 152)
    s = sorted(f.seconds.dropna())
    assert (len(s), round(statistics.median(s), 1), round(s[int(0.95 * (len(s) - 1))], 1)) == (317, 43.3, 92.6)
    assert int(flag(f.thinking_forced).sum()) == 11 and not flag(f.hit_length_limit).any()
    assert not flag(pq.error).any() and not flag(pq.table_error).any()


def test_final_evaluation_review_covers_every_answer_stage_failure():
    pq = pd.read_csv(R / "final_evaluation" / "per_question.csv")
    f = pq[pq.set.isin(FRESH)]
    gen = {(r.set, r.id) for r in f[~flag(f.fully_correct_checks) & (f.first_failing_stage == "generation")].itertuples()}
    review = pd.read_csv(R / "final_evaluation" / "generation_failure_review.csv")
    reviewed = {(r.set, r.id) for r in review.itertuples()}
    assert gen <= reviewed and reviewed - gen == {("fresh_v4", "Y077")}
    assert review.category.value_counts().to_dict() == {"context_lacked_the_answer": 9, "answer_acceptable": 9,
                                                       "disowned_a_correct_answer": 9,
                                                       "misread_a_fact_in_the_context": 8}
    person = review[review.reviewer.str.startswith("person")].set_index("id").reviewer
    labels = f[f.person_label.fillna("") != ""].set_index("id").person_label
    for i, who in person.items():
        assert who == f"person (blind label: {labels[i]})", i


def test_live_test_medium50():
    pq = pd.read_csv(R / "live_test_medium50" / "per_question.csv")
    assert len(pq) == 50 and pq.id.is_unique
    assert counts(pq) == (48, 50)
    lo, hi = wilson(48, 50)
    assert (round(100 * lo), round(100 * hi)) == (87, 99)
    groups = {g: counts(d) for g, d in pq.groupby("group")}
    assert groups == {"text": (28, 30), "table": (20, 20)}
    assert [round(100 * x) for x in wilson(28, 30)] == [79, 98] and [round(100 * x) for x in wilson(20, 20)] == [84, 100]
    assert {w: counts(d) for w, d in pq.groupby("everyday_wording")} == {False: (27, 29), True: (21, 21)}
    assert sorted(pq[~flag(pq.fully_correct)].id) == ["M26", "M27"]
    assert (pq.critical.fillna("") == "").all() and not flag(pq.refused).any() and (pq.gate == "answer").all()
    assert not flag(pq.error).any() and flag(pq.timed_fresh).all() and flag(pq.graded_answer_identical_to_live).all()
    assert round(pq.key_fact_recall.mean(), 2) == 0.98

    text, table = pq[pq.group == "text"], pq[pq.group == "table"]
    assert (text.search_recall.mean(), text.context_recall.mean(), text.mrr10.mean()) == (1.0, 1.0, 1.0)
    assert round(text.context_precision.mean(), 2) == 0.25 and round(text.key_facts_in_context.mean(), 3) == 0.989
    assert (table.sql_status == "answered").all() and table.sql_replies.value_counts().to_dict() == {1: 14, 2: 5, 3: 1}
    assert flag(table.expected_values_read).all() and (table.key_facts_in_context == 1).all()
    fired = text[text.sql_replies > 0]
    assert len(fired) == 3 and round(fired.sql_model_s.sum()) == 102

    def p(x, q):
        return round(float(x.quantile(q / 100, interpolation="linear")), 1)

    for d, median, mean, p90, p95 in ((pq, 74.6, 96.3, 199.8, 214.8), (text, 48.0, 53.4, 78.2, 96.3),
                                      (table, 144.8, 160.6, 218.1, 231.3)):
        assert (round(d.seconds.median(), 1), round(d.seconds.mean(), 1), p(d.seconds, 90), p(d.seconds, 95)) == \
            (median, mean, p90, p95)
    total = pq.seconds.sum()
    assert {c: round(100 * pq[c].fillna(0).sum() / total, 1) for c in ("answer_s", "sql_step_s", "search_s", "rerank_s")} \
        == {"answer_s": 58.7, "sql_step_s": 40.2, "search_s": 0.5, "rerank_s": 0.6}
    assert round(text.answer_s.median(), 1) == 44.2 and round(table.answer_s.median(), 1) == 60.7
    assert round(table.sql_step_s.median(), 1) == 66.3
    assert (round(table.sql_model_s.median(), 1), round(table.sql_model_s.mean(), 1)) == (65.9, 91.1)
    assert round((pq.new_tokens / pq.answer_model_s).mean(), 1) == 11.7 and pq.think_tokens.median() == 418.5
    assert int(flag(pq.thinking_forced).sum()) == 5 and flag(pq[flag(pq.thinking_forced)].fully_correct).all()
    assert not flag(pq.hit_length_limit).any()
    assert round(pq.peak_gpu_gb.max(), 1) == 9.7 and round(total / 3600, 2) == 1.34
    assert round(3600 / pq.seconds.mean()) == 37
    assert round(pq.groundedness_hhem.mean(), 2) == 0.76
    flagged = pq[flag(pq.hhem_flagged)]
    assert len(flagged) == 30 and int(flag(flagged.fully_correct).sum()) == 29


CORE80_STAGES = {"v3.5": (39, 18), "v3.6_fix1": (42, 12), "fix2_not_adopted": (46, 11), "v3.6_fix3_first": (46, 9),
                 "v3.6": (51, 6), "v3.7_calc1": (49, 2), "v3.7_calc2": (50, 4)}


def test_core80_stages():
    pq = pd.read_csv(R / "core80_stages" / "per_question.csv")
    assert len(pq) == 80 and pq.id.is_unique
    for stage, (correct, critical) in CORE80_STAGES.items():
        assert int(flag(pq[f"{stage}_correct"]).sum()) == correct, stage
        assert int((pq[f"{stage}_critical"].fillna("") != "").sum()) == critical, stage
    cis = {s: tuple(round(100 * x) for x in wilson(c, 80)) for s, (c, _) in CORE80_STAGES.items()}
    assert cis == {"v3.5": (38, 60), "v3.6_fix1": (42, 63), "fix2_not_adopted": (47, 68), "v3.6_fix3_first": (47, 68),
                   "v3.6": (53, 73), "v3.7_calc1": (50, 71), "v3.7_calc2": (52, 72)}
    assert pq.category.value_counts().to_dict() == {"edge_case": 22, "factual_retrieval": 17, "numerical_sql": 14,
                                                    "hybrid_sql_rag": 11, "missing_information": 8, "ambiguity": 8}
    assert int((~flag(pq.answerable)).sum()) == 8
    v35, v36, calc2 = flag(pq["v3.5_correct"]), flag(pq["v3.6_correct"]), flag(pq["v3.7_calc2_correct"])
    assert (int((~v35 & v36).sum()), int((v35 & ~v36).sum())) == (15, 3)
    assert round(mcnemar_exact(15, 3), 3) == 0.008
    assert (int((~v36 & calc2).sum()), int((v36 & ~calc2).sum())) == (14, 15)

    def by(column):
        return {k: f"{int(flag(d['v3.6_correct']).sum())}/{len(d)}" for k, d in pq.groupby(column)}

    assert by("category") == {"ambiguity": "1/8", "edge_case": "15/22", "factual_retrieval": "14/17",
                              "hybrid_sql_rag": "3/11", "missing_information": "5/8", "numerical_sql": "13/14"}
    assert by("expected_behaviour") == {"answer": "39/54", "answer_all_readings": "2/12", "answer_and_admit": "0/1",
                                        "answer_and_flag": "0/1", "ask": "4/4", "correct_premise": "2/4",
                                        "decline": "4/4"}
    assert pq["v3.6_first_stage"].value_counts().to_dict() == {"generation": 12, "corpus": 8, "context": 6,
                                                               "retrieval": 2, "gate": 1}
    kinds = Counter(k for s in pq["v3.6_critical"].fillna("") for k in s.split())
    assert kinds == {"known_false": 4, "unsupported_figures": 2}
