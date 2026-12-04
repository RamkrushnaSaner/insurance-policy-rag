from policy_rag.evaluation.checks import (answer_polarity, cited_sections, declines_at_start, figures, opens_with_hedge,
                                         score_answer, stated_ages, unsupported_figures)
from policy_rag.evaluation.stats import cohen_kappa, holm, mcnemar_exact, mde, wilson
from policy_rag.evaluation.table_checks import get_table_checker
from policy_rag.evaluation.testset import anchor_in, fact_found, norm_text, words


def test_figures_unify_amount_formats():
    assert ("inr", 1_500_000) in figures("Rs. 15 Lakhs")
    assert ("inr", 1_500_000) in figures("₹15,00,000")
    assert ("months", 24) in figures("twenty four months") or ("months", 24) in figures("24 months")
    assert ("pct", 50.0) in figures("up to 50%")


def test_figures_read_amount_abbreviations():
    assert figures("Covered up to 5 L") == {("inr", 500_000)} == figures("Rs. 5 lakh")
    assert figures("25k/50k/ 100K") == {("inr", 25_000), ("inr", 50_000), ("inr", 100_000)}
    assert figures("Rs. 2 Cr") == {("inr", 20_000_000)}
    assert figures("5 litres of lather") == set() and figures("Plan L") == set()
    assert unsupported_figures("Paid up to Rs. 5 lakh.", "[Annexure]\nAir travel: up to 5 L") == []


def test_unsupported_figures():
    ctx = "Expenses in the 30 days before admission; max upto 6000 per year."
    assert unsupported_figures("Paid for 30 days.", ctx) == []
    assert unsupported_figures("Paid for 45 days.", ctx) == ["45 days"]
    assert unsupported_figures("Up to Rs 6,000.", ctx) == []              # bare number in the context counts


def test_ages_given_without_their_unit():
    q = "I'm 35 and my cover is 15 lakh. What do I pay?"
    assert stated_ages("", q) == {35}
    assert unsupported_figures("For a 35-year-old: Rs. 9,000.", "Rs. 9,000", q) == []
    assert unsupported_figures("Valid for 15 years.", "Rs. 9,000", q) == ["15 years"]       # 15 is an amount there
    table = "Premiums\n70: Age of the member (in Years): 70; Premium (Rs.): 41,000\nCover: 30 days"
    assert stated_ages(table) == {70}
    assert unsupported_figures("The 70 year old member pays Rs. 41,000.", table) == []
    assert unsupported_figures("Wait 41 years.", table) == ["41 years"]                   # 41,000 is an amount
    assert unsupported_figures("Wait 70 days.", table) == ["70 days"]                     # only ages, in years


def test_fact_matching_word_forms():
    text = norm_text("It needs pre-authorization, and it is not available for reimbursement. Admissions excluded.")
    assert fact_found(["pre authorized"], text)
    assert fact_found(["not available on reimbursement"], text)
    assert fact_found(["admission"], text) and fact_found(["excludes"], text)
    assert not fact_found(["available on reimbursement basis"], text)                    # every content word needed
    assert not fact_found(["not excluded"], norm_text("It is excluded."))                    # "not" is never dropped
    assert not fact_found(["covered after 24 months"], norm_text("covers it after 24 months"))  # with a number: exact
    assert not fact_found(["65 years"], norm_text("for 6 years"))


def test_fact_matching_rules():
    assert fact_found(["5 years"], norm_text("after 5 years")) and not fact_found(["5 years"], norm_text("65 years"))
    assert fact_found(["30 days"], norm_text("a 30-day period"))
    assert fact_found(["pre-hospitalization"], norm_text("pre- and post-hospitalisation expenses"))
    assert anchor_in(["covered only after 24 months"], words("It is covered only after 24 months of cover."))


def test_refusal_and_polarity():
    assert declines_at_start("Not specified in the provided policy text.")
    assert declines_at_start("The policy does not mention pet cover. It covers people.")
    assert not declines_at_start("Pets are covered. Dogs too. The policy does not mention fish.")
    assert answer_polarity("No, it is not covered.") == "no" and answer_polarity("Covered.") is None
    assert cited_sections("see Sections 3.1 and 4.2") == {"3.1", "4.2"}


