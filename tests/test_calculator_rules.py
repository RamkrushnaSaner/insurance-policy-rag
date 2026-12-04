"""The rule file of the policy calculator: its format (load_rules) and the check against the policy's words
(check_rules). The policy, its plans, text and tables are invented (Zenith Care); no policy text is used."""
from decimal import Decimal

import pytest

from policy_rag.calculator.rules import (PolicySources, RuleFileError, check_rules, load_rules, numbers_in)

RULES = """\
format: 1
policy: zenith-care
name: Zenith Care (invented)
plans: [Zenith Care, Zenith Care Plus]
rules:
  tier.by_city:
    section: "14"
    status: stated
    quotes: ["Tier 1: Alpha City and Beta Town.", "Tier 2: Rest of Zland."]
    tiers: {1: [Alpha City, Beta Town]}
    rest: 2
  age.row:
    section: Annexure-Z
    status: stated
    quotes: ["*Renewal only (invented)"]
    table: premium_table
    column: age
    renewal_only_mark: "*"
  si.options:
    section: "2"
    status: conflict
    quotes: ["The Sum Insured is 5/10 Lakhs for Zenith Care; 10 Lakhs for Zenith Care Plus."]
    by_plan: {Zenith Care: [500000, 1000000], Zenith Care Plus: [1000000]}
    same_for_all_insured: true
    conflict:
      about: Zenith Care Plus at 5 lakh
      sources:
        - {section: "2", quote: "10 Lakhs for Zenith Care Plus"}
        - {section: Annexure-Z, table: premium_table, column: si_500000, where: {plan: Zenith Care Plus}}
  discount.capped:
    section: "8"
    status: stated
    quotes: ["Online Discount: 4% when bought on our website.",
             "Family Discount: 8% for two or more members on the individual option.",
             "Together these discounts shall not exceed 10.5%."]
    decided: the discounts are added
    discounts:
      online: {percent: 4, when: [online_purchase], when_renewing: [no_intermediary]}
      family: {percent: 8, when: [individual_policy, two_or_more_members]}
    combine: add
    cap: 10.5
  discount.long_term:
    section: "8"
    status: stated
    quotes: ["Long term: 5% for a 2-year policy paid in advance."]
    by_tenure: {2: 5}
    when: [single_premium_in_advance]
  discount.floater:
    section: "15"
    status: illustrated
    quotes: ["Floater discount of 30% is applied on all the members except the oldest member"]
    decided: computed and labelled as illustrated
    percent: 30
    applies_to: all_but_oldest
    when: [floater_policy]
  discount.combination:
    section: "8"
    status: not_stated
    decided: each discount group is shown separately
  discount.deductible:
    section: "8"
    status: stated
    quotes: ["Deductible Discount: If a deductible of 25k is opted for all insured persons, this discount applies."]
    table: deductible_discount_table
    row: deductible_inr
    amounts: [25000]
    when: [opted_for_all_insured]
    columns:
      - {plans: [Zenith Care], sum_insured_up_to: 1000000, column: pct_zenith}
  checkup.limit:
    section: "9"
    status: stated
    quotes: ["A health check is paid on each continuous renewal and does not reduce the Sum Insured."]
    table: checkup_limit_table
    row: policy_type
    columns: {500000: limit_si_5_lakhs, 1000000: limit_si_10_lakhs}
    only_on_renewal: true
    reduces_sum_insured: false
  benefit.schedule:
    section: Annexure-Y
    status: stated
    quotes: ["Claims are paid in Zland only (invented)."]
    rows:
      - name: Ambulance
        group: Base Covers
        item: "1"
        by_plan: {Zenith Care: Covered, Zenith Care Plus: Not Covered}
        quote: "Ambulance (Base Covers, item 1) is Covered for Zenith Care; Not Covered for Zenith Care Plus."
        opted_separately: true
      - name: Health Check
        by_plan: {Zenith Care: Rs. 900, Zenith Care Plus: Rs. 900}
        quote: "Health Check is Rs. 900 for Zenith Care and Zenith Care Plus."
"""

