"""A policy's rule file: the rules that decide which printed figure applies, each tied to the policy's own words.

The rule file is policy data. It quotes the policy, so like the chunk file it is supplied with the policy and is never
committed (docs/adding_a_policy.md). Format (YAML; an invented example is in tests/test_calculator_rules.py):

    format: 1
    policy: <doc_id>                  # the document id in the database
    name: <policy name>
    plans: [<plan name as printed>, ...]
    rules:
      <rule id>:                      # one of RULE_KEYS; a rule the policy does not have is left out
        section: "<section as printed>"
        status: stated | illustrated | not_stated | conflict
        quotes: ["<the policy's own words>", ...]
        decided: "<the decision taken where the policy is not complete>"   # illustrated and not_stated
        conflict: {about: ..., sources: [...]}                             # conflict: two parts that disagree
        <the rule's values: the keys RULE_KEYS names, and any of OPTIONAL_KEYS>

``check_rules`` ties every value to the policy, so that no rule can say what the policy does not:
  * every quote is in the ingested policy text: a chunk, or a printed table's title, caption, footnote or the
    sentence that introduces it (the database's active version);
  * every number and every name in a rule's values is in its quotes; a nested ``quote`` replaces the rule's quotes
    for its part, and the values next to a ``column`` are checked against that column's printed heading instead;
  * every table and column named exists in schema policy_sql, and a conflict's printed cell is printed.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

FORMAT = 1
STATUSES = ("stated", "illustrated", "not_stated", "conflict")

# The rules the calculator knows, with the values each must give.
RULE_KEYS: Dict[str, Tuple[str, ...]] = {
    "tier.by_city": ("tiers", "rest"),                     # premium tier from the city of residence
    "age.entry": ("insured_age", "adult_entry_age", "child_entry_age", "child_with_parent_below",
                  "no_maximum_renewal_age", "child_ceases_at"),
    "age.row": ("table", "column", "renewal_only_mark"),   # the printed age row; the mark of rows for renewal only
    "family.size": ("family", "family_floater", "individual"),
    "si.options": ("by_plan", "same_for_all_insured"),     # Sum Insured options per plan
    "tenure.options": ("years",),
    "premium.rates": ("plans", "table", "columns", "excludes"),   # the plans with printed premiums
    "discount.deductible": ("table", "row", "amounts", "columns", "when"),
    "discount.capped": ("discounts", "combine", "cap"),    # discounts that together have a cap
    "discount.long_term": ("by_tenure", "when"),
    "discount.nri": ("percent", "when"),
    "discount.floater": ("percent", "applies_to", "when"),
    "discount.combination": (),                            # how the discount groups combine
    "checkup.limit": ("table", "row", "columns", "only_on_renewal", "reduces_sum_insured"),
    "deductible.applies": ("individual", "family_floater", "not_for_sections"),
    "deductible.waiver": ("eldest_below_at_purchase", "after_continuous_years", "eldest_below_at_waiver",
                          "once_in_lifetime"),
    "benefit.schedule": ("rows",),                         # a benefit for each plan
}
# Values a rule may also give, where the policy states them.
OPTIONAL_KEYS: Dict[str, Tuple[str, ...]] = {
    "age.entry": ("child_without_parent",),
    "deductible.applies": ("opted_at", "increased_at"),
    "deductible.waiver": ("choices", "subject_to_underwriting", "applies_to_all_insured"),
}
_META = ("section", "status", "quotes", "decided", "note", "conflict")

# The conditions a discount can need (``when``; ``when_renewing``: to keep it on renewal): the question's details the
# calculator can tell them from. The first condition of a discount is the one that names it (being a group employee
# for an employee discount): when a question states it but not the others, the calculator says what else is needed.
CONDITIONS: Dict[str, str] = {
    "online_purchase": "bought on the insurer's own website or app",
    "no_intermediary": "bought without an agent or other intermediary",
    "group_employee": "an insured person is an employee of a group the policy names",
    "other_retail_policy": "an insured person holds another retail policy with the insurer",
    "individual_policy": "the individual policy option",
    "floater_policy": "the family floater option",
    "two_or_more_members": "two or more family members in the same policy",
    "single_premium_in_advance": "the premium for the whole tenure paid in advance",
    "based_abroad_whole_year": "the insured person lives abroad for the whole policy year",
    "opted_for_all_insured": "opted for every insured person",
}
_CODES = {("discount.capped", "combine"): {"add"},
          ("discount.floater", "applies_to"): {"all_but_oldest"},
          ("deductible.applies", "individual"): {"per_person", "shared"},
          ("deductible.applies", "family_floater"): {"per_person", "shared"}}
_CODE_WORDS = set().union(*_CODES.values())
_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")
_FREE_TEXT = {"section", "status", "decided", "note", "about"}   # not checked against the quotes
_CONDITION_KEYS = ("when", "when_renewing")
_NOT_VALUES = _FREE_TEXT | set(_CONDITION_KEYS) | {"quote", "quotes", "table", "column", "row", "columns", "where",
                                                   "conflict"}


class RuleFileError(ValueError):
    """The rule file cannot be used: its format is wrong (``load_rules``)."""


@dataclass(frozen=True)
class Rule:
    id: str
    section: str
    status: str
    quotes: Tuple[str, ...]
    values: Mapping                         # the rule's own keys (RULE_KEYS[id])
    decided: Optional[str] = None
    conflict: Optional[Mapping] = None

    def __getitem__(self, key):
        return self.values[key]


@dataclass(frozen=True)
class Benefit:
    name: str
    group: Optional[str]
    item: Optional[str]
    by_plan: Mapping[str, str]
    quote: str
    opted_separately: bool = False          # not part of any plan: opted for on its own (and paid for)


@dataclass
class RuleFile:
    path: str
    sha256: str
    policy: str
    name: str
    plans: Tuple[str, ...]
    rules: Dict[str, Rule]

    def get(self, rule_id: str) -> Optional[Rule]:
        """The rule, or None when the policy has no such rule."""
        return self.rules.get(rule_id)

    @property
    def benefits(self) -> List[Benefit]:
        rule = self.rules.get("benefit.schedule")
        if rule is None:
            return []
        return [Benefit(r["name"], r.get("group"), r.get("item"), dict(r["by_plan"]), r["quote"],
                        bool(r.get("opted_separately", False))) for r in rule["rows"]]

    def summary(self) -> str:
        counts = [(sum(r.status == s for r in self.rules.values()), s.replace("_", " ")) for s in STATUSES]
        statuses = ", ".join(f"{n} {s}" for n, s in counts if n)
        quotes = sum(1 for _ in _all_quotes(self))
        return (f"{self.policy}: {len(self.rules)} rules ({statuses}), {len(self.benefits)} benefit rows, "
                f"{len(self.plans)} plans, {quotes} quotes; sha256 {self.sha256[:12]}")


# ------------------------------------------------------------------------------------------------------- loading
def load_rules(path) -> RuleFile:
    """Read and check the format of a rule file (the policy's words are checked by ``check_rules``)."""
    import yaml
    raw = Path(path).read_bytes()
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        raise RuleFileError(f"not valid YAML: {e}") from e
    if not isinstance(data, dict):
        raise RuleFileError("the file must be a mapping with format, policy, name, plans and rules")
    if data.get("format") != FORMAT:
        raise RuleFileError(f"format must be {FORMAT}, found {data.get('format')!r}")
    for key in ("policy", "name"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise RuleFileError(f"{key} must be a non-empty string")
    plans = data.get("plans")
    if not isinstance(plans, list) or not plans or not all(isinstance(p, str) and p.strip() for p in plans):
        raise RuleFileError("plans must be a non-empty list of plan names")
    if len(set(plans)) != len(plans):
        raise RuleFileError("plans lists a plan twice")
    extra = set(data) - {"format", "policy", "name", "plans", "rules"}
    if extra:
        raise RuleFileError(f"unknown top-level keys: {sorted(extra)}")
    if not isinstance(data.get("rules"), dict) or not data["rules"]:
        raise RuleFileError("rules must be a mapping of rule id to rule")
    rules = {rid: _rule(rid, body, tuple(plans)) for rid, body in data["rules"].items()}
    return RuleFile(str(path), hashlib.sha256(raw).hexdigest(), data["policy"], data["name"], tuple(plans), rules)


def _rule(rid, body, plans) -> Rule:
    def fail(msg):
        raise RuleFileError(f"rule {rid}: {msg}")

    if rid not in RULE_KEYS:
        fail(f"unknown rule id (known: {', '.join(RULE_KEYS)})")
    if not isinstance(body, dict):
        fail("must be a mapping")
    missing = [k for k in RULE_KEYS[rid] if k not in body]
    if missing:
        fail(f"missing {', '.join(missing)}")
    unknown = set(body) - set(RULE_KEYS[rid]) - set(OPTIONAL_KEYS.get(rid, ())) - set(_META)
    if unknown:
        fail(f"unknown keys {sorted(unknown)}")
    if not isinstance(body.get("section"), str) or not body["section"].strip():
        fail('section must be a string in quotes (e.g. section: "4.10"; unquoted, YAML reads 4.10 as 4.1)')
    status = body.get("status")
    if status not in STATUSES:
        fail(f"status must be one of {', '.join(STATUSES)}")
    quotes = body.get("quotes", [])
    if not isinstance(quotes, list) or not all(isinstance(q, str) and q.strip() for q in quotes):
        fail("quotes must be a list of the policy's sentences")
    if status != "not_stated" and not quotes:
        fail(f"a {status} rule needs the policy's words (quotes)")
    decided = body.get("decided")
    if status in ("illustrated", "not_stated") and not (isinstance(decided, str) and decided.strip()):
        fail(f"a {status} rule needs the decision taken (decided)")
    conflict = body.get("conflict")
    if (status == "conflict") != (conflict is not None):
        fail("status conflict and a conflict entry go together")
    if conflict is not None:
        _conflict(fail, conflict)
    for path, value in _walk(body):
        if path and path[-1] in _CONDITION_KEYS and not (isinstance(value, list) and value
                                                 and all(c in CONDITIONS for c in value)):
            fail(f"{_dotted(path)} must be a list of conditions from: {', '.join(CONDITIONS)}")
        if path and path[-1] in ("table", "column", "row") and not (isinstance(value, str) and _IDENTIFIER.match(value)):
            fail(f"{_dotted(path)} must name a table or column (lower case, digits and _)")
    for (code_rule, key), allowed in _CODES.items():
        if code_rule == rid and body[key] not in allowed:
            fail(f"{key} must be one of {sorted(allowed)}")
    if rid == "benefit.schedule":
        _benefit_rows(fail, body["rows"], plans)
    for path, plan in _plan_names(body):
        if plan not in plans:
            fail(f"{_dotted(path)} names a plan not in plans: {plan!r}")
    values = {k: v for k, v in body.items() if k not in _META}
    return Rule(rid, body["section"], status, tuple(quotes), values, decided, conflict)


def _conflict(fail, c):
    if not isinstance(c, dict) or not isinstance(c.get("about"), str) or not isinstance(c.get("sources"), list):
        fail("conflict needs about (what disagrees) and sources")
    if len(c["sources"]) < 2:
        fail("a conflict needs at least two sources")
    for s in c["sources"]:
        if not isinstance(s, dict) or not isinstance(s.get("section"), str):
            fail("each conflict source needs a section (a string)")
        quoted = isinstance(s.get("quote"), str) and s["quote"].strip()
        printed = all(isinstance(s.get(k), str) for k in ("table", "column")) and isinstance(s.get("where", {}), dict)
        if not (quoted or printed):
            fail("each conflict source needs the policy's words (quote) or a printed cell (table, column, where)")


def _benefit_rows(fail, rows, plans):
    if not isinstance(rows, list) or not rows:
        fail("rows must be a list of benefits")
    names = set()
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("name"), str) or not isinstance(r.get("quote"), str):
            fail("each benefit row needs a name, by_plan and the quote it is read from")
        if r["name"] in names:
            fail(f"benefit {r['name']!r} is listed twice")
        names.add(r["name"])
        by_plan = r.get("by_plan")
        if not isinstance(by_plan, dict) or set(by_plan) != set(plans):
            fail(f"benefit {r['name']!r}: by_plan must give a value for each plan")
        if not all(isinstance(v, str) and v.strip() for v in by_plan.values()):
            fail(f"benefit {r['name']!r}: each value must be the printed text")
        unknown = set(r) - {"name", "group", "item", "by_plan", "quote", "opted_separately"}
        if unknown:
            fail(f"benefit {r['name']!r}: unknown keys {sorted(unknown)}")
        if not isinstance(r.get("opted_separately", False), bool):
            fail(f"benefit {r['name']!r}: opted_separately must be true or false")


def _dotted(path) -> str:
    return ".".join(str(p) for p in path)


def _walk(node, path=()) -> Iterator[Tuple[Tuple, object]]:
    """Every (path, value) in a parsed YAML tree, the mappings and lists themselves included."""
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, path + (i,))


