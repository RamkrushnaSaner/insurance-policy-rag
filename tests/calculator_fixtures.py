"""An invented policy for the calculator's tests (Zenith): its rule file and its printed tables, in memory.

Nothing here is from a real policy. The figures are made so that each rule shows in the result: three plans (two with
printed premiums), two tiers, a 5 lakh conflict for Zenith Care Plus, a cap of 15% that four discounts can exceed,
rows marked * for renewal only, and a benefit opted for separately.
"""
from decimal import Decimal

from policy_rag.calculator.rules import load_rules
from policy_rag.calculator.tables import MemoryTables

RULES = """\
format: 1
policy: zenith
name: Zenith Health (invented)
plans: [Zenith Basic, Zenith Care, Zenith Care Plus]
rules:
  tier.by_city:
    section: "14"
    status: stated
    quotes: ["Tier 1: Alpha City, Beta Town and Gamma Region (GR)."]
    tiers: {1: [Alpha City, Beta Town, Gamma Region (GR)]}
    rest: 2
  age.entry:
    section: "1"
    status: stated
    quotes: ["Adults 18 to 60, children 91 days to 25 years; under 5 only with a parent."]
    insured_age: {from_days: 91, to_years: 60}
    adult_entry_age: {from_years: 18, to_years: 60}
    child_entry_age: {from_days: 91, to_years: 25}
    child_with_parent_below: {years: 5}
    no_maximum_renewal_age: true
    child_ceases_at: {years: 25}
    child_without_parent: {from_years: 5, to_years: 25, basis: Individual}
  age.row:
    section: Annexure-Z
    status: stated
    quotes: ["*Renewal only"]
    table: premium_table
    column: age
    renewal_only_mark: "*"
  family.size:
    section: "1"
    status: stated
    quotes: ["Floater: 2 adults (self, spouse, parents, parents-in-law) and 3 children; individual: 4 and 4."]
    family: [spouse, dependent children, parents, parents-in-law]
    family_floater: {max_adults: 2, max_children: 3, adults_from: [self, spouse, parents, parents-in-law]}
    individual: {max_adults: 4, max_children: 4, relationships: [Spouse, Son, Daughter, Father, Mother, Grandmother,
                                                               Brother]}
  si.options:
    section: "2"
    status: conflict
    quotes: ["5/10 Lakhs for Zenith Basic; 5/10/25 Lakhs for Zenith Care; 10/25 Lakhs for Zenith Care Plus."]
    by_plan:
      Zenith Basic: [500000, 1000000]
      Zenith Care: [500000, 1000000, 2500000]
      Zenith Care Plus: [1000000, 2500000]
    same_for_all_insured: true
    conflict:
      about: "Zenith Care Plus at Rs 5,00,000: Section 2 does not offer it, but the premium table prints it"
      sources:
        - {section: "2", quote: "10/25 Lakhs for Zenith Care Plus"}
        - {section: Annexure-Z, table: premium_table, column: si_500000, where: {plan: Zenith Care Plus}}
  tenure.options:
    section: "2"
    status: stated
    quotes: ["1, 2 or 3 years."]
    years: [1, 2, 3]
  premium.rates:
    section: Annexure-Z
    status: stated
    quotes: ["Premiums (Excl. GST) for Zenith Care and Zenith Care Plus."]
    plans: [Zenith Care, Zenith Care Plus]
    table: premium_table
    columns: {500000: si_500000, 1000000: si_1000000, 2500000: si_2500000}
    excludes: GST
  discount.deductible:
    section: "8"
    status: stated
    quotes: ["Deductible discount if opted for all; 20k/40k."]
    table: deductible_discount_table
    row: deductible_inr
    amounts: [20000, 40000]
    when: [opted_for_all_insured]
    columns:
      - {plans: [Zenith Care, Zenith Care Plus], sum_insured_up_to: 1000000, column: pct_care_upto_10l}
      - {plans: [Zenith Care, Zenith Care Plus], sum_insured_over: 1000000, column: pct_care_over_10l}
      - {plans: [Zenith Basic], column: pct_basic}
  discount.capped:
    section: "8"
    status: stated
    quotes: ["Online 5%, employee 5%, loyalty 2.5%, family 10%; together at most 15%."]
    decided: added
    discounts:
      online: {percent: 5, when: [online_purchase], when_renewing: [no_intermediary]}
      employee: {percent: 5, when: [group_employee, online_purchase, no_intermediary]}
      loyalty: {percent: 2.5, when: [other_retail_policy]}
      family:
        percent: 10
        when: [individual_policy, two_or_more_members]
        family_members: {relationships: [spouse, dependent children, parents, parents-in-law], quote: "Family."}
    combine: add
    cap: 15
  discount.long_term:
    section: "8"
    status: stated
    quotes: ["7.5% for 2 years and 10% for 3 years, paid in advance."]
    by_tenure: {2: 7.5, 3: 10}
    when: [single_premium_in_advance]
  discount.nri:
    section: "8"
    status: stated
    quotes: ["NRI 40%."]
    percent: 40
    when: [based_abroad_whole_year]
  discount.floater:
    section: "15"
    status: illustrated
    quotes: ["Floater discount of 50% on all but the oldest."]
    decided: computed and labelled
    percent: 50
    applies_to: all_but_oldest
    when: [floater_policy]
  discount.combination:
    section: "8"
    status: not_stated
    decided: each group shown separately
  checkup.limit:
    section: "9"
    status: stated
    quotes: ["On renewal; does not reduce the Sum Insured."]
    table: checkup_limit_table
    row: policy_type
    columns: {500000: limit_si_5_lakhs, 1000000: limit_si_10_25_lakhs, 2500000: limit_si_10_25_lakhs}
    only_on_renewal: true
    reduces_sum_insured: false
  deductible.applies:
    section: "4.7"
    status: stated
    quotes: ["Per person; shared in a floater; not for 9."]
    individual: per_person
    family_floater: shared
    not_for_sections: ["9"]
  deductible.waiver:
    section: "4.7.1"
    status: stated
    quotes: ["Eldest under 45 at purchase, after 4 years, eldest under 55; reduce or waive once."]
    eldest_below_at_purchase: 45
    after_continuous_years: 4
    eldest_below_at_waiver: 55
    once_in_lifetime: true
    choices: [reduce, waive]
    subject_to_underwriting: true
  benefit.schedule:
    section: Annexure-Y
    status: stated
    quotes: ["Travel Cover can be opted separately."]
    rows:
      - {name: Ambulance, group: Base, item: "1", quote: "Ambulance",
         by_plan: {Zenith Basic: Covered, Zenith Care: Covered, Zenith Care Plus: Covered (India only)}}
      - {name: Cumulative Bonus, group: Base, item: "2", quote: "Cumulative Bonus",
         by_plan: {Zenith Basic: Covered, Zenith Care: Not Covered, Zenith Care Plus: Not Covered}}
      - {name: Travel Cover, group: Optional, item: "3", quote: "Travel Cover", opted_separately: true,
         by_plan: {Zenith Basic: Not Covered, Zenith Care: Covered, Zenith Care Plus: Covered}}
"""

