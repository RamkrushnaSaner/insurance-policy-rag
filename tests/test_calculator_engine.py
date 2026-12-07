"""The calculator's engine, operation by operation, on an invented policy (tests/calculator_fixtures.py).

Every expected figure is worked out here from the invented tables (``premium``), not copied from the engine."""
from decimal import Decimal

import pytest

from calculator_fixtures import premium, rules as load_rules, tables
from policy_rag.calculator.details import Details, DetailsError
from policy_rag.calculator.engine import Calculator, figures_in, inr, src
from policy_rag.calculator.tables import MemoryTables, TableError


@pytest.fixture(scope="module")
def zenith(tmp_path_factory):
    return load_rules(tmp_path_factory.mktemp("rules"))


@pytest.fixture
def calc(zenith):
    return Calculator(zenith, tables())


def run(calc, zenith, insisted=(), **data):
    return calc.calculate(Details.from_dict(data, zenith), insisted)


def care(**more):
    base = {"asked": "premium", "plans": ["Zenith Care"], "sums_insured": [1000000], "tiers": [2]}
    base.update(more)
    return base


# --------------------------------------------------------------------------------------------- formatting
def test_rupees_percentages_and_sections_read_as_printed():
    assert inr(1234567) == "₹12,34,567" and inr(500) == "₹500" and inr(Decimal("672.5")) == "₹672.50"
    assert figures_in("₹12,34,567 and 7.5% of ₹672.50") == {Decimal(1234567), Decimal("7.5"), Decimal("672.50")}
    assert src("14") == "Section 14" and src("Annexure-C") == "Annexure C" and src("2, Annexure-A") == "Section 2, Annexure A"


# -------------------------------------------------------------------------------------- 1. resolve by rule
def test_a_listed_place_decides_the_tier_and_corrects_a_stated_one(calc, zenith):
    r = run(calc, zenith, **care(tiers=[2], places=[{"name": "Beta Town", "tier_read": 1}], people=[{"age": 31}]))
    assert r.status == "answer"
    assert "Tier: Beta Town is Tier 1 (Section 14)." in r.block
    assert "Correction: The question states Tier 2, but the policy lists Beta Town in Tier 1" in r.block
    assert inr(premium("Zenith Care", 1, "31", 1000000)) in r.block


def test_a_short_name_in_brackets_is_the_listed_place(calc, zenith):
    r = run(calc, zenith, **care(tiers=[], places=[{"name": "GR"}], people=[{"age": 31}]))
    assert "Tier: GR is Tier 1" in r.block


def test_an_unlisted_place_is_the_rest_tier_and_a_stated_tier_1_is_corrected(calc, zenith):
    r = run(calc, zenith, **care(tiers=[1], places=[{"name": "Delta", "tier_read": 2}], people=[{"age": 31}]))
    assert "Delta is not one of the places the policy lists in Tier 1, so it is Tier 2" in r.block
    assert "Correction: The question states Tier 1, but the policy does not list Delta in Tier 1" in r.block
    assert inr(premium("Zenith Care", 2, "31", 1000000)) in r.block


def test_an_unlisted_place_read_as_tier_1_is_sent_back_once_then_accepted(calc, zenith):
    data = care(tiers=[], places=[{"name": "Omega", "tier_read": 1}], people=[{"age": 31}])
    r = run(calc, zenith, **data)
    assert r.status == "send_back" and r.problems[0][0] == "unlisted-place:omega"
    assert "Section 14 lists Alpha City, Beta Town and Gamma Region (GR)" in r.problems[0][1]
    r = run(calc, zenith, insisted=["unlisted-place:omega"], **data)
    assert r.status == "answer" and "this assumes Omega is part of a place it lists" in r.block
    assert inr(premium("Zenith Care", 1, "31", 1000000)) in r.block


def test_an_age_finds_its_row_and_the_open_top_row(calc, zenith):
    r = run(calc, zenith, **care(people=[{"age": 70}], renewal=True))
    assert "age 70 (row >=63*)" in r.block and inr(premium("Zenith Care", 2, ">=63*", 1000000)) in r.block


def test_an_age_in_part_years_uses_completed_years_and_prints_no_other_row(calc, zenith):
    # the core-80 calc run: the block named the next row's premium, and that figure reached the person (a wrong row)
    r = run(calc, zenith, **care(people=[{"age": "2.5", "relation": "Son"}]))
    assert "age 2.5 (row 2)" in r.block and "counted in completed years (row 2); the policy does not say how part " \
        "years count." in r.block
    assert inr(premium('Zenith Care', 2, '3', 1000000)) not in r.block
    assert Decimal(premium('Zenith Care', 2, '3', 1000000)) not in r.figures


