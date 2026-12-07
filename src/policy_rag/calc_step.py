"""The policy calculator in the pipeline (v3.7): it takes the SQL step's place and keeps its exits.

1. The answer model reads the question once (``prompts.CALC_TEMPLATES``): what it asks (a premium, a discount, a
   check-up limit, a benefit of a plan, eligibility, or ``text_only``) and the details it states, each with the
   question's own words. It writes no SQL and no figure. Every question gets this call: the model, not a word
   list, decides whether the calculator is needed.
2. ``DetailsReader`` checks the reading with code, as the SQL step's reading check does (sql_reading.py): the words
   are the question's, a plan or place named is the one the words name, the numbers are the ones the words state
   (digits or number words, lakh and crore, months). A reply that fails is sent back with every problem found, up
   to ``max_retries`` times. Two readings rest on the model's knowledge, which code does not have: a listed place
   read from other words (an old name), and an unlisted place read into Tier 1. These are sent back once with the
   policy's rule; a reply that keeps them is accepted, and a note in the answer states the assumption. A sent-back
   reply ends with both fixes for a problem code is sure of: the QUESTION's own words, or leaving the detail out.
   A tier written as a place ("a Tier 1 city") is read as a stated tier, and only the person asking is "self".
3. The engine (calculator/engine.py) applies the rule file to the printed tables: the result block, or a question
   for the person when a detail is missing (``ask``). Before the person is asked, the reply is sent back once (the
   question may state the detail); a reply that keeps it out is accepted, and the person is asked.
4. In the pipeline the block is the first context passage; it carries its own instruction to explain and not
   recompute, so the answer prompt is unchanged (and cached answers to policy-text questions stay valid). An answer
   with a figure that is in neither the context nor the question is replaced by the block written out plainly
   (``calculator.on_unsupported_figures: block``).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .calculator.details import ASKED, COMPARE, POLICY_TYPES, Details, DetailsError
from .calculator.engine import HEADER, Calculator, Result
from .calculator.rules import CONDITIONS, RuleFile
from .prompts import build_calc_prompt

ACTIONS = ("calculate", "text_only")
STATUSES = ("skipped", "answered", "ask", "text_only", "failed")
# the conditions a question states; the others (policy type, members, paid in advance, ...) code derives
STATED_CONDITIONS = ("online_purchase", "no_intermediary", "group_employee", "other_retail_policy",
                     "based_abroad_whole_year")
LABEL = "[Policy calculator]"
# the end of a reply sent back for a problem code is sure of: it names both fixes, as calc_v1's messages named only one
# ("copy the words exactly") and the model kept a detail the question does not state for three replies
LEAVE_OUT = ("Give only what the QUESTION states: copy its own words for each detail, and leave out any detail it "
             "does not state")
ASK_KEY = "ask"                     # a reply that would ask the person is sent back once (CalcStep.run)


class CalcProblem(ValueError):
    """A reply that cannot be used; the message is shown to the model. ``keys``: readings sent back once (a reply
    that keeps them is accepted)."""

    def __init__(self, message: str, keys: Sequence[str] = ()):
        super().__init__(message)
        self.keys = list(keys)


def parse_reply(reply: str) -> dict:
    """The first JSON object with an "action" in the reply."""
    text = re.sub(r"<think>.*?</think>|</?think>", "", reply or "", flags=re.S)
    decoder = json.JSONDecoder(strict=False)
    for m in re.finditer(r"\{", text):
        try:
            cand, _ = decoder.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(cand, dict) and "action" in cand:
            action = str(cand.get("action") or "").strip().lower()
            if action not in ACTIONS:
                raise CalcProblem(f"unknown action {action!r}: use one of {', '.join(ACTIONS)}")
            cand["action"] = action
            return cand
    raise CalcProblem('the reply is not one JSON object with an "action"')


def calc_card(rules: RuleFile) -> str:
    """What the extraction prompt shows of the policy: the names a reply must use, read from the rule file."""
    lines = [f"Policy: {rules.name}", "Plans: " + "; ".join(rules.plans)]
    tier = rules.get("tier.by_city")
    if tier is not None:
        parts = [f"Tier {t}: {', '.join(places)}" for t, places in tier["tiers"].items()]
        lines.append("Premium tiers by the place where the insured person lives: " + "; ".join(parts)
                     + f"; Tier {tier['rest']}: every other place.")
    size = rules.get("family.size")
    if size is not None:
        lines.append("Relationships: " + "; ".join(["self"] + list(size["individual"]["relationships"])))
    if rules.benefits:
        lines.append("BENEFITS (the Schedule of Benefits): " + "; ".join(b.name for b in rules.benefits))
    lines.append("Conditions: " + "; ".join(f"{c} ({CONDITIONS[c]})" for c in STATED_CONDITIONS))
    return "\n".join(lines)


def _plain(text) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower()))


class DetailsReader:
    """The model's reading of the question, checked by code (module docstring, step 2), as ``Details``."""

    def __init__(self, rules: RuleFile, calculator: Calculator):
        self.rules, self.calculator = rules, calculator
        self.plan_forms = self._plan_forms(rules.plans)
        tier = rules.get("tier.by_city")
        self.tiers = {int(t): list(p) for t, p in tier["tiers"].items()} if tier is not None else {}
        self.tier_numbers = set(self.tiers) | ({int(tier["rest"])} if tier is not None else set())

    @staticmethod
    def _plan_forms(plans: Sequence[str]) -> Dict[str, List[str]]:
        """Each plan's name, and the name without the word every plan name starts with ('Super Secure' for 'Optima
        Super Secure'). A short form inside a longer name ('Secure Global' in 'Secure Global Plus') is kept: the
        word-for-word comparison of ``names_value`` tells them apart."""
        firsts = {p.split()[0] for p in plans if p.split()}
        forms = {p: [p] for p in plans}
        if len(firsts) == 1 and len(plans) > 1:
            for p in plans:
                short = " ".join(p.split()[1:])
                if short:
                    forms[p].append(short)
        return forms

    def read(self, obj: dict, question: str, insisted: Iterable[str] = ()) -> Tuple[Details, List[str]]:
        """``Details`` from a "calculate" reply, and the notes for the answer (readings kept after being sent back).
        Raises ``CalcProblem`` naming every problem found."""
        from .sql_reading import _fuzz, ages_read, amounts_read, names_value, numbers_read
        insisted = set(insisted)
        q = _plain(question)
        hard: List[str] = []
        soft: List[Tuple[str, str]] = []
        notes: List[str] = []
        words_by: Dict[str, List[str]] = {}

        def quoted(w: str) -> bool:
            p = _plain(w)
            return bool(p) and (p in q or _fuzz().partial_ratio(p, q) >= 90.0)

        def words_of(item, what, detail=None) -> Optional[str]:
            w = str(item.get("words") or "").strip()
            if not w:
                hard.append(f'{what}: give the QUESTION\'s own words for it in "words"')
                return None
            if not quoted(w):
                hard.append(f"{what}: the words {w!r} are not in the QUESTION; copy them exactly as written there (for "
                            f"one item of a list that shares its words, only that item's own words), or leave this "
                            f"detail out if the QUESTION does not state it")
                return None
            if detail:
                words_by.setdefault(detail, []).append(w)
            return w

        def entries(name) -> List[dict]:
            v = obj.get(name)
            if v in (None, "", [], {}):
                return []
            if isinstance(v, dict):
                v = [v]
            if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
                hard.append(f'"{name}" must be a list of objects with "value" and "words"')
                return []
            return v

        def single(name) -> Optional[dict]:
            got = entries(name)
            if len(got) > 1:
                hard.append(f'"{name}" takes one object with "value" and "words"')
            return got[0] if got else None

        def numbers_agree(value, w, what, read=numbers_read):
            got = read(w) if w else set()
            if got and value is not None:
                try:
                    v = int(Decimal(str(value)))
                except Exception:
                    hard.append(f"{what}: {value!r} is not a number")
                    return
                if v not in got:
                    hard.append(f"{what}: the words {w!r} state {', '.join(str(g) for g in sorted(got))}, not {value}")

        data: dict = {"asked": obj.get("asked"), "compare": obj.get("compare") or None}
        if data["asked"] not in ASKED:
            hard.append(f'"asked" must be one of {", ".join(ASKED)} (or reply text_only)')
        if data["compare"] is not None and data["compare"] not in COMPARE:
            hard.append(f'"compare" must be one of {", ".join(COMPARE)}, or left out')

        plans = []
        for i, item in enumerate(entries("plans")):
            value, w = item.get("value"), words_of(item, f"plans[{i}]", "plans")
            plans.append(value)
            if w and value in self.plan_forms:
                status, name, close = names_value(w, self.plan_forms)
                k = f"plan-words:{_plain(value)}"
                if (status != "named" or name != value) and k not in insisted:
                    soft.append((k, f"plans[{i}]: the words {w!r} do not clearly name {value}"
                                    + (f" (they read as {name})" if name else
                                       f" (close: {', '.join(close)})" if close else "")
                                    + ". Give the plan the words name; if they do name it, keep it."))
        data["plans"] = plans

        places, tier_phrases = [], []
        for i, item in enumerate(entries("places")):
            value, w = str(item.get("value") or "").strip(), words_of(item, f"places[{i}]")
            tier = item.get("tier")
            if not value:
                hard.append(f'places[{i}]: give the place in "value"')
                continue
            listed = self.calculator._listed_tier(value, self.tiers) if self.tiers else None
            named = re.search(r"\btier (\d+)\b", _plain(value))
            if listed is None and named and int(named.group(1)) in self.tier_numbers:
                # a tier written as a place ("a Tier 1 city"): it is a tier the question states, not a place to look up
                # in the policy's list (which would read it as an unlisted place, in the other tier)
                if w:
                    tier_phrases.append({"value": int(named.group(1)), "words": w})
                continue
            if w and listed is not None:
                forms = {value: [value] + re.findall(r"\((.*?)\)", value) + [re.sub(r"\s*\(.*?\)", "", value)]}
                if names_value(w, forms)[1] != value:
                    k = f"place-words:{_plain(value)}"
                    if k in insisted:
                        notes.append(f"The place was read from {w!r} as {value}, which the policy lists in Tier "
                                     f"{listed}; this assumes the words name that place.")
                    else:
                        soft.append((k, f"places[{i}]: the words {w!r} do not name {value}, a place the policy lists. "
                                        f"Give the place as the question writes it; or, if the words are another name "
                                        f"for {value}, keep it."))
            try:
                tier = int(tier) if tier is not None else None
            except (TypeError, ValueError):
                hard.append(f"places[{i}].tier: {tier!r} is not a tier number")
                tier = None
            places.append({"name": value, "tier_read": tier, "words": w or ""})
        data["places"] = places

        tiers = []
        for i, item in enumerate(entries("tiers")):
            w = words_of(item, f"tiers[{i}]")
            numbers_agree(item.get("value"), w, f"tiers[{i}]")
            tiers.append(item.get("value"))
        tiers += [t["value"] for t in tier_phrases if t["value"] not in tiers]
        data["tiers"] = tiers

        people = []
        for i, item in enumerate(entries("people")):
            age, rel = item.get("age"), item.get("relation")
            w = words_of(item, f"people[{i}]") if (age is not None or rel) else None
            if w and age is not None:
                got, months = ages_read(w)
                try:
                    years = int(Decimal(str(age)))
                except Exception:
                    years = None
                if got and years is not None and years not in got:
                    hard.append(f"people[{i}]: the words {w!r} give age {' or '.join(map(str, sorted(got)))}, not "
                                f"{age}")
            people.append({"age": age, "relation": rel, "words": w or ""})
        selves = sum(1 for p in people if str(p["relation"] or "").strip().lower() == "self")
        if selves > 1:
            hard.append(f'people: {selves} people are "self", but only the person asking is "self". For one person '
                        f'at different ages, give "age_range" instead of one person for each age')
        data["people"] = people

        rng = single("age_range")
        if rng is not None:
            w = words_of(rng, "age_range", "age_range")
            for end in ("from", "to"):
                numbers_agree(rng.get(end), w, f"age_range.{end}")
            data["age_range"] = [rng.get("from"), rng.get("to")]

        sums = []
        for i, item in enumerate(entries("sums_insured")):
            w = words_of(item, f"sums_insured[{i}]", "sums_insured")
            numbers_agree(item.get("value"), w, f"sums_insured[{i}]", read=lambda x: set(amounts_read(x)))
            sums.append(item.get("value"))
        data["sums_insured"] = sums

        ptype = single("policy_type")
        if ptype is not None:
            w = words_of(ptype, "policy_type", "policy_type")
            value = ptype.get("value")
            data["policy_type"] = value
            forms = {"individual": ["individual"], "family_floater": ["family floater", "floater"]}
            if w and value in POLICY_TYPES and names_value(w, forms)[1] != value:
                k = "policy-type-words"
                if k not in insisted:
                    soft.append((k, f"policy_type: the words {w!r} do not name a {value.replace('_', ' ')} policy. "
                                    "Leave it out if the question does not state it; if the words do state it, keep it."))

        for name, read in (("deductible", lambda x: set(amounts_read(x))), ("years_insured", numbers_read),
                           ("eldest_age_at_purchase", numbers_read)):
            item = single(name)
            if item is not None:
                w = words_of(item, name, name)
                numbers_agree(item.get("value"), w, name, read=read)
                data[name] = item.get("value")

        tenure = single("tenure")
        if tenure is not None:
            w = words_of(tenure, "tenure", "tenure_years")
            numbers_agree(tenure.get("years"), w, "tenure.years")
            data["tenure_years"] = tenure.get("years")
            data["paid_in_advance"] = tenure.get("paid_in_advance")

        conditions = []
        for i, item in enumerate(entries("conditions")):
            value = item.get("value")
            w = words_of(item, f"conditions[{i}]", str(value))
            if value not in STATED_CONDITIONS:
                hard.append(f"conditions[{i}]: {value!r} is not one of {', '.join(STATED_CONDITIONS)}")
                continue
            conditions.append(value)
        data["conditions"] = conditions

        for name in ("renewal", "benefit", "benefit_claim", "waiver"):
            item = single(name)
            if item is not None:
                words_of(item, name, name)
                data[name] = item.get("value")

        data["words"] = {k: "; ".join(dict.fromkeys(v)) for k, v in words_by.items()}
        try:
            details = Details.from_dict({k: v for k, v in data.items() if v not in (None, [], "")}, self.rules)
        except DetailsError as e:
            hard.append(str(e))
            details = None
        if hard or soft:
            # every hard problem has two fixes: the QUESTION's own words, or leaving out a detail it does not state
            end = [LEAVE_OUT] if hard else []
            raise CalcProblem("; ".join(hard + [m for _, m in soft]) + "".join(f". {e}" for e in end),
                              keys=[k for k, _ in soft])
        return details, notes