def _plan_names(body) -> Iterator[Tuple[Tuple, str]]:
    for path, value in _walk(body):
        if path and path[-1] == "by_plan" and isinstance(value, dict):
            yield from ((path + (p,), p) for p in value)
        elif path and path[-1] == "plans" and isinstance(value, list):
            yield from ((path, p) for p in value)
        elif len(path) >= 2 and path[-2] == "where" and path[-1] == "plan":
            yield path, value


# ------------------------------------------------------------------------------------------- the policy's words
@dataclass
class PolicySources:
    """What the rules are checked against: the ingested policy text and schema policy_sql."""
    texts: List[str]                                    # chunks, and printed table titles, captions, notes, references
    columns: Dict[str, Dict[str, str]]                  # policy_sql table -> column -> its comment (printed heading)
    count_cells: Callable[[str, str, Mapping], int] = field(default=lambda table, column, where: 0)


_TEXT_SQL = """
SELECT c.text
  FROM rag.active_versions v JOIN rag.chunks c ON c.version_id = v.version_id
 WHERE v.doc_id = %(doc)s
UNION ALL
SELECT x.text
  FROM rag.active_versions v JOIN rag.tables t ON t.version_id = v.version_id,
       LATERAL (SELECT t.title UNION ALL SELECT t.caption
                UNION ALL SELECT CASE jsonb_typeof(n) WHEN 'string' THEN n #>> '{}' ELSE n ->> 'text' END
                            FROM jsonb_array_elements(CASE jsonb_typeof(t.record -> 'notes') WHEN 'array'
                                                      THEN t.record -> 'notes' ELSE '[]' END) n) x(text)
 WHERE v.doc_id = %(doc)s AND x.text IS NOT NULL
UNION ALL
SELECT x.text
  FROM rag.active_versions v JOIN rag.table_refs r ON r.version_id = v.version_id,
       LATERAL (SELECT r.reference_text
                UNION ALL SELECT CASE jsonb_typeof(n) WHEN 'string' THEN n #>> '{}' ELSE n ->> 'text' END
                            FROM jsonb_array_elements(CASE jsonb_typeof(r.record -> 'footnotes') WHEN 'array'
                                                      THEN r.record -> 'footnotes' ELSE '[]' END) n) x(text)
 WHERE v.doc_id = %(doc)s AND x.text IS NOT NULL"""