def test_hedge_at_the_start():
    assert opens_with_hedge("Not specified in the provided policy text. It is paid for later claims.")
    assert opens_with_hedge("The policy text does not explicitly list this illness. It may be covered.")
    assert opens_with_hedge("It is not possible to confirm whether this illness is covered.")
    assert not opens_with_hedge("The policy does not cover cosmetic surgery (Section 10).")       # an answer
    assert not opens_with_hedge("The policy does not directly pay the hospital for this; claims are reimbursed.")
    assert not opens_with_hedge("No, it is not covered. The text does not explicitly say why.")
    assert not opens_with_hedge("Cosmetic surgery is excluded. The policy does not mention tattoos.")


def test_bold_markers_do_not_hide_a_refusal_or_a_yes_no():
    """Markdown emphasis is not wording (answer keys v1.2): a refusal or hedge in bold still refuses."""
    bold = "The premium for this cover is **not specified** in the provided policy text. The table shows Rs 9,000."
    assert opens_with_hedge(bold) and declines_at_start(bold)
    assert declines_at_start("**Not specified in the provided policy text.**")
    assert answer_polarity("**No**, it is not covered.") == "no"
    item = {"id": "B1", "answerable": True, "question": "What is the premium?", "facts": [["9,000"]], "type": "fact"}
    v = score_answer(item, bold, "Premium (Rs.): 9,000", norm_text("Premium (Rs.): 9,000"))
    assert not v["fully_correct"] and "hedge" in {i["kind"] for i in v["issues"]}
    plain = score_answer(item, "The premium is **Rs 9,000** (Annexure Z).", "Premium (Rs.): 9,000",
                         norm_text("Premium (Rs.): 9,000"))
    assert plain["fully_correct"]                                     # bold figures are still found


ITEM = {"id": "S01", "answerable": True, "question": "What is the waiting period for kidney stones?",
        "facts": [["24 months"]], "type": "fact", "must_not": [r"\b12 months\b"]}


def test_score_answer_verdicts():
    ctx = "[Section 10.1 - Waiting Periods]\nKidney stones are covered after 24 months."
    ok = score_answer(ITEM, "Kidney stones are covered after 24 months (Section 10.1).", ctx, norm_text(ctx))
    assert ok["fully_correct"] and ok["first_stage"] is None
    missing = score_answer(ITEM, "There is a waiting period.", ctx, norm_text(ctx))
    assert not missing["fully_correct"] and missing["first_stage"] == "generation"
    false = score_answer(ITEM, "After 24 months, or 12 months for Section 10.1.", ctx, norm_text(ctx))
    assert "known_false" in false["critical"]
    gap = score_answer(ITEM, "Not specified in the provided policy text.", "", norm_text(ctx), gate_route="no_answer")
    assert gap["first_stage"] == "context" and not gap["fully_correct"]
    hedge = score_answer(ITEM, "The policy does not explicitly say. It may be 24 months.", ctx, norm_text(ctx))
    assert not hedge["fully_correct"] and "hedge" in {i["kind"] for i in hedge["issues"]} and not hedge["critical"]
    partial = dict(ITEM, reference="The policy does not mention it; 24 months for stones.", expect_admit=True)
    assert "hedge" not in {i["kind"] for i in score_answer(partial, "The policy does not mention it. Stones: 24 months.",
                                                           ctx, norm_text(ctx))["issues"]}
    neg = {"id": "N", "answerable": False, "question": "Pets?", "facts": [], "type": "out_of_scope"}
    assert score_answer(neg, "Not specified in the provided policy text.", "", "")["fully_correct"]
    assert "not_declined" in score_answer(neg, "Yes, pets are covered.", "", "")["critical"]


ACCIDENT = r"\b(?:applies|apply|applicable) (?:even )?(?:to|for|in case of) (?:claims (?:arising )?(?:due to|from) )?(?:an )?accidents?"


def test_a_denied_statement_is_not_a_known_false_one():
    item = dict(ITEM, must_not=[ACCIDENT, "not specified in the provided policy text"])
    ctx = "[Section 10.1 - Excl02]\nKidney stones: 24 months. This exclusion shall not be applicable for claims arising due to an Accident."
    kinds = lambda a: {i["kind"] for i in score_answer(item, a, ctx, norm_text(ctx))["issues"]}
    assert "known_false" not in kinds("24 months. The exclusion does not apply to claims arising from an accident.")
    assert "known_false" not in kinds("24 months; it shall not be applicable for claims arising due to an accident.")
    assert "known_false" not in kinds("24 months. It doesn’t apply to claims from an accident.")
    # stated, not denied: still known false
    assert "known_false" in kinds("24 months, and it applies even to claims arising from an accident.")
    assert "known_false" in kinds("24 months. No break is allowed. It applies to claims arising from an accident.")
    assert "known_false" in kinds("It does not apply to day care. But it applies to claims arising from an accident.")
    # the refusal sentence as a known-false statement is not denied by a negation in the sentence before it
    assert "known_false" in kinds("No. Not specified in the provided policy text, but 24 months is usual.")