AGES = [str(a) for a in range(61)] + ["61*", "62*", ">=63*"]
SI = [500000, 1000000, 2500000]


def premium(plan: str, tier: int, age: str, si: int) -> int:
    """An invented premium: older, Tier 1, a bigger Sum Insured and the higher plan each cost more."""
    years = int(age.strip(">=*"))
    return 4000 + 150 * years + (700 if tier == 1 else 0) + (1000 if plan == "Zenith Care Plus" else 0) + si // 500


def tables() -> MemoryTables:
    rows = [{"plan": plan, "tier": tier, "age": age, **{f"si_{si}": premium(plan, tier, age, si) for si in SI}}
            for plan in ("Zenith Care", "Zenith Care Plus") for tier in (1, 2) for age in AGES]
    return MemoryTables({
        "premium_table": rows,
        "checkup_limit_table": [{"policy_type": "individual", "limit_si_5_lakhs": 1200, "limit_si_10_25_lakhs": 2400},
                                {"policy_type": "family_floater", "limit_si_5_lakhs": 2000,
                                 "limit_si_10_25_lakhs": 4000}],
        "deductible_discount_table": [
            {"deductible_inr": 20000, "pct_care_upto_10l": Decimal("20"), "pct_care_over_10l": Decimal("12.5"),
             "pct_basic": Decimal("6")},
            {"deductible_inr": 40000, "pct_care_upto_10l": Decimal("35"), "pct_care_over_10l": Decimal("25"),
             "pct_basic": Decimal("9")}],
    })


def rules(tmp_path):
    path = tmp_path / "zenith_rules.yaml"
    path.write_text(RULES, encoding="utf-8")
    return load_rules(path)