_COLUMNS_SQL = """
SELECT c.relname, a.attname, coalesce(col_description(a.attrelid, a.attnum), '')
  FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'policy_sql' AND c.relkind IN ('r', 'v', 'm') AND a.attnum > 0 AND NOT a.attisdropped
 ORDER BY c.relname, a.attnum"""


def read_sources(db, doc_id: str) -> PolicySources:
    """The active version's policy text and the policy_sql catalog, from the database (``database.Database``)."""
    texts = [r[0] for r in db.query(_TEXT_SQL, {"doc": doc_id})]
    columns: Dict[str, Dict[str, str]] = {}
    for table, column, comment in db.query(_COLUMNS_SQL):
        columns.setdefault(table, {})[column] = comment

    def count_cells(table, column, where):
        known = columns.get(table, {})
        names = [column, *where]
        if not all(n in known and _IDENTIFIER.match(n) for n in names):
            return 0
        cond = "".join(f' AND "{k}" = %s' for k in where)
        return db.query(f'SELECT count(*) FROM policy_sql."{table}" WHERE "{column}" IS NOT NULL{cond}',
                        tuple(str(v) for v in where.values()))[0][0]

    return PolicySources(texts, columns, count_cells)


_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                         "−": "-", " ": " "})


def norm(text: str) -> str:
    """Text for matching: Unicode compatibility form, plain quotes and dashes, single spaces, lower case."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).translate(_QUOTES)).strip().lower()


def _norm_value(text: str) -> str:
    """Like ``norm``, and "parents- in-law" reads as "parents-in-law" (the printed line breaks at hyphens)."""
    return re.sub(r"\s*-\s*", "-", norm(text))


_NUM = r"\d+(?:,\d+)*(?:\.\d+)?"
_PART = rf"(?:₹\s*|rs\.?\s*)?({_NUM})\s*(k(?![a-z]))?"
_PART_NC = rf"(?:₹\s*|rs\.?\s*)?{_NUM}\s*(?:k(?![a-z]))?"
_RUN = re.compile(rf"{_PART}((?:\s*(?:/|,\s|&|\band\b|\bor\b|\bto\b)\s*{_PART_NC})*)\s*(?:(lakhs?|lacs?|crores?|cr|l)(?![a-z]))?",
                  re.I)
_PART_RE = re.compile(_PART, re.I)
_UNIT = {"l": 100000, "lakh": 100000, "lakhs": 100000, "lac": 100000, "lacs": 100000, "cr": 10 ** 7, "crore": 10 ** 7,
         "crores": 10 ** 7}


def numbers_in(text: str) -> Set[Decimal]:
    """Every number the text states, as printed and in rupees: "5/10/15 Lakhs" gives 5, 10, 15, 500000, 1000000 and
    1500000; "25k" gives 25 and 25000; "10,00,000" gives 1000000; "7.5%" gives 7.5."""
    out: Set[Decimal] = set()
    for m in _RUN.finditer(norm(text)):
        unit = _UNIT.get((m.group(4) or "").lower(), 1)
        parts = [(m.group(1), m.group(2))] + [(p.group(1), p.group(2)) for p in _PART_RE.finditer(m.group(3) or "")]
        for digits, k in parts:
            try:
                n = Decimal(digits.replace(",", ""))
            except InvalidOperation:
                continue
            out.add(n)
            out.add(n * (1000 if k else 1) * unit)
    return out


def _number(value) -> Optional[Decimal]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return Decimal(str(value))


# ---------------------------------------------------------------------------------------------------- checking
def _all_quotes(rules: RuleFile) -> Iterator[Tuple[str, str]]:
    """(rule id, quote) for every quote in the file."""
    for rule in rules.rules.values():
        for q in rule.quotes:
            yield rule.id, q
        for path, value in _walk(dict(rule.values)):
            if path and path[-1] == "quote" and isinstance(value, str):
                yield rule.id, value
            elif path and path[-1] == "quotes" and isinstance(value, list):
                yield from ((rule.id, q) for q in value)
        for s in (rule.conflict or {}).get("sources", []):
            if s.get("quote"):
                yield rule.id, s["quote"]


def check_rules(rules: RuleFile, sources: PolicySources) -> List[str]:
    """Every way the rule file departs from the policy's words, one line each ([] when it does not)."""
    problems: List[str] = []
    texts = [norm(t) for t in sources.texts if t]
    if not texts:
        return [f"no policy text for document {rules.policy!r} in the database's active version"]
    whole = "\n".join(texts)
    for rid, quote in _all_quotes(rules):
        q = norm(quote)
        if len(q.split()) < 3:
            problems.append(f"{rid}: quote too short to identify a sentence: {quote!r}")
        elif not any(q in t for t in texts):
            problems.append(f"{rid}: quote not in the policy text: {_short(quote)}")
    for plan in rules.plans:
        if _norm_value(plan) not in _norm_value(whole):
            problems.append(f"plans: {plan!r} is not in the policy text")
    for rule in rules.rules.values():
        problems += _check_values(rule, sources)
    return problems


