"""Extract medical expense candidates from validated Money Forward records."""
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from .csv_loader import Transaction
from .rule_engine import normalize


@dataclass(frozen=True)
class ExtractionStats:
    total: int
    outside_year: int
    excluded: int
    transfers: int
    unmatched_category: int
    zero_amount: int
    expenses: int
    positive_amounts: int


@dataclass
class ExtractionResult:
    expenses: list[Transaction]
    positive_amounts: list[Transaction]
    stats: ExtractionStats


def extract_transactions(
    records: Iterable[Transaction],
    extraction_rules: Sequence[Mapping],
    year: int,
) -> ExtractionResult:
    """Preserve source order and signed amounts; do not modify input records.

    Counts are mutually exclusive, assigned at the first failed filter.
    Positive amounts require manual review; they are not assumed to be refunds.
    Rules must have been validated by config_loader.
    """
    if type(year) is not int or not 1 <= year <= 9999:
        raise ValueError('Invalid target year')
    allowed = {
        (normalize(rule['category']), normalize(subcategory))
        for rule in extraction_rules
        for subcategory in rule['subcategories']
    }
    if not allowed:
        raise ValueError('No extraction categories defined')

    expenses: list[Transaction] = []
    positive_amounts: list[Transaction] = []
    total = outside_year = excluded = transfers = unmatched_category = zero_amount = 0

    for record in records:
        total += 1
        if record['date'].year != year:
            outside_year += 1
        elif not record['included']:
            excluded += 1
        elif record['transfer']:
            transfers += 1
        elif (normalize(record['category']), normalize(record['subcategory'])) not in allowed:
            unmatched_category += 1
        elif record['amount'] == 0:
            zero_amount += 1
        elif record['amount'] < 0:
            expenses.append(record.copy())
        else:
            positive_amounts.append(record.copy())

    stats = ExtractionStats(
        total=total, outside_year=outside_year, excluded=excluded,
        transfers=transfers, unmatched_category=unmatched_category,
        zero_amount=zero_amount, expenses=len(expenses),
        positive_amounts=len(positive_amounts),
    )
    return ExtractionResult(expenses, positive_amounts, stats)