def test_a_listed_place_read_in_another_tier_is_corrected(calc, zenith):
    r = run(calc, zenith, **care(tiers=[], places=[{"name": "Beta Town", "tier_read": 2}], people=[{"age": 31}]))
    assert r.status == "answer" and inr(premium("Zenith Care", 1, "31", 1000000)) in r.block
    assert "Correction: Beta Town was read as Tier 2, but the policy lists Beta Town in Tier 1 (Section 14), so " \
           "Tier 1 applies." in r.block
    r = run(calc, zenith, **care(tiers=[], places=[{"name": "Beta Town", "tier_read": 1}], people=[{"age": 31}]))
    assert "Correction" not in r.block


# ---------------------------------------------------------------------------------------- 2. fill or ask
def test_a_missing_tier_lists_both_tiers_labelled(calc, zenith):
    r = run(calc, zenith, **care(tiers=[], people=[{"age": 31}]))
    assert "Listed: the question does not state the tier" in r.block
    assert "Case 1: Tier 1" in r.block and "Case 2: Tier 2" in r.block
    for tier in (1, 2):
        assert inr(premium("Zenith Care", tier, "31", 1000000)) in r.block


def test_too_many_missing_details_are_asked_for(calc, zenith):
    r = run(calc, zenith, asked="premium", people=[{"age": 31}])
    assert r.status == "ask" and "the plan, the city of residence (or its premium tier) and the Sum Insured" in r.ask


def test_a_premium_without_an_age_is_always_asked(calc, zenith):
    r = run(calc, zenith, **care(people=[]))
    assert r.status == "ask" and "the age of each person" in r.ask


def test_a_missing_sum_insured_lists_only_the_plans_options(calc, zenith):
    r = run(calc, zenith, **care(sums_insured=[], plans=["Zenith Care Plus"], people=[{"age": 31}]))
    assert "Sum Insured ₹10,00,000" in r.block and "Sum Insured ₹25,00,000" in r.block
    assert "Sum Insured ₹5,00,000" not in r.block                 # not an option of Zenith Care Plus


# --------------------------------------------------------------------------------------- 3. look up
def test_a_plan_without_printed_premiums_is_said_so(calc, zenith):
    r = run(calc, zenith, **care(plans=["Zenith Basic"], people=[{"age": 31}]))
    assert "No premium is printed for Zenith Basic: Annexure Z prints premiums only for Zenith Care and Zenith Care Plus" \
        in r.block


def test_a_sum_insured_that_is_not_printed_has_no_figure(calc, zenith):
    r = run(calc, zenith, **care(sums_insured=[700000], people=[{"age": 31}]))
    assert "No premium is printed for a Sum Insured of ₹7,00,000" in r.block and "Steps" not in r.block


# ---------------------------------------------------------------------------------------- 4. eligibility
def test_a_renewal_only_row_for_a_new_policy_is_a_condition_not_a_refusal(calc, zenith):
    r = run(calc, zenith, **care(people=[{"age": 61}], renewal=False))
    assert inr(premium("Zenith Care", 2, "61*", 1000000)) in r.block
    assert "Rows marked * (such as 61*) are printed 'Renewal only' (Annexure Z)" in r.block
    assert "A new policy cannot be bought at age 61: the maximum entry age is 60" in r.block


def test_the_conflict_is_shown_with_both_sources(calc, zenith):
    r = run(calc, zenith, **care(plans=["Zenith Care Plus"], sums_insured=[500000], people=[{"age": 31}]))
    assert inr(premium("Zenith Care Plus", 2, "31", 500000)) in r.block
    assert ('Conflict: Zenith Care Plus at Rs 5,00,000: Section 2 does not offer it, but the premium table prints it. '
            'Section 2 says "10/25 Lakhs for Zenith Care Plus". The premium shown is the one Annexure Z prints') in r.block


def test_a_floater_with_a_relative_it_does_not_cover_states_the_condition(calc, zenith):
    r = run(calc, zenith, **care(policy_type="family_floater",
                                 people=[{"age": 35, "relation": "self"}, {"age": 58, "relation": "Grandmother"}]))
    assert "A family floater covers only self, spouse, parents, parents-in-law and dependent children (Section 1); " \
           "Grandmother can be insured on an individual policy." in r.block