@dataclass
class CalcOutcome:
    """What the calculator did for one question; the pipeline uses it as it uses the SQL step's outcome."""
    question: str
    status: str = "skipped"
    asked: str = ""
    details: dict = field(default_factory=dict)
    result_block: str = ""
    figures: List[str] = field(default_factory=list)
    clarification: str = ""                    # status "ask": the question for the person
    reason: str = ""                           # text_only: the model's reason; failed: the last problem
    attempts: List[dict] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)   # readings kept after being sent back, shown with the answer
    rules_sha256: str = ""
    # the SQL step's fields the pipeline and the run records read (the calculator writes no SQL)
    kinds: List[str] = field(default_factory=list)
    similarity: Optional[float] = None
    sql: str = ""
    tables: List[str] = field(default_factory=list)
    rows: List[tuple] = field(default_factory=list)
    derived: List[dict] = field(default_factory=list)
    linked_text: List[dict] = field(default_factory=list)

    @property
    def answered(self) -> bool:
        return self.status == "answered"

    def block(self) -> str:
        return self.result_block if self.answered else ""

    def passage(self) -> str:
        """The context passage: the result block under its label (it is never shortened: the engine lists at most
        ``calculator.max_listed`` figures)."""
        return f"{LABEL}\n{self.result_block}" if self.answered else ""

    def plain_text(self) -> str:
        """The result written out plainly (no answer model): what replaces an answer whose figures are not in the
        context."""
        if not self.answered:
            return ""
        body = self.result_block.split("\n", 1)[1] if self.result_block.startswith(HEADER) else self.result_block
        return "Computed by code from the policy's rules and printed tables:\n" + body

    def sources_line(self) -> str:
        return "policy calculator (the policy's rules and printed tables)"

    def summary(self) -> dict:
        secs = [a.get("seconds") for a in self.attempts if a.get("seconds") is not None]
        return {"status": self.status, "asked": self.asked, "kinds": self.kinds, "similarity": None, "sql": "",
                "tables": [], "rows": 0, "derived": 0, "clarification": self.clarification, "reason": self.reason,
                "attempts": len(self.attempts), "seconds": round(sum(secs), 2) if secs else None,
                "notes": list(self.notes), "details": self.details, "figures": list(self.figures),
                "listed": "\nListed:" in self.result_block,
                "sent_back": sum(1 for a in self.attempts if a.get("problem")),
                "problems": [a["problem"] for a in self.attempts if a.get("problem")],
                "question_check": [a["problem"] for a in self.attempts if a.get("problem")],
                "rules_sha256": self.rules_sha256,
                # every reply as written, with its thinking (the run files are private): what the model read, and why
                "replies": [{k: a.get(k) for k in ("attempt", "action", "reply", "thinking", "think_tokens",
                                                   "answer_tokens", "thinking_forced", "hit_limit", "seconds",
                                                   "from_cache", "problem")} for a in self.attempts]}

    def to_dict(self) -> dict:
        return {**self.summary(), "question": self.question, "block": self.block(), "attempts": self.attempts}