TEXTS = [
    "14. Premium Tier. a. Tier 1: Alpha City and Beta Town. b. Tier 2: Rest of Zland.",
    "The Sum Insured is 5/10 Lakhs for Zenith Care; 10 Lakhs for Zenith Care Plus.",
    "• Online Discount: 4% when bought on our website. • Family Discount: 8% for two or more members on the "
    "individual option. Together these discounts shall not exceed 10.5%.",
    "• Long term: 5% for a 2-year policy paid in advance.",
    "the premium of ₹9,000 gets a Floater discount of 30% is applied on all the members except the oldest member",
    "Deductible Discount: If a deductible of 25k is opted for all insured persons, this discount applies.",
    "A health check is paid on each continuous renewal and does not reduce the Sum Insured.",
    "Ambulance (Base Covers, item 1) is Covered for Zenith Care; Not Covered for Zenith Care Plus.",
    "Health Check is Rs. 900 for Zenith Care and Zenith Care Plus.",
    "Note: Claims are paid in Zland  only (invented).",       # spacing differs from the quote: matched after normalising
    "*Renewal only (invented)",
]
COLUMNS = {
    "premium_table": {"plan": "Plan named in the printed title", "age": "Printed heading: Age (as printed)",
                      "si_500000": "Printed heading: Sum Insured 500,000 (premium in Rs.)",
                      "si_1000000": "Printed heading: Sum Insured 1,000,000 (premium in Rs.)"},
    "checkup_limit_table": {"policy_type": "Individual or family floater",
                            "limit_si_5_lakhs": "Printed heading: 5 Lakhs (Limit of Cover in Rs.)",
                            "limit_si_10_lakhs": "Printed heading: 10 Lakhs (Limit of Cover in Rs.)"},
    "deductible_discount_table": {"deductible_inr": "Printed heading: Deductible amount (INR)",
                                  "pct_zenith": "Printed heading: Zenith Care / Base SI <= 10 lakhs (discount %)"},
}


def printed(table, column, where):
    return 4 if (table, column, dict(where)) == ("premium_table", "si_500000", {"plan": "Zenith Care Plus"}) else 0


SOURCES = PolicySources(TEXTS, COLUMNS, printed)


def rule_file(tmp_path, text=RULES, *changes):
    for old, new in changes:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    path = tmp_path / "rules.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_invented_rule_file_loads_and_matches_its_policy(tmp_path):
    rules = load_rules(rule_file(tmp_path))
    assert rules.policy == "zenith-care" and rules.plans == ("Zenith Care", "Zenith Care Plus")
    assert rules.get("discount.capped")["cap"] == 10.5 and rules.get("discount.nri") is None
    assert rules.get("discount.floater").decided == "computed and labelled as illustrated"
    assert [(b.name, b.by_plan["Zenith Care Plus"], b.opted_separately) for b in rules.benefits] == [
        ("Ambulance", "Not Covered", True), ("Health Check", "Rs. 900", False)]
    assert rules.summary().startswith("zenith-care: 10 rules (7 stated, 1 illustrated, 1 not stated, 1 conflict), "
                                      "2 benefit rows, 2 plans, 15 quotes; sha256 ")
    assert check_rules(rules, SOURCES) == []