@pytest.mark.parametrize("daughter, over", [(25, False), (26, True)])
def test_a_son_or_daughter_up_to_the_child_entry_age_counts_as_a_child(calc, zenith, daughter, over):
    r = run(calc, zenith, **care(policy_type="family_floater",
                                 people=[{"age": 50, "relation": "self"}, {"age": 48, "relation": "Spouse"},
                                         {"age": daughter, "relation": "Daughter"}]))
    assert ("A family floater policy covers at most 2 adults" in r.block) is over


@pytest.mark.parametrize("people, policy_type, expected", [
    ([{"age": 35, "relation": "self"}, {"age": 58, "relation": "Grandmother"}], "family_floater",
     "No: Grandmother cannot be in a family floater"),
    ([{"age": 3, "relation": "Son"}], None, "Condition: a child under 5 can be insured only if a parent is insured"),
    ([{"age": 8, "relation": "Daughter"}], None, "Yes: a child aged 5 to 25 can be insured without a parent, on an "
                                                 "individual basis"),
    ([{"age": 64, "relation": "self"}], None, "No: self (age 64) is outside the entry ages for an adult (18 years to 60 "
                                              "years, Section 1); a new policy is not possible"),
    ([{"age": 30, "relation": "Son"}], None, "Yes: Son (age 30) is within the entry ages for an adult"),
])
def test_eligibility_checks(calc, zenith, people, policy_type, expected):
    r = run(calc, zenith, asked="eligibility", people=people, policy_type=policy_type)
    assert expected in r.block


def test_the_deductible_waiver_checks_each_condition(calc, zenith):
    r = run(calc, zenith, asked="eligibility", waiver=True, people=[{"age": 56, "relation": "self"}],
            eldest_age_at_purchase=44, years_insured=3)
    assert "Yes: the eldest insured person was under 45 when the policy was bought (here 44" in r.block
    assert "No: 4 continuous policy years are completed (here 3" in r.block
    assert "No: the eldest insured person is under 55 when the option is used (here 56" in r.block
    assert "can then be reduced or waived, only once in the lifetime of the policy" in r.block


# ----------------------------------------------------------------------------------------- 5. discounts
def test_one_discount_gives_one_final_figure(calc, zenith):
    r = run(calc, zenith, **care(people=[{"age": 45}], conditions=["online_purchase"]))
    p = premium("Zenith Care", 2, "45", 1000000)
    assert f"Online discount 5%, Section 8: {inr(Decimal(p) * 5 / 100)}" in r.block
    assert f"Premium after discounts: {inr(p)} - {inr(Decimal(p) * 5 / 100)} = {inr(Decimal(p) * 95 / 100)}" in r.block


def test_the_capped_discounts_are_added_and_capped(calc, zenith):
    r = run(calc, zenith, **care(policy_type="individual", conditions=["online_purchase", "other_retail_policy"],
                                 people=[{"age": 45, "relation": "self"}, {"age": 42, "relation": "Spouse"}]))
    total = premium("Zenith Care", 2, "45", 1000000) + premium("Zenith Care", 2, "42", 1000000)
    assert "online 5% + loyalty 2.5% + family 10% = 17.5%, capped at 15%" in r.block
    assert f"= {inr(Decimal(total) * 85 / 100)}" in r.block


def test_a_discount_named_but_not_fully_met_is_a_condition(calc, zenith):
    r = run(calc, zenith, **care(people=[{"age": 45}], conditions=["online_purchase", "group_employee"]))
    assert "The employee discount (5%, Section 8) also needs: bought without an agent or other intermediary" in r.block
    assert "Online discount 5%" in r.block


def test_an_unsettled_family_discount_shows_both_figures(calc, zenith):
    r = run(calc, zenith, **care(policy_type="individual",
                                 people=[{"age": 31, "relation": "self"}, {"age": 28, "relation": "Brother"}]))
    total = premium("Zenith Care", 2, "31", 1000000) + premium("Zenith Care", 2, "28", 1000000)
    assert "fewer than two insured persons here are in the policy's family" in r.block
    assert f"with the family discount {inr(Decimal(total) * 90 / 100)}; without it {inr(total)}" in r.block


def test_the_floater_discount_skips_the_oldest_and_is_labelled(calc, zenith):
    r = run(calc, zenith, **care(policy_type="family_floater",
                                 people=[{"age": 45, "relation": "self"}, {"age": 42, "relation": "Spouse"},
                                         {"age": 4, "relation": "Son"}]))
    p = [premium("Zenith Care", 2, a, 1000000) for a in ("45", "42", "4")]
    off = Decimal(p[1] + p[2]) / 2
    assert f"Floater discount 50% on every member except the oldest (age 45), Section 15 (as in the premium " \
           f"illustrations): {inr(off)}" in r.block
    assert f"= {inr(sum(p) - off)}" in r.block


