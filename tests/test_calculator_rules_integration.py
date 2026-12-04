"""The rule check's sources read from a real Postgres at migration 003 (opt-in): the invented policy of
tests/test_sql_step_integration.py is loaded, then ``read_sources`` must return its chunk text, its printed table
titles, footnotes and introducing sentences, the printed headings of schema policy_sql, and its printed cells.

Runs only when POLICY_RAG_TEST_DATABASE_URL_V35 is set (see test_sql_step_integration.py: a development database,
never production). Everything added is removed before and after.
"""
import os
from decimal import Decimal

import pytest

from policy_rag.calculator.rules import check_rules, load_rules, read_sources
from policy_rag.config import DatabaseConfig
from policy_rag.database import Database

from policy_rag.calculator.tables import SqlTables, TableError

from test_sql_step_integration import AGES, DOC, ENV, _cleanup, _load, premium

pytestmark = pytest.mark.skipif(not os.environ.get(ENV), reason=f"{ENV} is not set (opt-in database test)")

RULES = """\
format: 1
policy: pytest-sql
name: Zenith (invented)
plans: [Zenith Care, Zenith Care Plus]
rules:
  si.options:
    section: "2"
    status: conflict
    quotes: ["The Sum Insured options are 5 and 10 lakh."]
    by_plan: {Zenith Care: [500000, 1000000], Zenith Care Plus: [1000000]}
    same_for_all_insured: true
    conflict:
      about: Zenith Care Plus at 5 lakh
      sources:
        - {section: "2", quote: "The Sum Insured options are 5 and 10 lakh."}
        - {section: Annexure-Z, table: premium_table, column: si_500000, where: {plan: Zenith Care Plus}}
  age.row:
    section: Annexure-Z
    status: stated
    quotes: ["*Renewal only (invented)"]
    table: premium_table
    column: age
    renewal_only_mark: "*"
  premium.rates:
    section: Annexure-Z
    status: stated
    quotes: ["Zenith Care Plus Plan Premium (Excl. GST) - Tier 2 (Rest of Zland)",
             "Refer Annexure Z - Premium Table (invented)"]
    plans: [Zenith Care, Zenith Care Plus]
    table: premium_table
    columns: {500000: si_500000, 1000000: si_1000000}
    excludes: GST
  checkup.limit:
    section: "9"
    status: stated
    quotes: ["For Individual Policies (invented):", "A health check is paid up to the limits below."]
    table: checkup_limit_table
    row: policy_type
    columns: {500000: limit_si_5_lakhs, 2500000: limit_si_20_25_50_lakhs}
    only_on_renewal: true
    reduces_sum_insured: false
"""


@pytest.fixture(scope="module")
def db():
    psycopg = pytest.importorskip("psycopg")
    url = os.environ[ENV]
    with psycopg.connect(url, autocommit=True) as con:
        if con.execute("SELECT to_regnamespace('policy_sql') IS NULL").fetchone()[0]:
            pytest.skip("schema policy_sql is missing: apply migration 003")
        _cleanup(con)
        other = con.execute("SELECT count(*) FROM policy_sql.premium_table").fetchone()[0]
        if other:
            pytest.skip(f"policy_sql already shows {other} premium rows of another document")
        _load(con)
    os.environ["POLICY_RAG_TEST_RULES_DB"] = url
    database = Database(DatabaseConfig(url_env="POLICY_RAG_TEST_RULES_DB"))
    yield database
    database.close()
    os.environ.pop("POLICY_RAG_TEST_RULES_DB", None)
    with psycopg.connect(url, autocommit=True) as con:
        _cleanup(con)


def test_sources_are_the_active_versions_text_and_the_printed_headings(db):
    sources = read_sources(db, DOC)
    for text in ["The Sum Insured options are 5 and 10 lakh.",                        # a chunk
                 "Zenith Care Plus Plan Premium (Excl. GST) - Tier 2 (Rest of Zland)",  # a printed title
                 "*Renewal only (invented)",                                            # a footnote
                 "Refer Annexure Z - Premium Table (invented)"]:                        # the introducing sentence
        assert text in sources.texts
    assert sources.columns["checkup_limit_table"]["limit_si_20_25_50_lakhs"].startswith("Printed heading: 20, 25 & 50")
    assert sources.count_cells("premium_table", "si_500000", {"plan": "Zenith Care Plus"}) == 8     # 2 tiers x 4 ages
    assert sources.count_cells("premium_table", "si_500000", {"plan": "Zenith Lite"}) == 0
    assert sources.count_cells("premium_table", "si_5000", {"plan": "Zenith Care"}) == 0       # no such column
    assert read_sources(db, "no-such-document").texts == []


def test_an_invented_rule_file_passes_against_the_database(db, tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(RULES, encoding="utf-8")
    assert check_rules(load_rules(path), read_sources(db, DOC)) == []
    path.write_text(RULES.replace("2500000: limit_si_20_25_50_lakhs", "2500000: limit_si_15_lakhs"), encoding="utf-8")
    assert check_rules(load_rules(path), read_sources(db, DOC)) == [
        "checkup.limit.columns.2500000: 2500000 is not in the printed heading of limit_si_15_lakhs "
        "('Printed heading: 15 Lakhs (Limit of Cover in Rs.)')"]


def test_sql_tables_read_one_cell_and_a_column(db):
    t = SqlTables(db)
    assert t.cell("premium_table", "si_1000000", {"plan": "Zenith Care", "tier": 2, "age": "31"}) == \
        premium("Zenith Care", 2, "31", 1000000)
    assert t.cell("premium_table", "si_1000000", {"plan": "Zenith Care", "tier": 2, "age": "99"}) is None
    assert sorted(t.column("premium_table", "age", {"plan": "Zenith Care", "tier": 1})) == sorted(AGES)
    assert t.cell("deductible_discount_table", "pct_suraksha_secure_super_secure_upto_20l",
                  {"deductible_inr": 25000}) == Decimal("21.5")
    with pytest.raises(TableError):
        t.cell("premium_table", "si_7", {"plan": "Zenith Care"})
    with pytest.raises(TableError):
        t.cell("premium_table", "si_1000000", {"plan": "Zenith Care", "tier": 2})      # 4 rows, not one