def _short(text, n=90):
    return repr(text if len(text) <= n else text[:n] + "...")


class _Evidence:
    """The words a value must be found in, as text and as the numbers they state."""

    def __init__(self, texts: Sequence[str]):
        self.text = _norm_value(" \n ".join(texts))
        self.numbers = set().union(*(numbers_in(t) for t in texts)) if texts else set()

    def has(self, value) -> bool:
        n = _number(value)
        if n is not None:
            return n in self.numbers
        return _norm_value(str(value)) in self.text


def _check_values(rule: Rule, sources: PolicySources) -> List[str]:
    problems: List[str] = []

    def where(path):
        return ".".join([rule.id] + [str(p) for p in path])

    def column_heading(table, column, path) -> Optional[str]:
        if table is None:
            problems.append(f"{where(path)}: a column is named but no table")
            return None
        if column not in sources.columns.get(table, {}):
            problems.append(f"{where(path)}: column {column!r} is not in policy_sql.{table}")
            return None
        return sources.columns[table][column]

    def visit(node, path, evidence: _Evidence, table):
        if isinstance(node, dict):
            if isinstance(node.get("quote"), str):
                evidence = _Evidence([node["quote"]])
            elif isinstance(node.get("quotes"), list) and node["quotes"]:
                evidence = _Evidence(node["quotes"])
            if "table" in node:
                table = node["table"]
                if table not in sources.columns:
                    problems.append(f"{where(path + ('table',))}: no table {table!r} in schema policy_sql")
                    table = None
            if "column" in node and table:
                heading = column_heading(table, node["column"], path + ("column",))
                if heading is not None and path:        # a nested entry: its values are read from the heading
                    evidence = _Evidence([heading])
            if "row" in node and table:
                column_heading(table, node["row"], path + ("row",))
            for key, value in node.items():
                if key == "columns" and isinstance(value, dict):     # value -> column: the value is in its heading
                    for k, col in value.items():
                        heading = column_heading(table, col, path + ("columns", k))
                        if heading is not None and not _Evidence([heading]).has(k):
                            problems.append(f"{where(path + ('columns', k))}: {k} is not in the printed heading of "
                                            f"{col} ({heading!r})")
                elif key == "columns":                                # entries that each name their column
                    visit(value, path + (key,), evidence, table)
                elif key not in _NOT_VALUES:
                    if _number(key) is not None and not evidence.has(key):
                        problems.append(f"{where(path + (key,))}: {key} is not in the quotes")
                    visit(value, path + (key,), evidence, table)
        elif isinstance(node, list):
            for i, value in enumerate(node):
                visit(value, path + (i,), evidence, table)
        elif isinstance(node, str):
            if node not in _CODE_WORDS and not evidence.has(node):
                problems.append(f"{where(path)}: {node!r} is not in the quotes")
        elif _number(node) is not None and not evidence.has(node):
            problems.append(f"{where(path)}: {node} is not in the quotes")

    visit(dict(rule.values), (), _Evidence(list(rule.quotes)), None)
    for i, source in enumerate((rule.conflict or {}).get("sources", [])):
        if "table" in source:
            path = ("conflict", "sources", i)
            if source["table"] not in sources.columns:
                problems.append(f"{where(path)}: no table {source['table']!r} in schema policy_sql")
            elif column_heading(source["table"], source["column"], path) is not None:
                if not sources.count_cells(source["table"], source["column"], source.get("where", {})):
                    problems.append(f"{where(path)}: no printed value in {source['table']}.{source['column']} "
                                    f"where {source.get('where', {})}")
    return problems