def test_two_kinds_of_discount_are_shown_separately_without_a_total(calc, zenith):
    r = run(calc, zenith, **care(policy_type="family_floater", conditions=["online_purchase"],
                                 people=[{"age": 45, "relation": "self"}, {"age": 42, "relation": "Spouse"}]))
    assert "The policy does not state how these discounts combine (Section 8)" in r.block
    assert "Premium after discounts" not in r.block


def test_a_long_term_policy_gets_the_percentage_but_no_total(calc, zenith):
    r = run(calc, zenith, **care(people=[{"age": 31}], tenure_years=2, paid_in_advance=True))
    assert "Long-term discount 7.5% for a 2-year policy paid in advance as a single premium" in r.block
    assert "the policy does not state a 2-year premium, so no 2-year total is computed" in r.block
    r = run(calc, zenith, **care(people=[{"age": 31}], tenure_years=3))
    assert "only if the premium is paid in advance as a single premium (Section 8); the question does not say" in r.block


def test_the_deductible_discount_reads_the_plans_column_by_sum_insured(calc, zenith):
    r = run(calc, zenith, **care(people=[{"age": 31}], sums_insured=[2500000], deductible=40000))
    p = premium("Zenith Care", 2, "31", 2500000)
    assert f"Aggregate deductible ₹40,000: discount 25% (Section 8): {inr(Decimal(p) / 4)}" in r.block
    r = run(calc, zenith, asked="discount", deductible=20000)
    assert r.status == "answer" and "Zenith Basic, deductible ₹20,000: discount 6%" in r.block
    r = run(calc, zenith, asked="discount", deductible=30000, plans=["Zenith Care"], sums_insured=[500000])
    assert "An aggregate deductible of ₹30,000 is not one of the options (₹20,000 and ₹40,000" in r.block


def test_every_discount_is_listed_when_none_is_named(calc, zenith):
    r = run(calc, zenith, asked="discount")
    for line in ["online: 5%, when bought on the insurer's own website or app", "these 4 together: at most 15%",
                 "long-term: 7.5% for 2 years, 10% for 3 years", "NRI: 40%", "floater: 50% on every member except "
                 "the oldest (Section 15, as in the premium illustrations)"]:
        assert line in r.block


# ------------------------------------------------------------------------------------------- 6. compare
def test_a_difference_is_stated_in_words_both_ways(calc, zenith):
    r = run(calc, zenith, **care(tiers=[], compare="difference", people=[{"age": 31}],
                                 places=[{"name": "Delta", "tier_read": 2}, {"name": "Alpha City", "tier_read": 1}]))
    hi, lo = premium("Zenith Care", 1, "31", 1000000), premium("Zenith Care", 2, "31", 1000000)
    assert f"Alpha City (Tier 1) is {inr(hi - lo)} more than Delta (Tier 2)" in r.block
    assert f"Delta (Tier 2) is {inr(hi - lo)} less." in r.block


def test_a_percentage_is_given_from_both_sides(calc, zenith):
    r = run(calc, zenith, **care(compare="percentage", age_range=[30, 34]))
    a, b = premium("Zenith Care", 2, "30", 1000000), premium("Zenith Care", 2, "34", 1000000)
    up = (Decimal(b - a) * 100 / a).quantize(Decimal("0.01"))
    down = (Decimal(b - a) * 100 / b).quantize(Decimal("0.01"))
    assert f"age 34 ({inr(b)}) is {up}% more than age 30 ({inr(a)}); age 30 is {down}% less than age 34" in r.block


def test_a_compared_range_of_ages_prints_only_its_two_ends(calc, zenith):
    r = run(calc, zenith, **care(compare="difference", age_range=[20, 50]))
    a, b = premium("Zenith Care", 2, "20", 1000000), premium("Zenith Care", 2, "50", 1000000)
    assert "Compared: the two ends of the range, ages 20 and 50." in r.block
    assert f"age 50 is {inr(b - a)} more than age 20" in r.block
    assert "row 21" not in r.block and inr(premium("Zenith Care", 2, "35", 1000000)) not in r.block


def test_a_range_of_ages_is_listed_within_the_limit(calc, zenith):
    # the calc2 run: a range over every printed age was listed in full, and the block was too long to grade
    r = run(calc, zenith, **care(compare="lowest", age_range=[0, 60]))
    assert r.status == "ask" and "ages 0 to 60 would give 61 figures, more than 8" in r.ask
    r = run(calc, zenith, **care(age_range=[30, 37]))                      # 8 ages: listed
    assert r.status == "answer" and "Case 8: age 37" in r.block


