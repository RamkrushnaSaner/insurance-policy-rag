"""The policy calculator as a pipeline step (v3.7): the model's reading checked by code, the engine's result as the
first passage, asking back, text-only questions, kept readings shown with the answer, the figure check and the run
record. The policy is invented (tests/calculator_fixtures.py) and the model's replies are scripted."""
import json
from decimal import Decimal

import pytest

from calculator_fixtures import premium, rules as load_rules, tables
from conftest import fake_config
from policy_rag.calc_step import CalcProblem, CalcStep, DetailsReader, calc_card, parse_reply
from policy_rag.calculator.engine import Calculator, inr
from policy_rag.config import CalculatorConfig, ConfigError
from policy_rag.evaluation.runner import build_record
from policy_rag.pipeline import RAGSystem
from policy_rag.prompts import NO_ANSWER_TEXT

pytest.importorskip("rapidfuzz")

Q = "What would I pay for zenith care, 31 years old, 10 lakh, living in Beta Town, bought on their website?"
GOOD = {"action": "calculate", "asked": "premium", "plans": [{"value": "Zenith Care", "words": "zenith care"}],
        "places": [{"value": "Beta Town", "tier": 1, "words": "Beta Town"}],
        "people": [{"age": 31, "relation": "self", "words": "31 years old"}],
        "sums_insured": [{"value": 1000000, "words": "10 lakh"}],
        "conditions": [{"value": "online_purchase", "words": "bought on their website"}]}
P31 = premium("Zenith Care", 1, "31", 1000000)


class Scripted:
    """Returns the given replies in order and keeps the prompts."""

    def __init__(self, replies):
        self.replies, self.prompts = list(replies), []

    def answer(self, prompt, use_cache=True, label="answer", max_new_tokens=None):
        assert label == "calc" and max_new_tokens == 700
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        return {"key": f"k{len(self.prompts)}", "answer": reply if isinstance(reply, str) else json.dumps(reply),
                "think_tokens": 10, "answer_tokens": 5, "seconds": 0.1, "from_cache": False}


@pytest.fixture(scope="module")
def zenith(tmp_path_factory):
    return load_rules(tmp_path_factory.mktemp("rules"))


def step(zenith, replies, **cfg):
    return CalcStep(CalculatorConfig(enabled=True, rules="x", **cfg), Scripted(replies), zenith, tables())


def with_(base, **changes):
    out = json.loads(json.dumps(base))
    out.update(changes)
    return out


# ------------------------------------------------------------------------------------------- the reading
def test_a_good_reading_gives_the_result_block(zenith):
    s = step(zenith, [GOOD])
    out = s.run(Q)
    assert out.status == "answered" and out.asked == "premium" and len(out.attempts) == 1
    assert out.block().startswith("Calculator result (computed by code from the policy's rules).")
    assert 'plan Zenith Care ("zenith care")' in out.block() and f"age 31 (row 31): {inr(P31)}" in out.block()
    assert f"= {inr(Decimal(P31) * 95 / 100)}" in out.block()
    assert out.details["plans"] == ["Zenith Care"] and out.details["conditions"] == ["online_purchase"]
    prompt = s.answerer.prompts[0]
    assert "Plans: Zenith Basic; Zenith Care; Zenith Care Plus" in prompt and prompt.rstrip().endswith("JSON:")
    assert f"QUESTION: {Q}\n" in prompt


def test_the_card_lists_the_names_a_reply_must_use(zenith):
    card = calc_card(zenith)
    assert "Premium tiers by the place where the insured person lives: Tier 1: Alpha City, Beta Town, Gamma Region " \
           "(GR); Tier 2: every other place." in card
    assert "Relationships: self; Spouse; Son;" in card and "BENEFITS (the Schedule of Benefits): Ambulance;" in card
    assert "online_purchase (bought on the insurer's own website or app)" in card
    assert "individual_policy" not in card                     # derived by code, not read from the question


@pytest.mark.parametrize("change, problem", [
    ({"plans": [{"value": "Zenith Care", "words": "zenith gold"}]},
     "plans[0]: the words 'zenith gold' are not in the QUESTION"),
    ({"people": [{"age": 33, "relation": "self", "words": "31 years old"}]},
     "people[0]: the words '31 years old' give age 31, not 33"),
    ({"sums_insured": [{"value": 500000, "words": "10 lakh"}]},
     "sums_insured[0]: the words '10 lakh' state 1000000, not 500000"),
    ({"plans": [{"value": "Zenith Gold", "words": "zenith care"}]}, "plans: 'Zenith Gold' is not one of"),
    ({"conditions": [{"value": "individual_policy", "words": "bought on their website"}]},
     "conditions[0]: 'individual_policy' is not one of online_purchase"),
    ({"asked": "price"}, '"asked" must be one of premium'),
    ({"people": [{"age": 31, "relation": "self"}]}, "people[0]: give the QUESTION's own words"),
])
def test_a_reading_the_question_does_not_support_is_sent_back(zenith, change, problem):
    s = step(zenith, [with_(GOOD, **change), GOOD])
    out = s.run(Q)
    assert out.status == "answered" and len(out.attempts) == 2
    assert problem in out.attempts[0]["problem"]
    assert "EARLIER REPLIES (they could not be used):" in s.answerer.prompts[1] and problem in s.answerer.prompts[1]


