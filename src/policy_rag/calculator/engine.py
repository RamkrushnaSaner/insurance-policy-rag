"""The calculator's engine: the question's details in, a finished result block out, with no model call inside.

Seven operations, always in this order, so the same details always give the same result:

1. Resolve by rule: a place to its premium tier, an age to its printed row, a Sum Insured to its printed column, a
   plan to its discount column.
2. Fill or ask: a detail the question does not state takes every value; when the cases fit a readable list
   (``max_listed``) each is labelled, otherwise the person is asked. A premium without the ages is always asked.
3. Look up the printed values (premiums, deductible discounts, check-up limits; benefits from the rule file).
4. Check eligibility: each failed check becomes a stated condition, not a refusal.
5. Apply discounts, each group in its own step with its section; groups are combined only as the rule file's
   decisions say (``discount.combination``).
6. Compare: a difference stated in words, a percentage both ways, the lowest and the highest.
7. Check the question's premise: a stated tier, Sum Insured or benefit that the rules contradict is reported.

The result block states every figure once, labelled, with its source; the answer model explains it and does not
recompute it. A place the rules do not list, read into a tier that lists its places by name, is sent back to the
model once (``Result.problems``); a reply that keeps the reading is accepted with a note.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .details import POLICY_TYPES, SELF, Details, Person
from .rules import CONDITIONS, RuleFile

MAX_LISTED = 8
HEADER = ("Calculator result (computed by code from the policy's rules). Explain it in words; do not recompute, "
          "round or change any figure.")
PLAN_COLUMN, TIER_COLUMN = "plan", "tier"          # the key columns of the printed premium table (migration 003)
ASKED_WORDS = {"premium": "premium", "discount": "discount", "checkup_limit": "preventive health check-up limit",
               "benefit": "benefit for each plan", "eligibility": "eligibility"}
POLICY_WORDS = {"individual": "individual policy", "family_floater": "family floater policy"}
# What the words of the policy's family list mean as relationships ("parents" are a father and a mother).
FAMILY_WORDS = {"spouse": {"spouse", "husband", "wife"}, "dependent-children": {"son", "daughter"},
                "children": {"son", "daughter"}, "parents": {"father", "mother"},
                "parents-in-law": {"father-in-law", "mother-in-law"}, "self": {SELF}}
CHILDREN = FAMILY_WORDS["dependent-children"]
DAYS = Decimal(365)


def key(text) -> str:
    """Words for matching: lower case, single hyphens for spaces and hyphens ('Mother in-law' -> 'mother-in-law')."""
    return re.sub(r"[\s\-]+", "-", str(text).strip().lower())


def plain(text) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower()))


def inr(x) -> str:
    """Rupees with Indian grouping: 1234567 -> '₹12,34,567'; paise only when there are any."""
    q = Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign, n = ("-" if q < 0 else ""), abs(q)
    whole = str(int(n))
    if len(whole) > 3:
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", whole[:-3])
        whole = f"{head},{whole[-3:]}"
    paise = int((n - int(n)) * 100)
    return f"{sign}₹{whole}" + (f".{paise:02d}" if paise else "")


def pct(x) -> str:
    return f"{Decimal(x).normalize():f}%"


_FIGURE = re.compile(r"₹\s?(\d[\d,]*(?:\.\d+)?)|(\d+(?:\.\d+)?)\s?%")


def figures_in(text: str) -> Set[Decimal]:
    """Every rupee amount and percentage a text states (the figures an answer may repeat)."""
    out = set()
    for m in _FIGURE.finditer(text):
        out.add(Decimal((m.group(1) or m.group(2)).replace(",", "")))
    return out


def src(section: str) -> str:
    """Where a rule is printed, in words: '14' -> 'Section 14', 'Annexure-C' -> 'Annexure C'."""
    parts = [x.strip() for x in str(section).split(",")]
    words = [p.replace("-", " ") if not p[:1].isdigit() else f"Section {p}" for p in parts]
    return ", ".join(words)


def _round(x: Decimal) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _join(items: Sequence[str], last="and") -> str:
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}" if items else ""


@dataclass
class Result:
    status: str                                    # "answer", "ask" or "send_back"
    block: str = ""                                # the result block (status answer)
    figures: Tuple[Decimal, ...] = ()              # every figure the block states
    ask: str = ""                                  # what to ask the person (status ask)
    problems: Tuple[Tuple[str, str], ...] = ()     # (key, message) to send back to the model once (status send_back)
    notes: Tuple[str, ...] = ()                    # readings kept after being sent back: shown with the answer


@dataclass
class _Case:
    label: str
    lines: List[str] = field(default_factory=list)
    before: Optional[Decimal] = None               # the total before discounts
    after: Optional[Decimal] = None                # the one final figure, when one is computed
    both: Optional[Tuple[Decimal, Decimal]] = None  # (with, without) the family discount, when not settled


class _Block:
    def __init__(self):
        self.lines: List[str] = []
        self.figures: List[Decimal] = []
        self.corrections: List[str] = []
        self.conflicts: List[str] = []
        self.conditions: List[str] = []
        self.notes: List[str] = []

    def money(self, x) -> str:
        x = _round(Decimal(x))
        self.figures.append(x)
        return inr(x)

    def percent(self, x) -> str:
        self.figures.append(Decimal(x))
        return pct(x)

    def condition(self, text):
        if text not in self.conditions:
            self.conditions.append(text)

    def text(self) -> str:
        out = list(self.lines)
        out += [f"Correction: {c}" for c in self.corrections]
        out += [f"Conflict: {c}" for c in self.conflicts]
        if self.conditions:
            out.append("Conditions:")
            out += [f"  - {c}" for c in self.conditions]
        return "\n".join(out)


@dataclass
class _Axis:
    name: str
    values: list
    filled: bool = False          # the question does not state it: every value is taken


class Calculator:
    """The seven operations over one policy's rule file and its printed tables (``tables.SqlTables`` or
    ``tables.MemoryTables``)."""

    def __init__(self, rules: RuleFile, tables, max_listed: int = MAX_LISTED):
        self.rules, self.tables, self.max_listed = rules, tables, max_listed
        self._rows: Dict[Tuple, List[str]] = {}

    # ------------------------------------------------------------------------------------------------ entry
    def calculate(self, d: Details, insisted: Iterable[str] = ()) -> Result:
        b = _Block()
        b.lines.append(HEADER)
        b.lines.append(f"Asked: {ASKED_WORDS.get(d.asked, d.asked)}" + (f" ({d.compare})" if d.compare else ""))
        self._details_line(d, b)
        tiers, problems = self._tier_axis(d, set(insisted), b)              # operations 1 and 7
        if problems:
            return Result("send_back", problems=tuple(problems))
        handler = {"premium": self._premium, "discount": self._discount, "checkup_limit": self._checkup,
                   "benefit": self._benefit, "eligibility": self._eligibility}.get(d.asked)
        if handler is None:
            raise ValueError(f"not a calculator question: asked {d.asked!r}")
        asked = handler(d, tiers, b)
        if asked:
            return Result("ask", ask=asked)
        text = b.text()
        return Result("answer", block=text, figures=tuple(sorted(figures_in(text))), notes=tuple(b.notes))

    def _details_line(self, d: Details, b: _Block):
        w = d.words
        parts = []

        def said(label, value, words_key):
            words = w.get(words_key)
            parts.append(f"{label} {value}" + (f' ("{words}")' if words else ""))

        for p in d.plans:
            said("plan", p, "plans")
        for p in d.people:
            rel = f"{p.relation}, " if p.relation else ""
            age = f"age {p.age.normalize():f}" if p.age is not None else "age not stated"
            parts.append(f"{rel}{age}" + (f' ("{p.words}")' if p.words else ""))
        if d.age_range:
            said("ages", f"{d.age_range[0]} to {d.age_range[1]}", "age_range")
        for s in d.sums_insured:
            said("Sum Insured", b.money(s), "sums_insured")
        if d.policy_type:
            said("", POLICY_WORDS[d.policy_type], "policy_type")
        if d.deductible is not None:
            said("aggregate deductible", b.money(d.deductible), "deductible")
        if d.tenure_years:
            said("tenure", f"{d.tenure_years} year(s)" + {True: ", paid in advance", False: ", not paid in advance",
                                                          None: ""}[d.paid_in_advance], "tenure_years")
        for c in sorted(d.conditions):
            said("", CONDITIONS[c], c)
        if d.renewal is not None:
            said("", "renewal" if d.renewal else "new policy", "renewal")
        if d.benefit:
            said("benefit", d.benefit, "benefit")
        if parts:
            b.lines.append("Details: " + "; ".join(p.strip() for p in parts))

    # ------------------------------------------------------------------------------- 1, 7: places and tiers
    def _tier_axis(self, d: Details, insisted: Set[str], b: _Block):
        rule = self.rules.get("tier.by_city")
        if rule is None:
            return (_Axis("tier", [(None, t) for t in d.tiers]) if d.tiers else None), []
        tiers = {int(t): list(places) for t, places in rule["tiers"].items()}
        rest, sec = int(rule["rest"]), rule.section
        values, problems = [], []
        for p in d.places:
            listed = self._listed_tier(p.name, tiers)
            if listed is not None:
                tier = listed
                b.lines.append(f"Tier: {p.name} is Tier {tier} ({src(sec)}).")
                other = [t for t in d.tiers if t != listed]
                if other:
                    b.corrections.append(f"The question states Tier {other[0]}, but the policy lists {p.name} in Tier "
                                         f"{listed} ({src(sec)}), so Tier {listed} applies.")
                elif p.tier_read is not None and p.tier_read != listed:
                    # the place's tier as read (from the question, or the reader's own idea): the policy's list decides
                    b.corrections.append(f"{p.name} was read as Tier {p.tier_read}, but the policy lists {p.name} in "
                                         f"Tier {listed} ({src(sec)}), so Tier {listed} applies.")
            else:
                read = p.tier_read
                problem_key = f"unlisted-place:{plain(p.name)}"
                if read is not None and read != rest and read in tiers:
                    if problem_key not in insisted:
                        problems.append((problem_key, (
                            f"{p.name} is not listed in Tier {read}: {src(sec)} lists {_join(tiers[read])}, and "
                            f"every other place is Tier {rest}. Read {p.name} as Tier {rest}; or, if it is another name "
                            f"for a listed place, keep Tier {read} and give that place's name.")))
                        continue
                    tier = read
                    assumed = (f"Tier {read} is used for {p.name}, which the policy does not list by name "
                               f"({src(sec)}); this assumes {p.name} is part of a place it lists.")
                    b.lines.append(f"Tier: {assumed}")
                    b.notes.append(f"Tier {read} premiums were used for {p.name}, which the policy does not list by "
                                   f"name: this assumes {p.name} is part of a place it lists in Tier {read}.")
                else:
                    tier = rest
                    b.lines.append(f"Tier: {p.name} is not one of the places the policy lists in Tier "
                                   f"{_join([str(t) for t in sorted(tiers)], 'or')}, so it is Tier {rest} "
                                   f"({src(sec)}).")
                    other = [t for t in d.tiers if t != rest]
                    if other:
                        b.corrections.append(f"The question states Tier {other[0]}, but the policy does not list "
                                             f"{p.name} in Tier {other[0]} ({src(sec)}), so Tier {rest} applies.")
            values.append((p.name, tier))
        if d.places:
            return _Axis("place", values), problems
        if d.tiers:
            return _Axis("tier", [(None, t) for t in d.tiers]), []
        return _Axis("tier", [(None, t) for t in sorted(set(tiers) | {rest})], filled=True), []

    @staticmethod
    def _listed_tier(name: str, tiers: Dict[int, List[str]]) -> Optional[int]:
        want = plain(name)
        for tier, places in tiers.items():
            for place in places:
                forms = {plain(place), plain(re.sub(r"\(.*?\)", "", place))}
                forms |= {plain(m) for m in re.findall(r"\((.*?)\)", place)}
                if want in forms:
                    return tier
        return None

    # --------------------------------------------------------------------------------------- 2: fill or ask
    def _cases(self, axes: Sequence[_Axis]) -> Optional[List[dict]]:
        """Every combination of the axes' values; None when a detail was filled and the cases are too many."""
        cases = [dict(zip([a.name for a in axes], combo, strict=True)) for combo in itertools.product(*[a.values for a in axes])]
        if any(a.filled for a in axes) and len(cases) > self.max_listed:
            return None
        return cases

    @staticmethod
    def _missing(axes: Sequence[_Axis]) -> List[_Axis]:
        return [a for a in axes if a.filled and len(a.values) > 1]

    def _ask_for(self, axes: Sequence[_Axis], what: str) -> str:
        names = {"plan": "the plan", "tier": "the city of residence (or its premium tier)", "sum insured":
                 "the Sum Insured", "policy type": "whether it is an individual or a family floater policy",
                 "amount": "the aggregate deductible amount"}
        missing = [names.get(a.name, a.name) for a in self._missing(axes)]
        return (f"To give {what}, the policy needs {_join(missing)}: the answer differs for each, and listing every "
                f"combination would give more than {self.max_listed} figures.")

    @staticmethod
    def _label(case: dict, axes: Sequence[_Axis]) -> str:
        shown = {a.name for a in axes if len(a.values) > 1 or a.filled}
        parts = []
        for name, value in case.items():
            if name not in shown:
                continue
            if name == "plan":
                parts.append(value)
            elif name in ("tier", "place"):
                place, tier = value
                parts.append(f"{place} (Tier {tier})" if place else f"Tier {tier}")
            elif name == "sum insured":
                parts.append(f"Sum Insured {inr(value)}")
            elif name == "policy type":
                parts.append(POLICY_WORDS[value])
            elif name == "age":
                parts.append(f"age {value}")
            elif name == "amount":
                parts.append(f"deductible {inr(value)}")
        return ", ".join(parts) or "as stated"

    # ------------------------------------------------------------------------------------------- premiums
    def _premium(self, d: Details, tier_axis: Optional[_Axis], b: _Block) -> Optional[str]:
        rates = self.rules.get("premium.rates")
        if rates is None:
            b.lines.append("The policy prints no premiums.")
            return None
        ends = False
        if d.age_range:
            people = [Person(None, d.people[0].relation if d.people else None)]
            age_axis = _Axis("age", list(range(d.age_range[0], d.age_range[1] + 1)))
            if d.compare in ("difference", "percentage") and len(age_axis.values) > 2:
                # only the two ends are compared (_compare): the rows between them are not needed
                age_axis, ends = _Axis("age", [age_axis.values[0], age_axis.values[-1]]), True
        else:
            if not d.people or any(p.age is None for p in d.people):
                return ("Premiums are printed by age: the age of each person to be insured is needed "
                        f"({_join(rates['plans'])}, Annexure C).")
            people, age_axis = list(d.people), None
        for plan in [p for p in d.plans if p not in rates["plans"]]:
            b.lines.append(f"No premium is printed for {plan}: {src(rates.section)} prints premiums only for "
                           f"{_join(rates['plans'])}.")
        printed = [p for p in d.plans if p in rates["plans"]]
        if d.plans and not printed:
            return None
        plans = _Axis("plan", printed) if printed else _Axis("plan", list(rates["plans"]), filled=True)
        si_values = list(d.sums_insured) or self._si_filled(plans.values, rates)
        sums = _Axis("sum insured", si_values, filled=not d.sums_insured)
        axes = [plans, tier_axis or _Axis("tier", [(None, None)]), sums]
        if len(people) >= 2:
            axes.append(_Axis("policy type", [d.policy_type]) if d.policy_type
                        else _Axis("policy type", list(POLICY_TYPES), filled=True))
        if age_axis:
            axes.append(age_axis)
        cases = self._cases(axes)
        if cases is None:
            return self._ask_for(axes, "a premium")
        if age_axis and len(cases) > self.max_listed:
            # a range of ages is listed within the same limit as any other detail: the block is never shortened
            # later, and a range over every printed age made a block too long for the grader's model (calc2 run)
            return (f"Premiums are printed for each age: ages {d.age_range[0]} to {d.age_range[1]} would give "
                    f"{len(cases)} figures, more than {self.max_listed}; the ages wanted are needed (at most "
                    f"{self.max_listed} figures).")
        self._listed_lines(axes, b)
        if ends:
            b.lines.append(f"Compared: the two ends of the range, ages {age_axis.values[0]} and {age_axis.values[-1]}.")
        outs = []
        for case in cases:
            if not self._si_fits(case, d, rates):
                continue
            ppl = [Person(Decimal(case["age"]), people[0].relation, people[0].words)] if age_axis else people
            outs.append(self._premium_case(d, case, ppl, self._label(case, axes), b))
        self._emit(d, outs, b, single=len(outs) == 1)
        b.condition(f"Premiums are printed excluding {rates['excludes']} ({src(rates.section)}).")
        return None

    def _si_filled(self, plans: Sequence[str], rates) -> List[int]:
        options = self.rules.get("si.options")
        out = []
        for plan in plans:
            for si in (options["by_plan"].get(plan, []) if options else sorted(rates["columns"])):
                if si in rates["columns"] and si not in out:
                    out.append(si)
        return sorted(out)

    def _si_fits(self, case: dict, d: Details, rates) -> bool:
        """A filled Sum Insured is listed only for the plans that offer it."""
        if d.sums_insured:
            return True
        options = self.rules.get("si.options")
        plan = case["plan"]
        return not options or plan not in options["by_plan"] or case["sum insured"] in options["by_plan"][plan]

    def _listed_lines(self, axes: Sequence[_Axis], b: _Block):
        missing = self._missing(axes)
        if missing:
            names = {"plan": "plan", "tier": "tier (city of residence)", "sum insured": "Sum Insured",
                     "policy type": "policy type", "amount": "deductible amount"}
            b.lines.append(f"Listed: the question does not state the {_join([names.get(a.name, a.name) for a in missing])}"
                           ", so every value is shown, each labelled.")

    def _premium_case(self, d: Details, case: dict, people: List[Person], label: str, b: _Block) -> _Case:
        rates = self.rules.get("premium.rates")
        plan, (_, tier), si = case["plan"], case.get("tier") or case.get("place"), case["sum insured"]
        ptype = case.get("policy type")
        out = _Case(label)
        column = rates["columns"].get(si)
        if column is None:
            out.lines.append(f"No premium is printed for a Sum Insured of {b.money(si)}: the printed options are "
                             f"{_join([inr(s) for s in sorted(rates['columns'])])} ({src(rates.section)}).")
            return out
        if tier is None:
            out.lines.append("No tier: the policy prints premiums by tier.")
            return out
        self._si_option(plan, si, column, rates["table"], b)
        age_col = self.rules.get("age.row")["column"] if self.rules.get("age.row") else "age"
        out.lines.append(f"Rows: {src(rates.section)}, {plan}, Tier {tier}, Sum Insured {b.money(si)}")
        values: List[Decimal] = []
        for p in people:
            row, notes = self._age_row(rates["table"], age_col, plan, tier, p, b, column)
            for n in notes:
                b.condition(n)
            value = None if row is None else self.tables.cell(rates["table"], column,
                                                                 {PLAN_COLUMN: plan, TIER_COLUMN: tier, age_col: row})
            who = (f"{p.relation}, " if p.relation and len(people) > 1 else "") + f"age {p.age.normalize():f}"
            if value is None:
                out.lines.append(f"  {who}: no premium printed" + (f" (row {row})" if row else ""))
                return out
            values.append(value)
            out.lines.append(f"  {who} (row {row}): {b.money(value)}")
        total = sum(values, Decimal(0))
        out.before = total
        self._family_checks(d, people, ptype, b)
        steps: List[str] = []
        if len(values) > 1:
            steps.append(f"Total before discounts: {' + '.join(inr(v) for v in values)} = {b.money(total)}")
        groups = []                                            # (name, amount)
        if len(people) >= 2 and ptype == "family_floater":
            g = self._floater(people, values, b, steps)
            if g:
                groups.append(g)
        capped = self._capped(d, people, ptype, total, b, steps)
        if capped:
            groups.append(capped)
        for g in (self._deductible_group(d, plan, si, total, b, steps), self._nri(d, total, b, steps)):
            if g:
                groups.append(g)
        long_term = self._long_term(d, b, steps)
        self._final(out, total, groups, long_term, b, steps)
        if steps:
            out.lines.append("Steps:")
            out.lines += [f"  {i}. {s}" for i, s in enumerate(steps, 1)]
        return out

    def _si_option(self, plan: str, si: int, column: str, table: str, b: _Block):
        options = self.rules.get("si.options")
        if not options or plan not in options["by_plan"] or si in options["by_plan"][plan]:
            return
        conflict = options.conflict or {}
        for s in conflict.get("sources", []):
            if s.get("table") == table and s.get("column") == column and (s.get("where") or {}).get("plan") == plan:
                quoted = [f"{src(x['section'])} says \"{x['quote']}\"" for x in conflict["sources"] if x.get("quote")]
                text = (f"{conflict['about']}. {'; '.join(quoted)}. The premium shown is the one {src(s['section'])} "
                        f"prints; the policy does not say which applies.")
                if text not in b.conflicts:
                    b.conflicts.append(text)
                return
        b.condition(f"A Sum Insured of {inr(si)} is not one of the options for {plan} ({src(options.section)}: "
                    f"{_join([inr(x) for x in options['by_plan'][plan]])}).")

    def _age_labels(self, table: str, age_col: str, plan: str, tier: int) -> List[str]:
        k = (table, plan, tier)
        if k not in self._rows:
            self._rows[k] = [str(v) for v in self.tables.column(table, age_col, {PLAN_COLUMN: plan, TIER_COLUMN: tier})]
        return self._rows[k]

    def _age_row(self, table, age_col, plan, tier, p: Person, b: _Block, column):
        """The printed row for an age, and the conditions it carries."""
        notes: List[str] = []
        age = p.age
        rows = {}
        for label in self._age_labels(table, age_col, plan, tier):
            m = re.match(r"^\s*(>=|≥)?\s*(\d+)\s*(\*?)\s*$", label)
            if m:
                rows[label] = (bool(m.group(1)), int(m.group(2)), bool(m.group(3)))
        years = int(age)
        row = next((lab for lab, (open_, n, _) in rows.items() if not open_ and n == years), None)
        if row is None:
            opens = [(n, lab) for lab, (open_, n, _) in rows.items() if open_ and n <= years]
            row = max(opens)[1] if opens else None
        entry = self.rules.get("age.entry")
        if entry and age * DAYS < Decimal(entry["insured_age"]["from_days"]):
            text = f"{src(entry.section)} covers insured persons from {entry['insured_age']['from_days']} days of age"
            # a part-year age is the person's own age; a whole year (row 0) holds ages both under and over the minimum
            notes.append(text + (f"; this person is younger than {entry['insured_age']['from_days']} days."
                                 if age != int(age) else "."))
        if row is None:
            return None, notes
        mark = self.rules.get("age.row")
        if mark and rows[row][2]:
            limit = entry["adult_entry_age"]["to_years"] if entry else None
            text = (f"Rows marked {mark['renewal_only_mark']} (such as {row}) are printed '{mark.quotes[0].lstrip('*')}'"
                    f" ({src(mark.section)})")
            if limit is not None:
                text += f"; a new policy can be bought up to age {limit} ({src(entry.section)})"
            notes.append(text + ".")
        if age != years:
            # the block states only figures it uses: a row it does not use (the next age's) is not printed
            notes.append(f"Age {age.normalize():f} is counted in completed years (row {row}); the policy does not say "
                         f"how part years count.")
        return row, notes

    # -------------------------------------------------------------------------- 4: eligibility in a premium
    def _family_checks(self, d: Details, people: List[Person], ptype: Optional[str], b: _Block):
        size = self.rules.get("family.size")
        entry = self.rules.get("age.entry")
        for p in people:
            if entry and d.renewal is False and p.age is not None:
                to = Decimal(entry["adult_entry_age"]["to_years"])
                if p.age > to:
                    b.condition(f"A new policy cannot be bought at age {p.age.normalize():f}: the maximum entry age is "
                                f"{to.normalize():f} ({src(entry.section)}); the printed figure applies on renewal.")
        if not size or len(people) < 2 or ptype is None:
            return
        rule = size["family_floater"] if ptype == "family_floater" else size["individual"]
        adults = [p for p in people if not self._is_child(p)]
        children = [p for p in people if self._is_child(p)]
        if len(adults) > rule["max_adults"] or len(children) > rule["max_children"]:
            b.condition(f"A {POLICY_WORDS[ptype]} covers at most {rule['max_adults']} adults and {rule['max_children']}"
                        f" dependent children ({src(size.section)}).")
        if ptype == "family_floater":
            allowed = self._family_set(rule["adults_from"]) | CHILDREN
            outside = [p.relation for p in people if p.relation and key(p.relation) not in allowed]
            if outside:
                b.condition(f"A family floater covers only {_join(list(rule['adults_from']) + ['dependent children'])} "
                            f"({src(size.section)}); {_join(outside)} can be insured on an individual policy.")

    def _is_child(self, p: Person) -> bool:
        """A son or daughter within the dependent-child entry ages (Section 1: up to 25) counts as a child."""
        entry = self.rules.get("age.entry")
        limit = Decimal(entry["child_entry_age"]["to_years"]) if entry else Decimal(25)
        return bool(p.relation) and key(p.relation) in CHILDREN and (p.age is None or p.age <= limit)

    @staticmethod
    def _family_set(words: Iterable[str]) -> Set[str]:
        """The relationships the words of a family list cover ('parents' -> father and mother)."""
        out: Set[str] = set()
        for w in words:
            out |= FAMILY_WORDS.get(key(w), {key(w)})
        return out

    # ----------------------------------------------------------------------------------------- 5: discounts
    def _floater(self, people, values, b: _Block, steps):
        rule = self.rules.get("discount.floater")
        if rule is None:
            return None
        oldest = max(range(len(people)), key=lambda i: people[i].age)
        p = Decimal(rule["percent"])
        amount = sum((values[i] * p / 100 for i in range(len(people)) if i != oldest), Decimal(0))
        label = " (as in the premium illustrations)" if rule.status == "illustrated" else ""
        steps.append(f"Floater discount {b.percent(p)} on every member except the oldest (age "
                     f"{people[oldest].age.normalize():f}), {src(rule.section)}{label}: {b.money(amount)}")
        return ("floater", _round(amount))

    def _conditions_met(self, d: Details, people, ptype) -> Dict[str, Optional[bool]]:
        """Each condition: True (met), False (not met) or None (the question does not say)."""
        stated = set(d.conditions)
        out: Dict[str, Optional[bool]] = {c: (True if c in stated else None) for c in
                                          ("online_purchase", "no_intermediary", "group_employee", "other_retail_policy",
                                           "based_abroad_whole_year")}
        single = len(people) < 2
        out["individual_policy"] = True if (ptype == "individual" or single) else (False if ptype else None)
        out["floater_policy"] = (ptype == "family_floater") if ptype else None
        out["single_premium_in_advance"] = d.paid_in_advance if (d.tenure_years or 1) > 1 else False
        out["opted_for_all_insured"] = True if d.deductible is not None else None
        return out

    def _capped(self, d: Details, people, ptype, total: Decimal, b: _Block, steps):
        rule = self.rules.get("discount.capped")
        if rule is None:
            return None
        met = self._conditions_met(d, people, ptype)
        applied, unsure_family = [], False
        for name, disc in rule["discounts"].items():
            conds = list(disc["when"])
            if name == "family" or "two_or_more_members" in conds:
                state = self._family_state(people, disc, met, ptype)
                if state == "unsettled":
                    unsure_family = True
                    continue
                if state:
                    applied.append((name, Decimal(disc["percent"])))
                continue
            states = [met.get(c) for c in conds]
            if all(s is True for s in states):
                applied.append((name, Decimal(disc["percent"])))
            elif states[0] is True and not any(s is False for s in states):     # its naming condition is stated
                missing = [CONDITIONS[c] for c, s in zip(conds, states, strict=True) if s is None]
                terms = "".join(f"; {t}" for t in self._terms(disc))
                b.condition(f"The {name} discount ({pct(disc['percent'])}, {src(rule.section)}{terms}) also needs: "
                            f"{_join(missing)}; the question does not say, so it is not applied.")
            if name == "online" and met.get("online_purchase") and d.renewal and disc.get("when_renewing"):
                b.condition(f"On renewal the online discount continues only if "
                            f"{_join([CONDITIONS[c] for c in disc['when_renewing']])} ({src(rule.section)}).")
        if not applied and not unsure_family:
            return None
        cap = Decimal(rule["cap"])

        def group(items):
            raw = sum((p for _, p in items), Decimal(0))
            return min(raw, cap), raw

        p, raw = group(applied)
        names = " + ".join(f"{n} {pct(x)}" for n, x in applied)
        if len(applied) == 1:
            names = f"{applied[0][0].capitalize()} discount {pct(applied[0][1])}"
            capnote = ""
        else:
            names = f"Discounts {names} = {pct(raw)}"
            capnote = (f", capped at {b.percent(cap)} (these discounts together may not exceed it)" if raw > cap
                       else f" (these discounts together may not exceed {pct(cap)})")
        if unsure_family:
            fam = Decimal(rule["discounts"]["family"]["percent"])
            pw, raww = group(applied + [("family", fam)])
            size = self.rules.get("family.size")
            listed = rule["discounts"]["family"].get("family_members", {}).get("relationships", [])
            steps.append(f"Family discount {b.percent(fam)} ({src(rule.section)}): fewer than two insured persons here "
                         f"are in the policy's family" + (f" ({src(size.section)}: {_join(listed)})" if size and listed
                                                          else "") +
                         ", and the policy does not say whether other relatives count, so both figures are shown")
            amount_with = _round(total * pw / 100)
            steps.append(f"With it: {' + '.join([f'{n} {pct(x)}' for n, x in applied] + [f'family {pct(fam)}'])} = "
                         f"{b.percent(pw)}{', capped' if raww > cap else ''}: discount {b.money(amount_with)}")
            amount_without = _round(total * p / 100)
            if applied:
                steps.append(f"Without it: {names} = {b.percent(p)}: discount {b.money(amount_without)}")
            return ("capped", (amount_with, amount_without))
        amount = _round(total * p / 100)
        steps.append(f"{names}{capnote}, {src(rule.section)}: {b.money(amount)}")
        return ("capped", amount)

    def _family_state(self, people, disc, met, ptype):
        """Decision 7: True when at least two insured persons are the proposer or in the policy's family list;
        'unsettled' when an individual policy covers two or more people but fewer than two of them are."""
        if len(people) < 2 or met["individual_policy"] is not True:
            return False
        family = self._family_set(disc.get("family_members", {}).get("relationships", [])) | {SELF}
        known = sum(1 for p in people if p.relation and key(p.relation) in family)
        return True if known >= 2 else "unsettled"

    def _deductible_group(self, d: Details, plan, si, total, b: _Block, steps):
        if d.deductible is None:
            return None
        rule = self.rules.get("discount.deductible")
        if rule is None:
            return None
        p = self._deductible_pct(rule, plan, si, d.deductible, b)
        if p is None:
            return None
        if len(d.people) > 1:
            b.condition(f"The deductible discount applies only if the deductible is opted for every insured person "
                        f"({src(rule.section)}).")
        amount = _round(total * p / 100)
        steps.append(f"Aggregate deductible {inr(d.deductible)}: discount {b.percent(p)} ({src(rule.section)}): "
                     f"{b.money(amount)}")
        return ("deductible", amount)

    def _deductible_column(self, rule, plan: str, si: Optional[int]) -> Optional[str]:
        for entry in rule["columns"]:
            if plan not in entry["plans"]:
                continue
            if si is not None and "sum_insured_up_to" in entry and si > entry["sum_insured_up_to"]:
                continue
            if si is not None and "sum_insured_over" in entry and si <= entry["sum_insured_over"]:
                continue
            if si is None and ("sum_insured_up_to" in entry or "sum_insured_over" in entry):
                continue
            return entry["column"]
        return None

    def _deductible_pct(self, rule, plan, si, amount, b: _Block) -> Optional[Decimal]:
        if amount not in rule["amounts"]:
            b.condition(f"An aggregate deductible of {inr(amount)} is not one of the options "
                        f"({_join([inr(a) for a in rule['amounts']])}, {src(rule.section)}), so no discount is "
                        f"printed for it.")
            return None
        column = self._deductible_column(rule, plan, si)
        if column is None:
            b.condition(f"No deductible discount is printed for {plan}" + (f" at {inr(si)}" if si else "") + ".")
            return None
        return self.tables.cell(rule["table"], column, {rule["row"]: amount})

    def _nri(self, d: Details, total, b: _Block, steps):
        rule = self.rules.get("discount.nri")
        if rule is None or "based_abroad_whole_year" not in d.conditions:
            return None
        amount = _round(total * Decimal(rule["percent"]) / 100)
        steps.append(f"NRI discount {b.percent(rule['percent'])} ({src(rule.section)}): {b.money(amount)}")
        return ("nri", amount)

    def _long_term(self, d: Details, b: _Block, steps) -> bool:
        rule = self.rules.get("discount.long_term")
        tenure = d.tenure_years
        if not tenure or tenure <= 1:
            return False
        options = self.rules.get("tenure.options")
        if options and tenure not in options["years"]:
            b.condition(f"The policy is issued for {_join([str(y) for y in options['years']], 'or')} year(s) "
                        f"({src(options.section)}), not {tenure}.")
            return False
        if rule is None or tenure not in rule["by_tenure"]:
            return False
        p = Decimal(rule["by_tenure"][tenure])
        if d.paid_in_advance is True:
            steps.append(f"Long-term discount {b.percent(p)} for a {tenure}-year policy paid in advance as a single "
                         f"premium ({src(rule.section)})")
        else:
            b.condition(f"A {tenure}-year policy gets a {pct(p)} long-term discount only if the premium is paid in "
                        f"advance as a single premium ({src(rule.section)})"
                        + ("; the question does not say." if d.paid_in_advance is None else "; it is not here."))
        b.condition(f"Premiums are printed for one year only; the policy does not state a {tenure}-year premium, so "
                    f"no {tenure}-year total is computed ({src(self.rules.get('premium.rates').section)}).")
        return True

    def _final(self, out: _Case, total, groups, long_term: bool, b: _Block, steps):
        combo = self.rules.get("discount.combination")
        if long_term:
            return
        if not groups:
            out.after = total
            return
        if len(groups) == 1:
            name, amount = groups[0]
            if isinstance(amount, tuple):
                w, wo = total - amount[0], total - amount[1]
                out.both = (w, wo)
                steps.append(f"Premium after discounts: with the family discount {b.money(w)}; without it "
                             f"{b.money(wo)}")
                return
            out.after = total - amount
            steps.append(f"Premium after discounts: {inr(total)} - {inr(amount)} = {b.money(out.after)}")
            return
        sec = f" ({src(combo.section)})" if combo is not None else ""
        steps.append(f"The policy does not state how these discounts combine{sec}, so each is shown on the premium "
                     f"before discounts and no single total is given.")

    # ----------------------------------------------------------------------------------- 6: comparing cases
    def _emit(self, d: Details, outs: List[_Case], b: _Block, single: bool):
        if not outs:
            b.lines.append("No printed premium matches these details.")
            return
        if single:
            b.lines += outs[0].lines
            self._compare(d, outs, b)
            return
        for i, o in enumerate(outs, 1):
            b.lines.append(f"Case {i}: {o.label}")
            b.lines += [f"  {line}" for line in o.lines]
            if o.both:
                b.lines.append(f"  Result: {inr(o.both[0])} with the family discount, {inr(o.both[1])} without it")
            elif o.after is not None:
                b.lines.append(f"  Result: {inr(o.after)}")
        self._compare(d, outs, b)

    def _compare(self, d: Details, outs: List[_Case], b: _Block):
        if len(outs) < 2 or d.compare in (None, "list"):
            return
        if all(o.after is not None for o in outs):
            vals = [(o, o.after) for o in outs]
            what = "premium" if all(o.after == o.before for o in outs) else "premium after discounts"
        elif all(o.before is not None for o in outs):
            vals, what = [(o, o.before) for o in outs], "premium before discounts"
        else:
            b.lines.append("Compared: not every case has a printed figure, so no comparison is computed.")
            return
        if d.compare in ("lowest", "highest"):
            pick = min if d.compare == "lowest" else max
            v = pick(x for _, x in vals)
            who = [o.label for o, x in vals if x == v]
            b.lines.append(f"Compared ({what}): {d.compare} is {_join(who)} at {b.money(v)}.")
            return
        (o1, v1), (o2, v2) = vals[0], vals[-1]
        if len(vals) > 2:
            b.lines.append(f"Compared ({what}): first and last case, {o1.label} and {o2.label}.")
        hi, lo = ((o1, v1), (o2, v2)) if v1 >= v2 else ((o2, v2), (o1, v1))
        diff = hi[1] - lo[1]
        if diff == 0:
            b.lines.append(f"Compared ({what}): {o1.label} and {o2.label} are the same, {b.money(v1)}.")
            return
        if d.compare == "difference":
            b.lines.append(f"Compared ({what}): {hi[0].label} is {b.money(diff)} more than {lo[0].label} "
                           f"({inr(hi[1])} against {inr(lo[1])}); {lo[0].label} is {inr(diff)} less.")
        else:
            up = _round(diff * 100 / lo[1])
            down = _round(diff * 100 / hi[1])
            b.lines.append(f"Compared ({what}): {hi[0].label} ({inr(hi[1])}) is {b.percent(up)} more than "
                           f"{lo[0].label} ({inr(lo[1])}); {lo[0].label} is {b.percent(down)} less than "
                           f"{hi[0].label}. The difference is {b.money(diff)}.")

    # ---------------------------------------------------------------------------------- discounts asked alone
    def _discount(self, d: Details, tier_axis, b: _Block) -> Optional[str]:
        rates = self.rules.get("premium.rates")
        ages_known = d.age_range or (d.people and all(p.age is not None for p in d.people))
        if ages_known and rates and (d.plans or d.sums_insured):
            return self._premium(d, tier_axis, b)
        shown = False
        if d.deductible is not None or "opted_for_all_insured" in d.conditions:
            asked = self._deductible_only(d, b)
            if asked:
                return asked
            shown = True
        met = self._conditions_met(d, list(d.people), d.policy_type)
        rule = self.rules.get("discount.capped")
        stated = [c for c in d.conditions if c != "opted_for_all_insured"]
        if rule and (stated or (len(d.people) >= 2 and d.policy_type == "individual")):
            applied = []
            for name, disc in rule["discounts"].items():
                states = [met.get(c) for c in disc["when"]]
                if name == "family":
                    st = self._family_state(list(d.people), disc, met, d.policy_type)
                    if st is True:
                        applied.append((name, Decimal(disc["percent"])))
                    elif st == "unsettled":
                        b.condition(f"The family discount ({pct(disc['percent'])}) applies if at least two insured "
                                    f"persons are family members (Section 1: spouse, dependent children, parents, "
                                    f"parents-in-law); the question does not settle it.")
                    continue
                if all(s is True for s in states):
                    applied.append((name, Decimal(disc["percent"])))
                elif states[0] is True:
                    missing = [CONDITIONS[c] for c, s in zip(disc["when"], states, strict=True) if s is None]
                    b.condition(f"The {name} discount ({pct(disc['percent'])}) also needs: {_join(missing)}.")
            if len(applied) == 1:
                b.lines.append(f"{applied[0][0].capitalize()} discount: {pct(applied[0][1])} ({src(rule.section)}).")
                shown = True
            elif applied:
                raw = sum((p for _, p in applied), Decimal(0))
                cap = Decimal(rule["cap"])
                b.lines.append(f"Discounts ({src(rule.section)}): {' + '.join(f'{n} {pct(p)}' for n, p in applied)}"
                               f" = {pct(min(raw, cap))}" + (f", capped at {pct(cap)}" if raw > cap else
                                                              f"; these discounts together may not exceed {pct(cap)}"))
                shown = True
        if d.tenure_years and d.tenure_years > 1:
            lt = self.rules.get("discount.long_term")
            if lt and d.tenure_years in lt["by_tenure"]:
                b.lines.append(f"Long-term discount: {b.percent(lt['by_tenure'][d.tenure_years])} for a "
                               f"{d.tenure_years}-year policy, if the premium is paid in advance as a single premium "
                               f"({src(lt.section)}).")
                shown = True
        if "based_abroad_whole_year" in d.conditions and self.rules.get("discount.nri"):
            nri = self.rules.get("discount.nri")
            b.lines.append(f"NRI discount: {b.percent(nri['percent'])} ({src(nri.section)}).")
            shown = True
        if d.policy_type == "family_floater" and self.rules.get("discount.floater"):
            fl = self.rules.get("discount.floater")
            b.lines.append(f"Floater discount: {b.percent(fl['percent'])} on every member except the oldest "
                           f"({src(fl.section)}" + (", as in the premium illustrations)." if fl.status == "illustrated"
                                                       else ")."))
            shown = True
        if not shown:
            self._all_discounts(b)
        combo = self.rules.get("discount.combination")
        if combo is not None and shown:
            b.condition(f"The policy does not state how discounts of different kinds combine ({src(combo.section)}).")
        return None

    def _deductible_only(self, d: Details, b: _Block) -> Optional[str]:
        rule = self.rules.get("discount.deductible")
        if rule is None:
            b.lines.append("The policy prints no deductible discount.")
            return None
        plans = _Axis("plan", list(d.plans)) if d.plans else _Axis("plan", list(self.rules.plans), filled=True)
        amounts = (_Axis("amount", [d.deductible]) if d.deductible is not None
                   else _Axis("amount", list(rule["amounts"]), filled=True))
        si = _Axis("sum insured", list(d.sums_insured)) if d.sums_insured else None
        cases = []
        for plan in plans.values:
            bands = si.values if si else self._bands(rule, plan)
            for s in bands:
                for a in amounts.values:
                    cases.append({"plan": plan, "sum insured": s, "amount": a})
        filled = plans.filled or amounts.filled or si is None
        if filled and len(cases) > self.max_listed:
            axes = [plans, amounts] + ([_Axis("sum insured", [0, 1], filled=True)] if si is None else [])
            return self._ask_for(axes, "the deductible discount")
        self._listed_lines([plans, amounts], b)
        for c in cases:
            label = ", ".join(x for x in (c["plan"], self._band_label(rule, c["plan"], c["sum insured"]),
                                          f"deductible {inr(c['amount'])}") if x)
            p = self._deductible_pct(rule, c["plan"], c["sum insured"] if c["sum insured"] else None, c["amount"], b)
            if p is not None:
                b.lines.append(f"{label}: discount {b.percent(p)} ({src(rule.section)})")
        return None

    @staticmethod
    def _bands(rule, plan) -> List[Optional[int]]:
        out = []
        for e in rule["columns"]:
            if plan in e["plans"]:
                if "sum_insured_up_to" in e:
                    out.append(e["sum_insured_up_to"])
                elif "sum_insured_over" in e:
                    out.append(e["sum_insured_over"] + 1)
                else:
                    out.append(None)
        return out or [None]

    @staticmethod
    def _band_label(rule, plan, si) -> str:
        if si is None:
            return ""
        for e in rule["columns"]:
            if plan in e["plans"] and "sum_insured_up_to" in e and si <= e["sum_insured_up_to"]:
                return f"Sum Insured up to {inr(e['sum_insured_up_to'])}"
            if plan in e["plans"] and "sum_insured_over" in e and si > e["sum_insured_over"]:
                return f"Sum Insured above {inr(e['sum_insured_over'])}"
        return f"Sum Insured {inr(si)}"

    @staticmethod
    def _terms(disc) -> List[str]:
        """A discount's own terms beyond its conditions: the groups it names, a minimum premium."""
        out = []
        if disc.get("groups"):
            out.append(f"groups: {_join(disc['groups'], 'or')}")
        if disc.get("other_premium_above"):
            out.append(f"the other policy's premium above {inr(disc['other_premium_above'])}")
        return out

    def _all_discounts(self, b: _Block):
        b.lines.append("The policy's discounts:")
        rule = self.rules.get("discount.capped")
        if rule:
            for name, disc in rule["discounts"].items():
                b.lines.append(f"  - {name}: {pct(disc['percent'])}, when {_join([CONDITIONS[c] for c in disc['when']])}"
                               f"{''.join(f'; {t}' for t in self._terms(disc))} ({src(rule.section)})")
            b.lines.append(f"  - these {len(rule['discounts'])} together: at most {b.percent(rule['cap'])}")
        lt = self.rules.get("discount.long_term")
        if lt:
            b.lines.append("  - long-term: " + ", ".join(f"{b.percent(p)} for {y} years" for y, p in
                                                         lt["by_tenure"].items()) +
                           f", premium paid in advance as a single premium ({src(lt.section)})")
        nri = self.rules.get("discount.nri")
        if nri:
            b.lines.append(f"  - NRI: {b.percent(nri['percent'])}, when based abroad for the whole policy year "
                           f"({src(nri.section)})")
        ded = self.rules.get("discount.deductible")
        if ded:
            b.lines.append(f"  - aggregate deductible: by amount ({_join([inr(a) for a in ded['amounts']])}) and plan,"
                           f" when opted for every insured person ({src(ded.section)})")
        fl = self.rules.get("discount.floater")
        if fl:
            b.lines.append(f"  - floater: {b.percent(fl['percent'])} on every member except the oldest (Section "
                           f"{fl.section}" + (", as in the premium illustrations)" if fl.status == "illustrated" else ")"))

    # -------------------------------------------------------------------------------- check-up limits
    def _checkup(self, d: Details, tier_axis, b: _Block) -> Optional[str]:
        rule = self.rules.get("checkup.limit")
        if rule is None:
            b.lines.append("The policy prints no check-up limits.")
            return None
        if d.policy_type:
            types = _Axis("policy type", [d.policy_type])
        elif len(d.people) == 1:
            types = _Axis("policy type", ["individual"])
        else:
            types = _Axis("policy type", list(POLICY_TYPES), filled=True)
        columns = rule["columns"]
        if d.sums_insured:
            bands = _Axis("sum insured", list(d.sums_insured))
        else:
            seen, values = set(), []
            for si, col in columns.items():
                if col not in seen:
                    seen.add(col)
                    values.append(si)
            bands = _Axis("sum insured", values, filled=True)
        cases = self._cases([types, bands])
        if cases is None:
            return self._ask_for([types, bands], "the check-up limit")
        self._listed_lines([types, bands], b)
        for c in cases:
            si = c["sum insured"]
            col = columns.get(si)
            same = [s for s, x in columns.items() if x == col]
            band = _join([inr(s) for s in same], "or") if bands.filled else inr(si)
            if col is None:
                b.lines.append(f"{POLICY_WORDS[c['policy type']]}, Sum Insured {inr(si)}: no limit printed for this "
                               f"Sum Insured ({src(rule.section)}).")
                continue
            value = self.tables.cell(rule["table"], col, {rule["row"]: c["policy type"]})
            each = ("for each insured person per policy year" if c["policy type"] == "individual"
                    else "for all insured persons together per policy year")
            b.lines.append(f"{POLICY_WORDS[c['policy type']]}, Sum Insured {band}: {b.money(value)} {each} "
                           f"({src(rule.section)})")
        if rule["only_on_renewal"]:
            b.condition(f"Paid only on each continuous renewal, for a person insured in the previous policy year; not "
                        f"carried forward if unused ({src(rule.section)}).")
            if d.renewal is False:
                b.condition("So it is not paid in the first policy year of a new policy.")
        if rule["reduces_sum_insured"] is False:
            b.condition(f"It does not reduce the Sum Insured ({src(rule.section)}).")
        return None

    # ---------------------------------------------------------------------------------------- benefits
    def _benefit(self, d: Details, tier_axis, b: _Block) -> Optional[str]:
        rows = {x.name: x for x in self.rules.benefits}
        if not d.benefit or d.benefit not in rows:
            return (f"Which benefit? The Schedule of Benefits lists: {_join(list(rows))}." if rows
                    else "The policy has no schedule of benefits.")
        row = rows[d.benefit]
        sec = self.rules.get("benefit.schedule").section
        plans = list(d.plans) or list(self.rules.plans)
        if not d.plans:
            b.lines.append("Listed: the question does not name a plan, so every plan is shown.")
        for plan in plans:
            b.lines.append(f"{row.name}, {plan}: {row.by_plan[plan]} ({src(sec)}" + (f", {row.group} item {row.item})"
                                                                                       if row.item else ")"))
            value = row.by_plan[plan].lower()
            covered = not value.startswith("not ")
            if d.benefit_claim is not None and d.plans and covered != d.benefit_claim:
                b.corrections.append(f"The question takes {row.name} as {'covered' if d.benefit_claim else 'not covered'}"
                                     f" for {plan}, but the Schedule of Benefits says \"{row.by_plan[plan]}\" "
                                     f"({src(sec)}).")
        if row.opted_separately:
            b.condition(f"{row.name} is not part of any plan: it can be opted for separately at the start of the "
                        f"policy or at a renewal ({src(sec)}).")
        return None

    # ------------------------------------------------------------------------------------- eligibility
    def _eligibility(self, d: Details, tier_axis, b: _Block) -> Optional[str]:
        checks: List[str] = []
        entry, size = self.rules.get("age.entry"), self.rules.get("family.size")
        people = list(d.people)
        for p in people:
            if p.age is None or entry is None:
                continue
            who = (p.relation or "the person") + f" (age {p.age.normalize():f})"
            child = self._is_child(p)
            lo_days = entry["child_entry_age" if child else "adult_entry_age"].get("from_days")
            lo_years = entry["child_entry_age" if child else "adult_entry_age"].get("from_years")
            hi = Decimal(entry["child_entry_age" if child else "adult_entry_age"]["to_years"])
            lo = Decimal(lo_days) / DAYS if lo_days else Decimal(lo_years or 0)
            if d.renewal:
                if child and p.age >= Decimal(entry["child_ceases_at"]["years"]):
                    checks.append(f"No: {who} is no longer covered as a dependent child after age "
                                  f"{entry['child_ceases_at']['years']} ({src(entry.section)}).")
                else:
                    checks.append(f"Yes: {who} can renew; there is no maximum age on renewal ({src(entry.section)})."
                                  if entry["no_maximum_renewal_age"] else f"{who}: renewal age not stated.")
                continue
            if lo <= p.age <= hi:
                checks.append(f"Yes: {who} is within the entry ages for {'a dependent child' if child else 'an adult'} "
                              f"({self._entry_words(entry, child)}, {src(entry.section)}).")
            else:
                checks.append(f"No: {who} is outside the entry ages for {'a dependent child' if child else 'an adult'} "
                              f"({self._entry_words(entry, child)}, {src(entry.section)})"
                              + ("; a new policy is not possible, renewal has no maximum age." if p.age > hi and
                                 entry["no_maximum_renewal_age"] else "."))
            if child:
                parent_in = any(q.relation and key(q.relation) in {SELF, "spouse", "father", "mother"} for q in people)
                below = Decimal(entry["child_with_parent_below"]["years"])
                if p.age < below and not parent_in:
                    checks.append(f"Condition: a child under {below.normalize():f} can be insured only if a parent is "
                                  f"insured in the same policy ({src(entry.section)}).")
                alone = entry.values.get("child_without_parent")
                if alone and p.age >= Decimal(alone["from_years"]) and not parent_in:
                    checks.append(f"Yes: a child aged {alone['from_years']} to {alone['to_years']} can be insured "
                                  f"without a parent, on an {alone['basis'].lower()} basis ({src(entry.section)}).")
        if size and people and d.policy_type:
            rule = size[d.policy_type]
            if d.policy_type == "family_floater":
                allowed = self._family_set(rule["adults_from"]) | CHILDREN
                for p in people:
                    if p.relation:
                        ok = key(p.relation) in allowed
                        checks.append(f"{'Yes' if ok else 'No'}: {p.relation} {'can' if ok else 'cannot'} be in a family "
                                      f"floater, which covers {_join(list(rule['adults_from']) + ['dependent children'])}"
                                      f" ({src(size.section)})" + ("." if ok else
                                                                     "; an individual policy can include them."))
            else:
                listed = {key(r) for r in rule["relationships"]} | {SELF}
                for p in people:
                    if p.relation:
                        ok = key(p.relation) in listed
                        checks.append(f"{'Yes' if ok else 'No'}: {p.relation} {'is' if ok else 'is not'} among the "
                                      f"relationships an individual policy can include ({src(size.section)}).")
            adults = [p for p in people if not self._is_child(p)]
            children = [p for p in people if self._is_child(p)]
            ok = len(adults) <= rule["max_adults"] and len(children) <= rule["max_children"]
            checks.append(f"{'Yes' if ok else 'No'}: {len(adults)} adult(s) and {len(children)} child(ren); a "
                          f"{POLICY_WORDS[d.policy_type]} covers at most {rule['max_adults']} adults and "
                          f"{rule['max_children']} dependent children ({src(size.section)}).")
        options = self.rules.get("si.options")
        if options and d.plans and d.sums_insured:
            for plan in d.plans:
                for si in d.sums_insured:
                    ok = si in options["by_plan"].get(plan, [])
                    checks.append(f"{'Yes' if ok else 'No'}: {inr(si)} is {'' if ok else 'not '}a Sum Insured option "
                                  f"for {plan} ({_join([inr(x) for x in options['by_plan'][plan]])}; Section "
                                  f"{options.section}).")
                    rates = self.rules.get("premium.rates")
                    if not ok and rates and rates["columns"].get(si):
                        self._si_option(plan, si, rates["columns"][si], rates["table"], b)
        if d.waiver:
            checks += self._waiver(d)
        if d.tenure_years:
            tenure = self.rules.get("tenure.options")
            if tenure:
                ok = d.tenure_years in tenure["years"]
                checks.append(f"{'Yes' if ok else 'No'}: the policy is issued for "
                              f"{_join([str(y) for y in tenure['years']], 'or')} year(s) ({src(tenure.section)}).")
        if not checks:
            checks = self._eligibility_rules()
        b.lines.append("Checks:")
        b.lines += [f"  - {c}" for c in checks]
        return None

    @staticmethod
    def _entry_words(entry, child: bool) -> str:
        e = entry["child_entry_age" if child else "adult_entry_age"]
        lo = f"{e['from_days']} days" if e.get("from_days") else f"{e.get('from_years')} years"
        return f"{lo} to {e['to_years']} years"

    def _waiver(self, d: Details) -> List[str]:
        rule = self.rules.get("deductible.waiver")
        if rule is None:
            return ["Not stated: the policy has no deductible waiver."]
        sec, out = rule.section, []
        eldest_now = max((p.age for p in d.people if p.age is not None), default=None)
        tests = [
            (d.eldest_age_at_purchase, lambda v: v < rule["eldest_below_at_purchase"],
             f"the eldest insured person was under {rule['eldest_below_at_purchase']} when the policy was bought"),
            (d.years_insured, lambda v: v >= rule["after_continuous_years"],
             f"{rule['after_continuous_years']} continuous policy years are completed"),
            (eldest_now, lambda v: v < rule["eldest_below_at_waiver"],
             f"the eldest insured person is under {rule['eldest_below_at_waiver']} when the option is used"),
        ]
        for value, ok, text in tests:
            if value is None:
                out.append(f"Not stated: {text} ({src(sec)}).")
            else:
                out.append(f"{'Yes' if ok(value) else 'No'}: {text} (here {Decimal(value).normalize():f}; {src(sec)}).")
        extra = ["only once in the lifetime of the policy" if rule["once_in_lifetime"] else "",
                 "at renewal", "subject to underwriting" if rule.values.get("subject_to_underwriting") else "",
                 "for every insured person once chosen" if rule.values.get("applies_to_all_insured") else ""]
        choices = rule.values.get("choices")
        done = [c + ("d" if c.endswith("e") else "ed") for c in choices] if choices else ["waived"]
        out.append(f"All conditions must be met; the deductible can then be {_join(done, 'or')}, "
                   f"{_join([e for e in extra if e])} ({src(sec)}).")
        return out

    def _eligibility_rules(self) -> List[str]:
        out = []
        entry, size = self.rules.get("age.entry"), self.rules.get("family.size")
        if entry:
            out.append(f"Entry ages: adults {self._entry_words(entry, False)}, dependent children "
                       f"{self._entry_words(entry, True)}; no maximum age on renewal ({src(entry.section)}).")
        if size:
            f, i = size["family_floater"], size["individual"]
            out.append(f"A family floater covers up to {f['max_adults']} adults ({_join(f['adults_from'])}) and "
                       f"{f['max_children']} dependent children; an individual policy up to {i['max_adults']} adults "
                       f"and {i['max_children']} children ({src(size.section)}).")
        return out or ["The policy states no eligibility rules the calculator holds."]