def test_the_minimum_age_note_says_younger_only_for_a_part_year_age(calc, zenith):
    r = run(calc, zenith, **care(people=[{"age": "0.2", "relation": "Son"}]))          # about 73 days
    assert "Section 1 covers insured persons from 91 days of age; this person is younger than 91 days." in r.block
    r = run(calc, zenith, **care(people=[{"age": 0, "relation": "Son"}]))     # row 0 holds ages over 91 days too
    assert "Section 1 covers insured persons from 91 days of age." in r.block and "younger" not in r.block


def test_lowest_and_highest_name_the_case(calc, zenith):
    r = run(calc, zenith, **care(compare="highest", plans=["Zenith Care", "Zenith Care Plus"], people=[{"age": 31}]))
    assert f"highest is Zenith Care Plus at {inr(premium('Zenith Care Plus', 2, '31', 1000000))}" in r.block


# ----------------------------------------------------------------------------- check-up limits, benefits
def test_check_up_limits_are_listed_by_policy_type_and_band(calc, zenith):
    r = run(calc, zenith, asked="checkup_limit", renewal=False)
    assert "individual policy, Sum Insured ₹10,00,000 or ₹25,00,000: ₹2,400 for each insured person" in r.block
    assert "family floater policy, Sum Insured ₹5,00,000: ₹2,000 for all insured persons together" in r.block
    assert "So it is not paid in the first policy year of a new policy." in r.block


def test_a_benefit_is_shown_for_each_plan_and_a_wrong_premise_corrected(calc, zenith):
    r = run(calc, zenith, asked="benefit", benefit="Travel Cover")
    assert "Travel Cover, Zenith Basic: Not Covered (Annexure Y, Optional item 3)" in r.block
    assert "Travel Cover is not part of any plan: it can be opted for separately" in r.block
    r = run(calc, zenith, asked="benefit", benefit="Cumulative Bonus", plans=["Zenith Care"], benefit_claim=True)
    assert 'Correction: The question takes Cumulative Bonus as covered for Zenith Care, but the Schedule of Benefits ' \
           'says "Not Covered"' in r.block


# --------------------------------------------------------------------------------------- the result block
def test_the_block_states_its_figures_and_the_instruction(calc, zenith):
    r = run(calc, zenith, **care(people=[{"age": 45}], conditions=["online_purchase"]))
    assert r.block.startswith("Calculator result (computed by code from the policy's rules). Explain it in words; do "
                              "not recompute")
    p = Decimal(premium("Zenith Care", 2, "45", 1000000))
    assert {p, p * Decimal("0.05"), p * Decimal("0.95"), Decimal(5)} <= set(r.figures)


def test_the_same_details_give_the_same_block(calc, zenith):
    data = care(policy_type="individual", conditions=["online_purchase"],
                people=[{"age": 45, "relation": "self"}, {"age": 42, "relation": "Spouse"}])
    assert run(calc, zenith, **data).block == run(calc, zenith, **data).block


# ------------------------------------------------------------------------------------- details and tables
@pytest.mark.parametrize("data, message", [
    ({}, "asked: missing"),
    ({"asked": "price"}, "asked: 'price' is not one of"),
    ({"asked": "premium", "plans": ["Zenith Gold"]}, "plans: 'Zenith Gold' is not one of"),
    ({"asked": "premium", "people": [{"age": 30, "relation": "Cousin"}]}, "people[0].relation: 'Cousin' is not 'self'"),
    ({"asked": "premium", "people": [{"age": "thirty"}]}, "people[0].age: 'thirty' is not a number"),
    ({"asked": "premium", "conditions": ["vip"]}, "conditions: 'vip' is not one of"),
    ({"asked": "premium", "age_range": [40, 30]}, "age_range: from is above to"),
    ({"asked": "benefit", "benefit": "Spa"}, "benefit: 'Spa' is not one of"),
    ({"asked": "premium", "renewal": "yes"}, "renewal: must be true, false or null"),
])
def test_details_name_every_problem(zenith, data, message):
    with pytest.raises(DetailsError) as e:
        Details.from_dict(data, zenith)
    assert message in str(e.value)


def test_memory_tables_find_one_cell_or_say_why_not():
    t = MemoryTables({"x": [{"k": 1, "v": 10}, {"k": 1, "v": 11}, {"k": 2, "v": None}]})
    assert t.cell("x", "v", {"k": 2}) is None and t.cell("x", "v", {"k": 3}) is None
    with pytest.raises(TableError):
        t.cell("x", "v", {"k": 1})
    with pytest.raises(TableError):
        t.cell("y", "v", {})
