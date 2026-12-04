"""The policy calculator (v3.7): the policy's pricing and benefit rules applied by code, not by the answer model.

``rules`` reads and checks a policy's rule file. The rule file is policy data: like the chunk file and the printed
tables, it is supplied with the policy and is not part of this repository (docs/adding_a_policy.md).
"""
from .rules import (CONDITIONS, OPTIONAL_KEYS, RULE_KEYS, Benefit, PolicySources, Rule, RuleFile, RuleFileError,
                    check_rules, load_rules, numbers_in, read_sources)

__all__ = ["CONDITIONS", "OPTIONAL_KEYS", "RULE_KEYS", "Benefit", "PolicySources", "Rule", "RuleFile", "RuleFileError",
           "check_rules", "load_rules", "numbers_in", "read_sources"]