@pytest.mark.parametrize("old, new, message", [
    ("  tier.by_city:", "  tier.by_town:", "rule tier.by_town: unknown rule id"),
    ("    rest: 2\n", "", "rule tier.by_city: missing rest"),
    ('    section: "14"', "    section: 14", "rule tier.by_city: section must be a string in quotes"),
    ("    tiers: {1: [Alpha City, Beta Town]}", "    tiers: {1: [Alpha City, Beta Town]}\n    tier_names: [A]",
     "rule tier.by_city: unknown keys ['tier_names']"),
    ('    quotes: ["Long term: 5% for a 2-year policy paid in advance."]\n', "",
     "rule discount.long_term: a stated rule needs the policy's words"),
    ("    decided: computed and labelled as illustrated\n", "", "rule discount.floater: a illustrated rule needs the decision"),
    ("    status: conflict", "    status: stated", "rule si.options: status conflict and a conflict entry go together"),
    ("        - {section: \"2\", quote: \"10 Lakhs for Zenith Care Plus\"}\n", "",
     "rule si.options: a conflict needs at least two sources"),
    ("    when: [single_premium_in_advance]", "    when: [paid_upfront]",
     "rule discount.long_term: when must be a list of conditions from"),
    ("when_renewing: [no_intermediary]", "when_renewing: [no_agent]",
     "rule discount.capped: discounts.online.when_renewing must be a list of conditions from"),
    ("        opted_separately: true", "        opted_separately: yes please",
     "rule benefit.schedule: benefit 'Ambulance': opted_separately must be true or false"),
    ("    combine: add", "    combine: multiply", "rule discount.capped: combine must be one of ['add']"),
    ("    applies_to: all_but_oldest", "    applies_to: everyone", "rule discount.floater: applies_to must be one of"),
    ("{plans: [Zenith Care], sum", "{plans: [Zenith Kare], sum",
     "rule discount.deductible: columns.0.plans names a plan not in plans: 'Zenith Kare'"),
    ("        by_plan: {Zenith Care: Rs. 900, Zenith Care Plus: Rs. 900}", "        by_plan: {Zenith Care: Rs. 900}",
     "rule benefit.schedule: benefit 'Health Check': by_plan must give a value for each plan"),
    ("    column: age", "    column: Age", "rule age.row: column must name a table or column"),
    ("format: 1", "format: 2", "format must be 1"),
    ("plans: [Zenith Care, Zenith Care Plus]", "plans: [Zenith Care, Zenith Care]", "plans lists a plan twice"),
])
def test_a_format_error_is_named(tmp_path, old, new, message):
    with pytest.raises(RuleFileError) as e:
        load_rules(rule_file(tmp_path, RULES, (old, new)))
    assert message in str(e.value)


@pytest.mark.parametrize("old, new, problem", [
    # a value the quotes do not state
    ("    by_tenure: {2: 5}", "    by_tenure: {2: 7.5}", "discount.long_term.by_tenure.2: 7.5 is not in the quotes"),
    ("    by_tenure: {2: 5}", "    by_tenure: {3: 5}", "discount.long_term.by_tenure.3: 3 is not in the quotes"),
    ("    cap: 10.5", "    cap: 105", "discount.capped.cap: 105 is not in the quotes"),
    ("[Alpha City, Beta Town]", "[Alpha City, Gamma Village]",
     "tier.by_city.tiers.1.1: 'Gamma Village' is not in the quotes"),
    # a quote the policy does not contain
    ('["Tier 1: Alpha City and Beta Town.", ', '["Tier 1: Alpha City, Beta Town.", ',
     "tier.by_city: quote not in the policy text: 'Tier 1: Alpha City, Beta Town.'"),
    ('quote: "10 Lakhs for Zenith Care Plus"', 'quote: "Plus"', "si.options: quote too short to identify a sentence"),
    # a value read from the wrong printed column
    ("{500000: limit_si_5_lakhs, 1000000: limit_si_10_lakhs}", "{500000: limit_si_10_lakhs, 1000000: limit_si_10_lakhs}",
     "checkup.limit.columns.500000: 500000 is not in the printed heading of limit_si_10_lakhs"),
    ("sum_insured_up_to: 1000000", "sum_insured_up_to: 1500000",
     "discount.deductible.columns.0.sum_insured_up_to: 1500000 is not in the quotes"),
    # tables, columns and printed cells that do not exist
    ("    table: checkup_limit_table", "    table: checkup_table", "checkup.limit.table: no table 'checkup_table'"),
    ("    row: deductible_inr", "    row: deductible", "discount.deductible.row: column 'deductible' is not in"),
    ("where: {plan: Zenith Care Plus}", "where: {plan: Zenith Care}",
     "si.options.conflict.sources.1: no printed value in premium_table.si_500000 where {'plan': 'Zenith Care'}"),
])
def test_the_check_finds_what_the_policy_does_not_say(tmp_path, old, new, problem):
    problems = check_rules(load_rules(rule_file(tmp_path, RULES, (old, new))), SOURCES)
    assert any(problem in p for p in problems), problems


