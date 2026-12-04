"""The policy calculator (v3.7): the policy's pricing and benefit rules applied by code, not by the answer model.

``rules`` reads and checks a policy's rule file. The rule file is policy data: like the chunk file and the printed
tables, it is supplied with the policy and is not part of this repository (docs/adding_a_policy.md).
``details`` holds what a question asks and states; ``tables`` reads the printed tables; ``engine`` applies the rules
and writes the result block the answer model explains.
"""
from .details import ASKED, COMPARE, POLICY_TYPES, Details, DetailsError, Person, Place
from .engine import Calculator, Result, figures_in
from .rules import (CONDITIONS, OPTIONAL_KEYS, RULE_KEYS, Benefit, PolicySources, Rule, RuleFile, RuleFileError,
                    check_rules, load_rules, numbers_in, read_sources)
from .tables import MemoryTables, SqlTables, TableError

__all__ = ["ASKED", "COMPARE", "CONDITIONS", "OPTIONAL_KEYS", "POLICY_TYPES", "RULE_KEYS", "Benefit", "Calculator",
           "Details", "DetailsError", "MemoryTables", "Person", "Place", "PolicySources", "Result", "Rule", "RuleFile",
           "RuleFileError", "SqlTables", "TableError", "check_rules", "figures_in", "load_rules", "numbers_in",
           "read_sources"]
