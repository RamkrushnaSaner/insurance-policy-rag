"""The details of a question the calculator works from: what is asked and the facts the question states.

The model extracts them (v3.7 step 4: one reply, each value with the question's own words); code checks them
(``Details.from_dict`` here for the format, the reading check for the words), and the engine computes from them. A
detail the question does not state is left empty, never guessed: the engine then lists every value or asks.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import FrozenSet, List, Mapping, Optional, Sequence, Tuple

from .rules import CONDITIONS, RuleFile

ASKED = ("premium", "discount", "checkup_limit", "benefit", "eligibility")
COMPARE = ("difference", "percentage", "lowest", "highest", "list")
POLICY_TYPES = ("individual", "family_floater")
SELF = "self"


class DetailsError(ValueError):
    """The details are not usable as they are; the message says why (it goes back to the model)."""


@dataclass(frozen=True)
class Person:
    age: Optional[Decimal] = None       # years; months already turned into years (30 months = 2.5)
    relation: Optional[str] = None      # "self", or a relationship the policy lists (family.size)
    words: str = ""                     # the question's words for this person


@dataclass(frozen=True)
class Place:
    name: str                           # a place the policy lists, or the question's own words for an unlisted one
    tier_read: Optional[int] = None     # the tier the model read for it
    words: str = ""


@dataclass(frozen=True)
class Details:
    asked: str
    compare: Optional[str] = None
    plans: Tuple[str, ...] = ()
    places: Tuple[Place, ...] = ()
    tiers: Tuple[int, ...] = ()                 # tiers the question states ("a Tier 2 city")
    people: Tuple[Person, ...] = ()
    age_range: Optional[Tuple[int, int]] = None
    sums_insured: Tuple[int, ...] = ()
    policy_type: Optional[str] = None
    deductible: Optional[int] = None
    tenure_years: Optional[int] = None
    paid_in_advance: Optional[bool] = None
    conditions: FrozenSet[str] = frozenset()    # CONDITIONS the question states as true
    renewal: Optional[bool] = None              # True: a renewal; False: a new policy; None: not stated
    benefit: Optional[str] = None               # a row of the Schedule of Benefits
    benefit_claim: Optional[bool] = None        # what the question takes for granted: covered (True) or not (False)
    waiver: bool = False                        # the question asks about reducing or waiving the deductible
    years_insured: Optional[int] = None         # continuous policy years so far
    eldest_age_at_purchase: Optional[Decimal] = None
    words: Mapping[str, str] = field(default_factory=dict)   # detail -> the question's words, shown in the block

    @classmethod
    def from_dict(cls, data: Mapping, rules: RuleFile) -> "Details":
        """Details from the model's reply (a JSON object), checked against the rule file's names.

        Raises DetailsError listing every problem, so the model can correct them all in one reply."""
        problems: List[str] = []
        if not isinstance(data, Mapping):
            raise DetailsError("the details must be a JSON object")

        def one_of(key, allowed, value=None):
            value = data.get(key) if value is None else value
            if value is not None and value not in allowed:
                problems.append(f"{key}: {value!r} is not one of {', '.join(map(str, allowed))}")
                return None
            return value

        def number(key, value=None, whole=True) -> Optional[Decimal]:
            value = data.get(key) if value is None else value
            if value is None or value == "":
                return None
            try:
                n = Decimal(str(value).replace(",", ""))
            except InvalidOperation:
                problems.append(f"{key}: {value!r} is not a number")
                return None
            if n < 0 or (whole and n != n.to_integral_value()):
                problems.append(f"{key}: {value!r} must be a {'whole ' if whole else ''}number of 0 or more")
                return None
            return n

        def flag(key) -> Optional[bool]:
            value = data.get(key)
            if value is not None and not isinstance(value, bool):
                problems.append(f"{key}: must be true, false or null")
                return None
            return value

        def items(key) -> Sequence:
            value = data.get(key) or []
            if not isinstance(value, list):
                problems.append(f"{key}: must be a list")
                return []
            return value

        asked = one_of("asked", ASKED)
        if asked is None and "asked" not in data:
            problems.append(f"asked: missing (one of {', '.join(ASKED)})")
        relations = {SELF} | set(_relationships(rules))
        people = []
        for i, p in enumerate(items("people")):
            if not isinstance(p, Mapping):
                problems.append(f"people[{i}]: must be an object with age, relation and words")
                continue
            rel = p.get("relation")
            if rel is not None and rel not in relations:
                problems.append(f"people[{i}].relation: {rel!r} is not 'self' or a relationship the policy lists "
                                f"({', '.join(sorted(relations - {SELF}))})")
                rel = None
            people.append(Person(number(f"people[{i}].age", p.get("age"), whole=False), rel, str(p.get("words") or "")))
        places = []
        for i, p in enumerate(items("places")):
            if not isinstance(p, Mapping) or not str(p.get("name") or "").strip():
                problems.append(f"places[{i}]: must be an object with name, tier_read and words")
                continue
            tier = number(f"places[{i}].tier_read", p.get("tier_read"))
            places.append(Place(str(p["name"]).strip(), int(tier) if tier is not None else None, str(p.get("words") or "")))
        age_range = None
        if data.get("age_range") is not None:
            r = data["age_range"]
            if not (isinstance(r, list) and len(r) == 2):
                problems.append("age_range: must be [from, to]")
            else:
                lo, hi = number("age_range[0]", r[0]), number("age_range[1]", r[1])
                if lo is not None and hi is not None:
                    if lo > hi:
                        problems.append("age_range: from is above to")
                    else:
                        age_range = (int(lo), int(hi))
        plans = tuple(one_of("plans", rules.plans, p) for p in items("plans"))
        benefits = [b.name for b in rules.benefits]
        conditions = []
        for c in items("conditions"):
            if c not in CONDITIONS:
                problems.append(f"conditions: {c!r} is not one of {', '.join(CONDITIONS)}")
            else:
                conditions.append(c)
        sums = tuple(number("sums_insured", s) for s in items("sums_insured"))
        tiers = tuple(number("tiers", t) for t in items("tiers"))
        deductible = number("deductible")
        tenure = number("tenure_years")
        years = number("years_insured")
        details = cls(
            asked=asked or "", compare=one_of("compare", COMPARE), plans=tuple(p for p in plans if p),
            places=tuple(places), tiers=tuple(int(t) for t in tiers if t is not None), people=tuple(people),
            age_range=age_range, sums_insured=tuple(int(s) for s in sums if s is not None),
            policy_type=one_of("policy_type", POLICY_TYPES), deductible=int(deductible) if deductible is not None else None,
            tenure_years=int(tenure) if tenure is not None else None, paid_in_advance=flag("paid_in_advance"),
            conditions=frozenset(conditions), renewal=flag("renewal"), benefit=one_of("benefit", benefits),
            benefit_claim=flag("benefit_claim"), waiver=bool(flag("waiver")),
            years_insured=int(years) if years is not None else None,
            eldest_age_at_purchase=number("eldest_age_at_purchase", whole=False),
            words={k: str(v) for k, v in (data.get("words") or {}).items()} if isinstance(data.get("words"), Mapping)
            else {})
        if problems:
            raise DetailsError("; ".join(problems))
        return details


def _relationships(rules: RuleFile) -> List[str]:
    rule = rules.get("family.size")
    return list(rule["individual"].get("relationships", [])) if rule else []
