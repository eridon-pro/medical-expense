"""Evaluate validated medical-expense rules without performing I/O."""
from dataclasses import dataclass
from collections.abc import Mapping, Sequence
import unicodedata

from .config_loader import ConfigError, MATCH_KEYS


@dataclass(frozen=True)
class RuleResult:
    value: str | None
    rule_ids: tuple[str, ...]
    review_required: bool
    conflict: bool = False

    @property
    def rule_id(self) -> str | None:
        return self.rule_ids[0] if len(self.rule_ids) == 1 else None


def normalize(value: str) -> str:
    return unicodedata.normalize('NFKC', value).strip()


def matches(record: Mapping, conditions: Mapping) -> bool:
    """All conditions must match; missing fields never match."""
    if not conditions:
        raise ConfigError('Empty match conditions')
    results = []
    for key, expected in conditions.items():
        if key not in MATCH_KEYS:
            raise ConfigError('Unsupported match condition')
        if not isinstance(expected, str) or not normalize(expected):
            raise ConfigError('Invalid match value')
        field, operator = key.rsplit('_', 1)
        actual = record.get(field)
        if not isinstance(actual, str):
            results.append(False)
            continue
        actual, expected = normalize(actual), normalize(expected)
        results.append(expected in actual if operator == 'contains' else actual == expected)
    return all(results)


def evaluate_rules(
    record: Mapping,
    rules: Sequence[Mapping],
    value_key: str,
    default: str | None,
    *,
    default_review_required: bool = False,
) -> RuleResult:
    """Evaluate validated rules; conflicting top-priority matches require review."""
    if value_key not in {'patient', 'eligibility', 'expense_type'}:
        raise ConfigError('Unsupported result field')
    fallback = 'review' if value_key == 'eligibility' else None
    def needs_review(value):
        return value is None or (value_key == 'eligibility' and value == 'review')
    matched = [rule for rule in rules if matches(record, rule['match'])]
    if not matched:
        return RuleResult(default, (), default_review_required or needs_review(default))
    priority = max(rule['priority'] for rule in matched)
    top = [rule for rule in matched if rule['priority'] == priority]
    ids = tuple(rule['id'] for rule in top)
    values = {rule[value_key] for rule in top}
    if len(values) != 1:
        return RuleResult(fallback, ids, True, True)
    value = top[0][value_key]
    return RuleResult(value, ids, needs_review(value) or any(rule.get('review_required', False) for rule in top))