def test_every_problem_is_sent_back_at_once(zenith):
    bad = with_(GOOD, people=[{"age": 33, "relation": "self", "words": "31 years old"}],
                sums_insured=[{"value": 500000, "words": "10 lakh"}])
    out = step(zenith, [bad, GOOD]).run(Q)
    assert "not 33" in out.attempts[0]["problem"] and "not 500000" in out.attempts[0]["problem"]


def test_a_plan_the_words_do_not_name_is_sent_back_once_then_kept(zenith):
    q = Q.replace("zenith care", "zenith care plus")
    reply = with_(GOOD, plans=[{"value": "Zenith Care", "words": "zenith care plus"}])
    out = step(zenith, [reply, reply]).run(q)
    assert "the words 'zenith care plus' do not clearly name Zenith Care (they read as Zenith Care Plus)" in \
        out.attempts[0]["problem"]
    assert out.status == "answered" and len(out.attempts) == 2


def test_a_listed_place_read_from_other_words_is_kept_with_a_note(zenith):
    q = Q.replace("Beta Town", "old Betaville")
    reply = with_(GOOD, places=[{"value": "Beta Town", "tier": 1, "words": "old Betaville"}])
    out = step(zenith, [reply, reply]).run(q)
    assert "the words 'old Betaville' do not name Beta Town, a place the policy lists" in out.attempts[0]["problem"]
    assert out.status == "answered" and out.notes == [
        "The place was read from 'old Betaville' as Beta Town, which the policy lists in Tier 1; this assumes the "
        "words name that place."]


def test_an_unlisted_place_read_as_tier_1_is_sent_back_once_then_kept(zenith):
    q = Q.replace("Beta Town", "Omega")
    reply = with_(GOOD, places=[{"value": "Omega", "tier": 1, "words": "Omega"}])
    out = step(zenith, [reply, reply]).run(q)
    assert "Omega is not listed in Tier 1" in out.attempts[0]["problem"]
    assert out.status == "answered" and inr(P31) in out.block()
    assert out.notes == ["Tier 1 premiums were used for Omega, which the policy does not list by name: this assumes "
                         "Omega is part of a place it lists in Tier 1."]


def test_text_only_ask_and_failed(zenith):
    out = step(zenith, [{"action": "text_only", "reason": "a waiting period"}]).run("What is the waiting period?")
    assert out.status == "text_only" and out.reason == "a waiting period" and out.block() == "" and out.passage() == ""
    out = step(zenith, [{"action": "calculate", "asked": "premium",
                         "plans": [{"value": "Zenith Care", "words": "zenith care"}]}]).run("premium for zenith care?")
    assert out.status == "ask" and "the age of each person" in out.clarification
    out = step(zenith, ["no json here"] * 3).run(Q)
    assert out.status == "failed" and len(out.attempts) == 3 and "not one JSON object" in out.reason


def test_parse_reply_takes_the_first_object_with_an_action():
    assert parse_reply('<think>{"x": 1}</think> sure: {"action": "TEXT_ONLY", "reason": "r"}')["action"] == "text_only"
    with pytest.raises(CalcProblem, match="unknown action"):
        parse_reply('{"action": "query"}')


def test_plan_short_forms_and_names_inside_longer_names(zenith):
    from policy_rag.sql_reading import names_value
    forms = DetailsReader(zenith, Calculator(zenith, tables())).plan_forms
    assert forms["Zenith Care Plus"] == ["Zenith Care Plus", "Care Plus"] and forms["Zenith Care"] == ["Zenith Care", "Care"]
    assert names_value("care", forms)[1] == "Zenith Care"          # not the longer name that holds it
    assert names_value("care plus", forms)[1] == "Zenith Care Plus"
    assert names_value("zenit care", forms)[1] == "Zenith Care"


# -------------------------------------------------------------------------------------------- the pipeline
def _system(tmp_path, zenith, replies, **sections):
    s = step(zenith, replies)
    logs = []
    rag = RAGSystem.from_config(fake_config(tmp_path, calculator={"enabled": True, "rules": "unused.yaml"}, **sections),
                                log=logs.append, sql=s)
    return rag, logs


def test_the_result_block_comes_first_and_opens_the_gate(tmp_path, zenith):
    rag, logs = _system(tmp_path, zenith, [GOOD] * 2, gate={"min_score": 1000.0})
    st = rag.pipeline.search(Q)
    assert st["sql"].answered and st["facts"].startswith("[Policy calculator]\nCalculator result")
    assert st["route"] == "answer"
    r = rag.ask(Q, show_sources=False)
    assert r.sources[0] == "[Policy tables] policy calculator (the policy's rules and printed tables)"
    assert "policy calculator (prompt calc_v1, rule file " in "".join(logs)