def test_a_section_named_to_exclude_it_is_not_used():
    item = {"id": "G", "answerable": True, "question": "How do I file a reimbursement claim?", "type": "procedure",
            "facts": [["30 days"]], "off_scope": ["11.2", "11.3"]}
    ctx = ("[Section 11.6 - Reimbursement]\nSubmit the documents within 30 days of discharge.\n\n"
           "[Section 11.2 - Cashless]\nThe network hospital sends the pre-authorization request to the Company.")
    hits = lambda a: [i["issue"] for i in score_answer(item, a, ctx, norm_text(ctx))["issues"] if i["kind"] == "off_scope"]
    assert hits("Submit within 30 days (Section 11.6). This does not include the cashless steps (Section 11.2/11.3).") == []
    assert hits("Submit within 30 days (Section 11.6). The rules of Section 11.2 do not apply here.") == []
    assert hits("Submit within 30 days. For cashless, Section 11.2 asks the hospital for pre-authorization.")
    # copying the other section's text counts, even in a sentence with a negation
    assert hits("Submit within 30 days. The network hospital sends the pre-authorization request to the Company, not you.")


def test_an_amount_in_lakh_matches_its_digits():
    from policy_rag.evaluation.testset import amount_in_digits
    assert amount_in_digits("45 lakh") == ["45,00,000", "4,500,000", "4500000"]
    assert amount_in_digits("1 crore") == ["1,00,00,000", "10,000,000", "10000000"]
    assert amount_in_digits("2.5 lakh") == ["2,50,000", "250,000", "250000"] and amount_in_digits("24 months") == []
    for text in ("is ₹45,00,000 a year", "Rs. 4,500,000", "4500000", "Rs 45,00,000.00", "45 lakhs", "Rs. 45 lakh"):
        assert fact_found(["45 lakh"], norm_text(text)), text
    for text in ("₹4,50,000", "₹1,45,00,000", "45,00,0000", "₹40,00,000"):
        assert not fact_found(["45 lakh"], norm_text(text)), text
    assert fact_found(["1 crore"], norm_text("up to ₹1,00,00,000")) and fact_found(["2.5 lakh"], norm_text("2,50,000"))


def test_the_thinking_keeps_its_words():
    from policy_rag.generation import strip_thinking, thinking_text
    assert thinking_text("<think>\nWeighing Section 3.5.\n</think>") == "Weighing Section 3.5."
    assert thinking_text("<think>\nCut off at the budget") == "Cut off at the budget"
    assert strip_thinking("<think>\nWeighing.\n</think>\n\nThe answer.") == "The answer."     # answers unchanged


def test_optima_secure_table_checker():
    check = get_table_checker("optima_secure")
    res = check("For Optima Secure, a single claim in Year 2 can be paid up to Rs. 25 lakh.", [["secure", "single", 2]], "")
    assert res["correct"] == 1 and not res["wrong"]
    res = check("For Optima Secure, a single claim in Year 2 can be paid up to Rs. 30 lakh.", [["secure", "single", 2]], "")
    assert res["wrong"]
    cells = [["secure", "single", y] for y in (1, 2, 3)]
    bold = ("Single claim limit:\n- Optima Secure: **Rs. 20 lakh** (Year 1), rising to **Rs. 25 lakh** (Year 2) and "
            "**Rs. 30 lakh** (Year 3).")
    res = check(bold, cells, "")
    assert res["correct"] == 3 and not res["wrong"]
    res = check(bold.replace("25 lakh", "35 lakh"), cells, "")
    assert res["wrong"] == ["Optima Secure, single claim, Year 2: answer 35 lakh, policy 25 lakh"]
    options = bold + "\n4. Base Sum Insured:\n- Optima Super Secure offers Rs. 10/15/20/50/100/200 lakhs."
    assert not check(options, cells, "")["wrong"]                  # the plans' options, not the illustration's 10 lakh


def test_statistics():
    lo, hi = wilson(79, 88)
    assert round(lo, 2) == 0.82 and round(hi, 2) == 0.95
    assert mcnemar_exact(0, 6) == 0.03125 and mcnemar_exact(3, 3) == 1.0
    assert holm({"a": 0.01, "b": 0.04}) == {"a": 0.02, "b": 0.04}
    assert cohen_kappa([1, 1, 0, 0], [1, 1, 0, 0]) == 1.0
    assert 0.1 < mde(88) < 0.2
