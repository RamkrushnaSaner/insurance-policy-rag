"""The SQL step's reading check (v3.6): the model states its reading of the question, code verifies it.

Before (``sql_checks.QuestionCheck``, v3.5), code re-read the question on its own with patterns: ages and amounts in
digits, plan names spelled exactly, any listed place anywhere in the question taken as where the person lives, every
amount taken as a Sum Insured. When those patterns misread a question, a correct query was refused.

Now the model's reply carries a ``reading``: for every value the query uses to choose rows or columns, the column,
the value and the exact words of the question it comes from::

    {"column": "plan", "value": "Zenith Care", "words": "zenit car"}          (invented names)
    {"column": "age", "value": "40", "words": "40 yr old"}
    {"column": "si_1000000", "value": 1000000, "words": "ten lac"}

Code checks only that reading, with the tables' own values (nothing written for one question):

1. The words are in the question (a value with no words behind it is a guess).
2. The words mean the value: a name is matched (``rapidfuzz``) against the names the tables list (plans, places,
   policy types), and must match the value clearly better than any other name; numbers are read from digits or
   number words (``text2num``), with lakh and crore as units and months turned into years.
3. The query uses the values read, and every value it uses to choose rows or columns is read from the question;
   a column chosen by an amount or a plan is checked against the amount or plan read (its printed heading).
4. A value the tables do not print (an age row, a Sum Insured column) is reported as not in the tables.

A check blocks a query only on evidence that the reading and the question, or the reading and the query, disagree.
When code cannot read the words (e.g. a number written in another language), it does not refuse: it records the
assumption as a note, and the answer shows it.

Two readings rest on the model's knowledge of places, which code does not have: a place the policy does not list,
read into a tier that lists its places by name ("Tier 1: A, B, C"), and a tier the question states, read although
the question names a place the policy lists in another tier (the place decides). These are sent back once with the
policy's rule (``_soft_problem``); a reply that keeps the same reading is accepted, and a note in the answer states
it. A query that reads the listed place's tier while the question states another is accepted with a note.

The check runs before the query does, so its message is the one the model sees. The values a query compares with a
listed column are also checked against the listed values (``unlisted_values``): a value not listed is named, with
the printed value closest to it (an age written '15*' where the table prints '>=14*' for every age from 14).
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .sql_checks import NotInTables, QuestionCheck, TableFacts, ValueColumn, age_row, amount_words, amounts_in, norm

NAME_FLOOR = 80.0          # rapidfuzz ratio (0-100) a name must reach to count as named by the words
NAME_MARGIN = 8.0          # ... and by how much it must beat every other name (word for word, word_match)
WORD_FLOOR = 70.0          # two words count as the same word when this close (a typo or two)
QUOTE_FLOOR = 90.0         # partial ratio for words copied from the question with a slip ("46-yr-old" for "46 yr old")
NUMBER_SLACK = 1           # a bound may be one off a number read ("after 85": age_from > 85 or age_from >= 86)


def _fuzz():
    try:
        from rapidfuzz import fuzz
    except ImportError as e:                                       # pragma: no cover
        raise ImportError('the reading check needs rapidfuzz: pip install "policy-rag[db]"') from e
    return fuzz


def plain(text) -> str:
    """Lower case letters and digits, one space between words ('Family_Floater' -> 'family floater')."""
    return " ".join(re.findall(r"[a-z0-9]+", norm(str(text).replace("_", " "))))


def digits_for_words(text: str) -> str:
    """Number words as digits ('thirty-three' -> '33', 'ten lakh' -> '10 lakh'); text unchanged without text2num."""
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", (text or "").lower())
    try:
        from text_to_num import alpha2digit
    except ImportError:                                            # pragma: no cover
        return t
    try:
        return alpha2digit(t, "en", threshold=0)
    except Exception:                                              # pragma: no cover - a parser failure is no evidence
        return t


_NUM = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)(\s*-?\s*months?\b)?")


def ages_read(words: str) -> Tuple[Set[int], bool]:
    """Whole years the words state, and whether they were given in months ('30 months' -> {2} ... see below).
    Numbers that are amounts (with lakh, crore, Rs ...) are not ages. A number of months gives both the completed
    years and the nearest year (the policy does not say which), e.g. 30 months -> {2, 3}."""
    t = digits_for_words(words)
    money = {m.span() for m in re.finditer(r"(rs\.?|₹|inr)\s*\d[\d,.]*|\d[\d,.]*\s*(lakhs?|lacs?|crores?|cr\b|k\b|l\b)",
                                           t)}
    out, months = set(), False
    for m in _NUM.finditer(t):
        if any(a <= m.start() < b for a, b in money) or "." in m.group(1):
            continue
        n = int(m.group(1))
        if m.group(2):
            months = True
            out |= {n // 12, int(n / 12 + 0.5)}
        elif n < 150:
            out.add(n)
    return out, months


def amounts_read(words: str) -> List[int]:
    """Rupee amounts the words state, from digits or number words ('ten lakh' -> 1000000)."""
    return amounts_in(digits_for_words(words))


def numbers_read(words: str) -> Set[int]:
    """Whole numbers the words write, in digits or words ('Tier one' -> {1})."""
    return {int(n) for n in re.findall(r"(?<![\d.])\d+(?![\d.])", digits_for_words(words))}


def _best_runs(words: str, names: Dict[str, Sequence[str]]) -> Tuple[List[str], Dict[str, Tuple[float, int, int]]]:
    """For each name, its best score against any run of consecutive words, and that run (first, last + 1)."""
    fuzz = _fuzz()
    toks = plain(words).split()
    out = {}
    for name, forms in names.items():
        best = (0.0, 0, 0)
        for i in range(len(toks)):
            for j in range(i + 1, min(len(toks), i + 6) + 1):
                g = " ".join(toks[i:j])
                for form in forms:
                    sc = fuzz.ratio(g, plain(form)) if plain(form) else 0.0
                    if sc > best[0]:
                        best = (sc, i, j)
        out[name] = best
    return toks, out


def word_match(span: str, form: str) -> float:
    """How well the words of ``span`` and of a name's form match, word for word (0-100): each word of the name is
    paired with at most one word of the span when they are close (``WORD_FLOOR``: a typo or two), and the score is
    the F1 of the two sides. So 'prot avalon' fits 'Port Avalon' better than 'Avalon', and 'zenith care plan' fits
    'Zenith Care' better than 'Zenith Care Global' (invented names). One word written without spaces is compared whole."""
    fuzz = _fuzz()
    a, b = plain(span).split(), plain(form).split()
    if not a or not b:
        return 0.0
    if len(a) == 1 and len(b) > 1:
        return fuzz.ratio(a[0], "".join(b))
    pairs = sorted(((fuzz.ratio(x, y), i, j) for i, x in enumerate(a) for j, y in enumerate(b)), reverse=True)
    used_a, used_b, total = set(), set(), 0.0
    for sc, i, j in pairs:
        if sc < WORD_FLOOR:
            break
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            total += sc
    if not total:
        return 0.0
    recall, precision = total / len(b), total / len(a)
    return 2 * recall * precision / (recall + precision)


def names_value(words: str, names: Dict[str, Sequence[str]]) -> Tuple[str, Optional[str], List[str]]:
    """Which listed name the words name: ('named', name, [name]), ('ambiguous', None, the close names) or ('none',
    None, []). First, each name is matched (rapidfuzz ratio) against every run of consecutive words, so extra words do
    not hurt; the names that reach ``NAME_FLOOR`` are found. Then those names are compared word for word
    (``word_match``) with the whole run they cover together, so a name inside a longer one does not win when the
    words fit the longer one; the best must beat every other by ``NAME_MARGIN``."""
    toks, runs = _best_runs(words, names)
    found = {n: r for n, r in runs.items() if r[0] >= NAME_FLOOR}
    if not found:
        return "none", None, []
    span = " ".join(toks[min(r[1] for r in found.values()):max(r[2] for r in found.values())])
    final = sorted(((max(word_match(span, f) for f in names[n]), n) for n in found), reverse=True)
    top, name = final[0]
    second = final[1][0] if len(final) > 1 else 0.0
    if top - second < NAME_MARGIN:
        return "ambiguous", None, [n for sc, n in final if sc >= top - NAME_MARGIN]
    return "named", name, [name]


def _soft_problem(message: str, key: str):
    """A ``SqlProblem`` sent back once: ``key`` names the reading it questions, so a reply that keeps it is accepted."""
    from .sql_step import SqlProblem
    e = SqlProblem(message)
    e.key = key
    return e


def parse_reading(raw) -> List[dict]:
    """The reading as a list of {column, value, words}; anything else is a reply the model must correct."""
    from .sql_step import SqlProblem
    if raw in (None, "", []):
        return []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise SqlProblem('"reading" must be a list of {"column", "value", "words"}')
    out = []
    for item in raw:
        if not isinstance(item, dict) or not str(item.get("column") or "").strip() or not str(item.get("words") or "").strip():
            raise SqlProblem('each "reading" entry needs "column", "value" and "words" (the question\'s own words)')
        out.append({"column": str(item["column"]).strip(), "value": item.get("value"), "words": str(item["words"]).strip()})
    return out


class ReadingCheck(QuestionCheck):
    """Checks the model's reading against the question and the query (module docstring). Uses the table facts of
    ``QuestionCheck`` (listed values, printed age rows, column headings, the places of each tier)."""

    def __init__(self, card, db=None):
        super().__init__(card, db)
        # every column of every table (a reading may give words for a column of a table the query does not read:
        # the plan, or the Sum Insured, of a deductible discount) and the values each listed column holds
        self.columns: Dict[str, Dict[str, Optional[list]]] = {
            name: {c["name"]: c.get("values") for c in t["columns"]} for name, t in card.tables.items()}
        self.sum_insured_columns = {c for f in self.tables.values() for c, v in f.values.items() if v.by_amount}

    def check_reading(self, question: str, checked, reading: Sequence[dict], insisted: Iterable[str] = ()) -> List[str]:
        """Notes for the answer (assumptions code could not check). Raises SqlProblem when the reading disagrees with
        the question or the query, NotInTables when it asks for a value the tables do not print. ``insisted``: the
        keys of readings already sent back once in this run (``_soft_problem``); kept again, they become notes."""
        from .sql_step import SqlProblem
        try:
            return self._check(question, checked, reading, set(insisted))
        except SqlProblem as e:
            # values the message does not already correct (with the printed value it names)
            more = [text for text, closest in self._unlisted(checked)
                    if not closest or not all(f"'{c}'" in str(e) for c in closest)]
            if more:
                e.args = (f"{str(e).rstrip('.')}. Also, " + "; ".join(more),)
            raise

    def _check(self, question: str, checked, reading: Sequence[dict], insisted: Set[str]) -> List[str]:
        from .sql_step import SqlProblem
        notes: List[str] = []
        q_plain = plain(question)
        tables = [self.tables[t] for t in checked.tables if t in self.tables]
        known = {c for cols in self.columns.values() for c in cols} | {"tier", "tier_cities"}
        by_col: Dict[str, List[dict]] = {}
        for item in reading:
            col = item["column"]
            if col not in known:
                raise SqlProblem(f"the reading names the column {col!r}, which no table has: give the column of the "
                                 "tables the value is used for")
            if not self._quoted(item["words"], q_plain):
                raise SqlProblem(f"the reading gives the words {item['words']!r} for {col}, but the question does not "
                                 "write them: copy the question's own words (spelling as written); if the question "
                                 f"does not state the {col.replace('_', ' ')}, do not choose it: read every value it "
                                 "could have, or reply ask")
            by_col.setdefault("age" if col in ("age_from", "age_to") else
                              "tier" if col == "tier_cities" else col, []).append(item)
        soft: List[Tuple[str, str, str]] = []                  # (key, message, note): sent back once, then a note
        for f in tables:
            notes += self._plans_and_choices(f, checked, by_col)
            notes += self._ages(f, checked, by_col)
            notes += self._tiers_read(f, checked, by_col, question, soft)
            self._row_amounts(f, checked, by_col)
            notes += self._value_columns_read(f, checked, by_col)
        for key, message, note in soft:
            if key not in insisted:
                raise _soft_problem(message, key)
            notes.append(note)
        return list(dict.fromkeys(notes))

    # ------------------------------------------------------------------ values a query compares with listed columns
    def unlisted_values(self, checked) -> str:
        """The values the query compares (= or IN) with a column whose values the tables list, that it does not list:
        each with the printed value closest to it ('' when every value is listed). Shown with a refused query, so the
        model can correct the value; nothing is chosen for it."""
        return "; ".join(text for text, _ in self._unlisted(checked))

    def _unlisted(self, checked) -> List[Tuple[str, List[str]]]:
        fuzz = _fuzz()
        out: List[Tuple[str, List[str]]] = []
        for t in checked.tables:
            for col, values in self.columns.get(t, {}).items():
                if not values:
                    continue
                listed = [str(v) for v in values]
                for op, v in checked.filters.get(col, []):
                    if op != "=" or str(v) in listed:
                        continue
                    if col in self.tables[t].ages:
                        n = re.search(r"\d+", str(v))
                        row = age_row(listed, int(n.group(0))) if n else None
                        closest = [row] if row else []
                        hint = f"the row printed for age {n.group(0)} is '{row}'" if row else ""
                    else:
                        closest = [x for x in listed if fuzz.ratio(plain(x), plain(v)) >= NAME_FLOOR] or \
                                  (listed if len(listed) <= 8 else [])
                        hint = "listed: " + ", ".join(f"'{x}'" for x in closest) if closest else ""
                    text = f"{col} = '{v}' is not a value the {self.tables[t].words} lists" + (f" ({hint})" if hint else "")
                    if all(text != o[0] for o in out):
                        out.append((text, closest))
        return out

    # ------------------------------------------------------------------ 1. the words are the question's
    @staticmethod
    def _quoted(words: str, q_plain: str) -> bool:
        w = plain(words)
        if not w:
            return False
        if w in q_plain:
            return True
        return _fuzz().partial_ratio(w, q_plain) >= QUOTE_FLOOR

    # ------------------------------------------------------------------ 2-3. names: plans and other listed values
    def _name_forms(self, values: Iterable[str], col: str) -> Dict[str, List[str]]:
        short = {p: f for f, p in self.short_forms().items()} if col == "plan" else {}
        return {v: [v] + ([short[v]] if v in short else []) for v in values}

    def _plans_and_choices(self, f: TableFacts, checked, by_col) -> List[str]:
        from .sql_step import SqlProblem
        notes = []
        for col, listed in f.choices.items():
            if col == "tier_cities":
                continue
            used = [str(v) for op, v in checked.filters.get(col, []) if op == "="]
            if not used:
                continue
            values = self.plans if col == "plan" else listed
            items = by_col.get(col, [])
            if not items:
                raise SqlProblem(f"the query chooses {col} = " + ", ".join(f"'{v}'" for v in used) + ", but the reading "
                                 f"gives no words of the question for it: add them to \"reading\"; if the question does "
                                 f"not state the {col.replace('_', ' ')}, read every {col.replace('_', ' ')} or reply ask")
            named: Set[str] = set()
            for item in items:
                status, name, close = names_value(item["words"], self._name_forms(values, col))
                if status == "named":
                    named.add(name)
                elif status == "ambiguous":
                    raise SqlProblem(f"the words {item['words']!r} fit several values of {col} (" + ", ".join(
                        f"'{c}'" for c in close) + "): read every one they could mean, or reply ask")
                else:
                    raise SqlProblem(f"the words {item['words']!r} name none of the {col.replace('_', ' ')} values the "
                                     "tables list (" + ", ".join(f"'{v}'" for v in values) + "): if the question names "
                                     "one the tables do not list, reply not_in_tables; if it names none, read every "
                                     "one or reply ask")
            missing = [n for n in named if n not in listed]
            if missing and col == "plan" and not any(n in listed for n in named):
                raise NotInTables(f"The {f.words} has no plan " + " or ".join(f"'{n}'" for n in missing) + ": it lists "
                                  + " and ".join(f"'{x}'" for x in listed) + ".")
            wrong = [v for v in used if v not in named]
            if wrong:
                raise SqlProblem(f"the query reads {col} = '{wrong[0]}', but the words read for it name "
                                 + " and ".join(f"'{n}'" for n in sorted(named)))
        return notes

    # ------------------------------------------------------------------ ages
    def _ages(self, f: TableFacts, checked, by_col) -> List[str]:
        from .sql_step import SqlProblem
        notes = []
        for col, rows in f.ages.items():
            printed = [str(v) for op, v in checked.filters.get(col, []) if op == "="]
            bounds = [v for c in ("age_from", "age_to") for op, v in getattr(checked, "bounds", {}).get(c, [])]
            bounds += [v for c in ("age_from", "age_to") for op, v in checked.filters.get(c, []) if op == "="]
            if not printed and not bounds:
                continue
            items = by_col.get("age", [])
            if not items:
                raise SqlProblem("the query chooses rows by age, but the reading gives no words of the question for "
                                 "the age: add them to \"reading\"; if the question does not state the age, reply ask")
            ages: Set[int] = set()
            unread = []
            for item in items:
                got, months = ages_read(item["words"])
                if not got:
                    unread.append(item)
                    continue
                ages |= got
                if months:
                    notes.append(f"The age was read from {item['words']!r} as {min(got)} or {max(got)} (in years); the "
                                 "policy does not say whether age counts completed years." if len(got) > 1 else
                                 f"The age was read from {item['words']!r} as {min(got)}.")
            if unread and not ages:
                notes += [f"The age was read from {i['words']!r} as {i['value']} (not checked by code)." for i in unread]
                continue
            lo, hi = min(ages), max(ages)
            allowed = {age_row(rows, a) for a in (range(lo, hi + 1) if len(ages) >= 2 else ages)} - {None}
            if printed and not allowed:
                raise NotInTables(f"The {f.words} prints no row for age " + " or ".join(map(str, sorted(ages))) + ".")
            for v in printed:
                if v not in allowed:
                    raise SqlProblem(f"the query reads {col} = '{v}', but the words read for the age give "
                                     + (f"ages {lo} to {hi}" if len(ages) >= 2 else f"age {lo}")
                                     + (": the printed row" + ("s are " if len(allowed) > 1 else " is ")
                                        + ", ".join(f"'{r}'" for r in sorted(allowed, key=_age_key)) if allowed else ""))
            for b in bounds:
                if isinstance(b, (int, float)) and not any(abs(b - a) <= NUMBER_SLACK for a in ages):
                    raise SqlProblem(f"the query compares the age with {b}, but the words read for the age give "
                                     + ", ".join(map(str, sorted(ages))))
        return notes

    # ------------------------------------------------------------------ places and tiers
    def _tiers_read(self, f: TableFacts, checked, by_col, question: str, soft: list) -> List[str]:
        """The tier the query reads, against the words read for it: a place the policy lists decides its tier (also
        over a tier the question states); a place it does not list is in the tier for all other places, unless
        the model, told the rule once, keeps another tier (``soft``); a stated tier must be read."""
        from .sql_step import SqlProblem
        if not f.tier_text:
            return []
        chosen = self._chosen_tiers(f, checked)
        if not chosen:
            return []
        items = by_col.get("tier", [])
        if not items:
            raise SqlProblem("the query chooses the premium tier, but the reading gives no words of the question for "
                             "it (the place or the tier): add them to \"reading\"; if the question does not state the "
                             "place, read every tier or reply ask")
        places = {p: [p] for p in f.places}
        listed_tiers = sorted(set(f.places.values()))
        in_question = {p: f.places[p] for p in self.listed_places(f, question)}
        tiers = lambda ts: ", ".join(f"Tier {t}" for t in sorted(ts))
        notes = []
        for item in items:
            words = item["words"]
            status, place, close = names_value(words, places) if places else ("none", None, [])
            stated = {n for n in numbers_read(words) if n in f.tier_text} \
                if re.search(r"\btier\b", plain(words)) else set()
            value = item.get("value")
            value = int(value) if str(value).strip().lstrip("-").isdigit() and int(value) in f.tier_text else None
            if status == "named":
                if f.places[place] not in chosen:
                    raise SqlProblem(f"the words {words!r} name {place} (Tier {f.places[place]}), but the query "
                                     f"reads {tiers(chosen)}")
            elif stated:
                others = {p: t for p, t in in_question.items() if t not in stated}
                if others and not any(t in stated for t in in_question.values()):
                    # the question states a tier and names a listed place of another tier: the policy's list decides
                    place_tiers = set(others.values())
                    named = ", ".join(f"{p} (Tier {t})" for p, t in others.items())
                    if chosen & place_tiers and not chosen & stated:
                        notes.append(f"The question states {tiers(stated)}, but the policy lists {named}, so "
                                     f"{tiers(chosen & place_tiers)} premiums were used.")
                    elif chosen & stated and not chosen & place_tiers:
                        soft.append((f"stated-tier:{sorted(stated)}",
                                     f"the query reads {tiers(chosen)}, as the question states, but the question names "
                                     f"{named}, and the policy's list of places decides the tier: read "
                                     f"{tiers(place_tiers)} (the answer will say the question's tier differs). If the "
                                     f"question asks about {tiers(stated)} itself, reply again with the same query",
                                     f"The question states {tiers(stated)}, although the policy lists {named}; "
                                     f"{tiers(chosen)} premiums were used, as the question states."))
                elif not stated & chosen:
                    raise SqlProblem(f"the words {words!r} state {tiers(stated)}, but the query reads {tiers(chosen)}")
            elif status == "ambiguous":
                raise SqlProblem(f"the words {words!r} fit several listed places (" + ", ".join(close)
                                 + "): give the words that name where the person lives")
            else:
                # a place the policy does not list: the tier the reading gives it, else the catch-all tier
                if value is not None and value not in chosen:
                    raise SqlProblem(f"the reading gives Tier {value} for {words!r}, but the query reads {tiers(chosen)}")
                t = value if value is not None else f.catch_all if f.catch_all in chosen else min(chosen)
                if t == f.catch_all:
                    notes.append(f"{words} is not one of the places the policy lists for {tiers(listed_tiers)}, so "
                                 f"Tier {t} ({f.tier_text.get(t, '')}) premiums were used.")
                else:
                    rule = (f" The policy puts every place it does not list in Tier {f.catch_all} "
                            f"({f.tier_text.get(f.catch_all, '')}): read Tier {f.catch_all}." if f.catch_all is not None
                            else " Read the tier whose places include it, or reply ask.")
                    soft.append((f"unlisted-tier:{t}",
                                 f"the query reads Tier {t} for {words!r}, which is not one of the places the policy "
                                 f"lists for Tier {t} ({f.tier_text.get(t, '')}).{rule} If {words!r} is one of the "
                                 "listed places under another name, or lies within one of them, reply again with the "
                                 "same query",
                                 f"Tier {t} premiums were used for {words}, which the policy does not list by name: "
                                 f"this assumes it lies in one of the places of Tier {t} ({f.tier_text.get(t, '')})."))
        return notes

    @staticmethod
    def _chosen_tiers(f: TableFacts, checked) -> Set[int]:
        chosen: Set[int] = {int(v) for op, v in checked.filters.get("tier", []) if str(v).lstrip("-").isdigit()}
        for op, v in checked.filters.get("tier_cities", []):
            pat = norm(str(v)).replace("%", "").strip() if op == "like" else None
            chosen |= {t for t, text in f.tier_text.items()
                       if (pat is not None and pat in norm(text)) or (pat is None and norm(text) == norm(str(v)))}
        return chosen

    # ------------------------------------------------------------------ amounts that pick a row (a deductible)
    def _row_amounts(self, f: TableFacts, checked, by_col):
        from .sql_step import SqlProblem
        for col in f.row_amounts:
            used = [v for op, v in checked.filters.get(col, []) if op == "="]
            if not used:
                continue
            stated = {a for item in by_col.get(col, []) for a in amounts_read(item["words"])}
            for v in used:
                if v not in stated:
                    raise SqlProblem(f"the query picks {col} = {v}, but no words of the question read for {col} state "
                                     "that amount: if the question does not state it, read every row or reply ask")

    # ------------------------------------------------------------------ columns chosen by an amount or a plan
    def _value_columns_read(self, f: TableFacts, checked, by_col) -> List[str]:
        """The checks of ``QuestionCheck._value_columns`` (a column chosen by an amount or a plan must be the one its
        printed heading gives; with none stated, every column it could mean is read), fed with the amounts and plans
        of the reading instead of patterns over the whole question."""
        from .sql_step import SqlProblem
        read = set(checked.read) & set(f.values)
        if not read:
            return []
        all_plans = list(dict.fromkeys([p for c in f.values.values() for p in c.plans] + list(self.plans)))
        forms = self._name_forms(all_plans, "plan")
        # the words read for these columns, for the plan, and for the Sum Insured of any table: one policy has one
        # Sum Insured, whichever table's column the reading gives it with (a premium's or a discount's)
        items = [i for c in sorted(read | self.sum_insured_columns) for i in by_col.get(c, [])] + by_col.get("plan", [])
        items = list({id(i): i for i in items}.values())
        amounts: List[int] = []
        named_plans: Set[str] = set()
        unread = []
        for item in items:
            got = amounts_read(item["words"])
            status, name, _ = names_value(item["words"], forms)
            amounts += got
            if status == "named":
                named_plans.add(name)
            elif not got and item["column"] in f.values and f.values[item["column"]].by_amount:
                unread.append(item)
        amounts = list(dict.fromkeys(amounts))

        def by_amount_ok(c: ValueColumn) -> bool:
            return not c.by_amount or not amounts or any(c.covers(a, a) for a in amounts)

        def by_plan_ok(c: ValueColumn) -> bool:
            return not c.plans or not named_plans or bool(named_plans & set(c.plans))

        meant = {n for n, c in f.values.items() if by_amount_ok(c) and by_plan_ok(c)}
        wrong = sorted(read - meant)
        if wrong:
            if not meant:
                what = (" or ".join(amount_words(a) for a in amounts) if amounts else
                        " or ".join(f"'{n}'" for n in sorted(named_plans)))
                raise NotInTables(f"The {f.words} prints no column for {what}.")
            c = f.values[wrong[0]]
            stated = ([amount_words(a) for a in amounts] if not by_amount_ok(c) else []) + \
                     ([f"'{n}'" for n in sorted(named_plans)] if not by_plan_ok(c) else [])
            raise SqlProblem(f"the query reads the column '{c.heading}', but the words read give " + " and ".join(stated)
                             + ": read the column whose printed heading covers it")
        open_amount = not amounts and not unread and any(f.values[n].by_amount for n in read)
        open_plan = not named_plans and any(f.values[n].plans for n in read)
        if (open_amount or open_plan) and read < meant:
            what = "the Sum Insured" if open_amount else "the plan"
            raise SqlProblem(f"the reading gives no words of the question for {what}, but the query reads only some of "
                             f"the {f.words}'s columns it could mean ({', '.join(sorted(read))}; not "
                             f"{', '.join(sorted(meant - read))}): if the question states {what}, add its words to "
                             "\"reading\" with the column read; if not, read every column it could mean, or reply ask")
        if not read < meant:
            return []                       # every column it could mean is read: the words chose none of them
        return [f"The Sum Insured was read from {i['words']!r} for the column '{f.values[i['column']].heading}' (not "
                "checked by code)." for i in unread]


def _age_key(v: str) -> int:
    m = re.search(r"\d+", v)
    return int(m.group(0)) if m else 0