def test_optional_values_are_accepted_only_for_their_rule(tmp_path):
    waiver = """\
  deductible.waiver:
    section: "4.7.1"
    status: stated
    quotes: ["The deductible can be reduced or waived once, after 5 years, if the eldest is under 50 and 61."]
    eldest_below_at_purchase: 50
    after_continuous_years: 5
    eldest_below_at_waiver: 61
    once_in_lifetime: true
    choices: [reduced, waived]
"""
    text = RULES.replace("  discount.combination:", waiver + "  discount.combination:")
    sources = PolicySources(TEXTS + ["The deductible can be reduced or waived once, after 5 years, if the eldest is "
                                     "under 50 and 61."], COLUMNS, printed)
    rules = load_rules(rule_file(tmp_path, text))
    assert rules.get("deductible.waiver")["choices"] == ["reduced", "waived"] and check_rules(rules, sources) == []
    with pytest.raises(RuleFileError, match=r"rule tier.by_city: unknown keys \['choices'\]"):
        load_rules(rule_file(tmp_path, text, ("    rest: 2\n", "    rest: 2\n    choices: [a]\n")))


def test_a_rows_own_quote_replaces_the_rules_quotes(tmp_path):
    # "Zland only" is in the schedule's quotes but not in the row's own quote: the row's value is not supported
    rules = load_rules(rule_file(tmp_path, RULES, ("Zenith Care: Rs. 900, Zenith", "Zenith Care: Zland only, Zenith")))
    assert check_rules(rules, SOURCES) == [
        "benefit.schedule.rows.1.by_plan.Zenith Care: 'Zland only' is not in the quotes"]


def test_the_check_needs_the_policy_text_and_names_the_plans_it_lacks(tmp_path):
    rules = load_rules(rule_file(tmp_path))
    assert check_rules(rules, PolicySources([], COLUMNS, printed)) == [
        "no policy text for document 'zenith-care' in the database's active version"]
    texts = [t.replace("Zenith Care Plus", "Zenith Plus") for t in TEXTS]
    assert "plans: 'Zenith Care Plus' is not in the policy text" in check_rules(rules, PolicySources(texts, COLUMNS, printed))


@pytest.mark.parametrize("text, numbers", [
    ("5/10/15 Lakhs", {5, 10, 15, 500000, 1000000, 1500000}),
    ("20, 25 & 50 Lakhs (Limit of Cover in Rs.)", {20, 25, 50, 2000000, 2500000, 5000000}),
    ("25k/50k/ 100K", {25, 50, 100, 25000, 50000, 100000}),
    ("₹500,000, ₹10,00,000 and ₹200,00,000", {500000, 1000000, 20000000}),
    ("a discount of 7.5% and 10% will be offered", {Decimal("7.5"), 10}),
    ("premium above Rs.2,000 with the Company", {2000}),
    ("Covered Up to 5 L", {5, 500000}),
    ("up to a maximum of Rs. 1 Crore", {1, 10000000}),
    ("91 days to 65 years.", {91, 65}),
    ("a period of 1, 2 or 3 year(s)", {1, 2, 3}),
    ("Sections 4.8 and 4.10", {Decimal("4.8"), Decimal("4.10")}),
])
def test_numbers_in_reads_printed_numbers_and_their_rupee_values(text, numbers):
    assert numbers_in(text) == {Decimal(n) for n in numbers}


def test_check_rules_command(tmp_path, monkeypatch, capsys):
    import policy_rag.calculator.rules as rules_module
    from policy_rag.cli import main
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")          # never connected: the sources are invented
    monkeypatch.setattr(rules_module, "read_sources", lambda db, doc: SOURCES)
    main(["check-rules", str(rule_file(tmp_path))])
    assert "Checked: every quote is in the policy text" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        main(["check-rules", str(rule_file(tmp_path, RULES, ("    cap: 10.5", "    cap: 15")))])
    assert e.value.code == 1
    assert "discount.capped.cap: 15 is not in the quotes" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        main(["check-rules", str(rule_file(tmp_path, RULES, ("format: 1", "format: 0")))])
    assert "format must be 1" in str(e.value.code)