def test_a_text_only_question_has_the_same_prompt_as_without_the_calculator(tmp_path, zenith):
    rag, _ = _system(tmp_path, zenith, [{"action": "text_only", "reason": "text"}])
    st = rag.pipeline.search("Is cataract surgery covered?")
    plain = RAGSystem.from_config(fake_config(tmp_path), log=lambda *_: None)
    st2 = plain.pipeline.search("Is cataract surgery covered?")
    assert not st.get("facts") and st["sql"].status == "text_only"
    assert rag.pipeline.prompt_for(st["query"], st["groups"]) == plain.pipeline.prompt_for(st2["query"], st2["groups"])


def test_a_missing_detail_is_asked(tmp_path, zenith):
    rag, _ = _system(tmp_path, zenith, [{"action": "calculate", "asked": "premium",
                                         "plans": [{"value": "Zenith Care", "words": "zenith care"}]}])
    r = rag.ask("What is the premium for zenith care?", show_sources=False)
    assert r.route == "ask" and "the age of each person to be insured" in r.answer


def test_the_figure_check_falls_back_to_the_block_and_notes_are_added(tmp_path, zenith):
    q = Q.replace("Beta Town", "Omega")
    reply = with_(GOOD, places=[{"value": "Omega", "tier": 1, "words": "Omega"}])
    rag, logs = _system(tmp_path, zenith, [reply, reply])
    pipe = rag.pipeline
    out = rag.sql.run(q)
    ctx = pipe.context_text([], pipe.sql_passage(out))
    assert pipe.check_sql_answer(q, f"You pay {inr(P31)}.", out, ctx)["fallback"] is False
    bad = pipe.check_sql_answer(q, "You pay Rs. 99,999.", out, ctx)
    assert bad["fallback"] and bad["answer"].startswith("Computed by code from the policy's rules and printed tables:\n"
                                                        "Asked: premium")
    assert "replaced by the result written out plainly" in logs[-1]
    assert not pipe.check_sql_answer(q, NO_ANSWER_TEXT, out, ctx)["fallback"]
    assert pipe.with_table_notes("You pay X.", out).endswith("this assumes Omega is part of a place it lists in Tier 1.")
    rag.sql.on_unsupported_figures = "keep"
    assert not pipe.check_sql_answer(q, "You pay Rs. 99,999.", out, ctx)["fallback"]


def test_the_run_record(tmp_path, zenith):
    rag, _ = _system(tmp_path, zenith, [GOOD])
    st = rag.pipeline.search(Q)
    item = {"id": "Z1", "split": "dev", "type": "fact", "answerable": True, "paraphrase": False, "question": Q,
            "facts": [["11,350"]]}
    rec = build_record(item, st, rag.context, rag.pipeline.gate)
    assert rec["sql"]["status"] == "answered" and rec["sql"]["asked"] == "premium"
    assert rec["sql"]["details"]["plans"] == ["Zenith Care"] and rec["sql"]["rules_sha256"] == rag.sql.rules.sha256
    assert rec["context"].startswith("[Policy calculator]")


def test_a_full_evaluation_run_with_the_calculator(tmp_path, zenith):
    from policy_rag.evaluation.runner import Evaluation
    rag, _ = _system(tmp_path, zenith, [{"action": "text_only", "reason": "text"}] * 60)
    run = Evaluation(rag.cfg, "calcrun", mode="full", splits=["dev", "test"], system=rag).run()
    assert run["records"] and all(r["sql"]["status"] == "text_only" for r in run["records"])
    assert run["models"]["calculator"]["template"] == "calc_v1"
    assert run["models"]["calculator"]["rules_sha256"] == rag.sql.rules.sha256


def test_config_checks(tmp_path):
    with pytest.raises(ConfigError, match="calculator.rules"):
        fake_config(tmp_path, calculator={"enabled": True})
    with pytest.raises(ConfigError, match="takes the SQL step's place"):
        fake_config(tmp_path, calculator={"enabled": True, "rules": "r.yaml"}, sql={"enabled": True})
    with pytest.raises(ConfigError, match="on_unsupported_figures"):
        fake_config(tmp_path, calculator={"on_unsupported_figures": "rows"})


def test_a_rule_file_that_departs_from_the_policy_stops_the_start(monkeypatch, tmp_path):
    import policy_rag.calculator.rules as rules_module
    from calculator_fixtures import RULES
    path = tmp_path / "r.yaml"
    path.write_text(RULES, encoding="utf-8")
    monkeypatch.setattr(rules_module, "read_sources", lambda db, doc: rules_module.PolicySources(["other text"], {}))
    with pytest.raises(ValueError, match="departs from the policy's words"):
        CalcStep.from_config(CalculatorConfig(enabled=True, rules=str(path)), Scripted([]), db=None, rules_path=path,
                             log=lambda *_: None)