def _details_record(d: Details) -> dict:
    def plain(v):
        if isinstance(v, Decimal):
            return int(v) if v == v.to_integral_value() else float(v)
        if isinstance(v, (list, tuple)):
            return [plain(x) for x in v]
        if isinstance(v, frozenset):
            return sorted(v)
        if hasattr(v, "__dataclass_fields__"):
            return {k: plain(getattr(v, k)) for k in v.__dataclass_fields__}
        if isinstance(v, dict):
            return {k: plain(x) for k, x in v.items()}
        return v
    return {k: plain(getattr(d, k)) for k in d.__dataclass_fields__ if getattr(d, k) not in (None, (), frozenset(), {},
                                                                                            False, "")}


class CalcStep:
    """Prompt, reply, reading check, engine, retries. ``answerer``: the pipeline's ``generation.Answerer``;
    ``tables``: ``calculator.tables.SqlTables`` over the app login (or ``MemoryTables`` in tests)."""

    def __init__(self, cfg, answerer, rules: RuleFile, tables):
        self.cfg, self.answerer, self.rules, self.tables = cfg, answerer, rules, tables
        self.calculator = Calculator(rules, tables, cfg.max_listed)
        self.reader = DetailsReader(rules, self.calculator)
        self.card_text = calc_card(rules)
        self.on_unsupported_figures = cfg.on_unsupported_figures

    @classmethod
    def from_config(cls, cfg, answerer, db, rules_path, log=print) -> "CalcStep":
        """The step over the rule file at ``rules_path`` and the printed tables in ``db``; with
        ``calculator.check_rules`` the rule file is first checked against the policy's words in the database."""
        from .calculator.rules import check_rules, load_rules, read_sources
        from .calculator.tables import SqlTables
        rules = load_rules(rules_path)
        if cfg.check_rules:
            problems = check_rules(rules, read_sources(db, rules.policy))
            if problems:
                raise ValueError(f"the rule file {rules_path} departs from the policy's words ({len(problems)} "
                                 "problem(s); run policy-rag check-rules): " + "; ".join(problems[:5]))
        log(f"Calculator: {rules.summary()}" + ("; checked against the policy's words" if cfg.check_rules else ""))
        return cls(cfg, answerer, rules, SqlTables(db))

    def run(self, question: str) -> CalcOutcome:
        out = CalcOutcome(question=question, rules_sha256=self.rules.sha256)
        failed: List[Tuple[str, str]] = []
        insisted: Set[str] = set()
        last = ""
        for n in range(1 + self.cfg.max_retries):
            prompt = build_calc_prompt(question, self.card_text, self.cfg.template, failed)
            rec = self.answerer.answer(prompt, label="calc", max_new_tokens=self.cfg.max_new_tokens)
            reply = rec.get("answer") or ""
            att = {"attempt": n + 1, "key": rec.get("key"), "reply": reply, "thinking": rec.get("thinking") or "",
                   "from_cache": rec.get("from_cache"), "think_tokens": rec.get("think_tokens"),
                   "answer_tokens": rec.get("answer_tokens"), "thinking_forced": rec.get("thinking_forced"),
                   "hit_limit": rec.get("hit_limit"), "seconds": rec.get("seconds")}
            out.attempts.append(att)
            try:
                obj = parse_reply(reply)
                att["action"] = obj["action"]
                if obj["action"] == "text_only":
                    out.status, out.reason = "text_only", str(obj.get("reason") or "").strip()
                    return out
                details, notes = self.reader.read(obj, question, insisted)
                att["details"] = _details_record(details)
                result: Result = self.calculator.calculate(details, insisted)
                if result.status == "send_back":
                    raise CalcProblem("; ".join(m for _, m in result.problems), keys=[k for k, _ in result.problems])
                if result.status == "ask" and ASK_KEY not in insisted and n < self.cfg.max_retries:
                    # before asking the person, the reply goes back once: the question may state the missing detail
                    # (in the core-80 calc run the model left out ages the question gave, and the person was asked)
                    raise CalcProblem(f"the calculator would have to ask the person: {result.ask} If the QUESTION "
                                      f"states this, add it with the QUESTION's own words; if it does not, send the "
                                      f"same reply again", keys=[ASK_KEY])
            except CalcProblem as e:
                att["problem"] = str(e)
                insisted.update(e.keys)
                failed.append((reply, str(e)))
                last = str(e)
                continue
            out.asked, out.kinds, out.details = details.asked, [details.asked], att["details"]
            if result.status == "ask":
                out.status, out.clarification = "ask", result.ask
                return out
            out.status, out.result_block = "answered", result.block
            out.figures = [str(f) for f in result.figures]
            out.notes = notes + list(result.notes)
            return out
        out.status, out.reason = "failed", last
        return out
