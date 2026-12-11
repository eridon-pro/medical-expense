"""Classify extracted transactions without dropping any review candidates."""
from collections.abc import Mapping
from typing import TypedDict, Literal

from .csv_loader import Transaction
from .extractor import ExtractionResult
from .rule_engine import evaluate_rules


class ClassifiedTransaction(Transaction):
    patient: str | None
    eligibility: str
    expense_type: str | None
    provider: str
    paid_amount: int
    compensation_amount: int
    record_type: Literal['expense', 'positive_amount']
    patient_rule_ids: tuple[str, ...]
    eligibility_rule_ids: tuple[str, ...]
    expense_type_rule_ids: tuple[str, ...]
    review_required: bool
    review_reasons: tuple[str, ...]
    confirmed: bool


def classify_transaction(record: Transaction, config: Mapping) -> ClassifiedTransaction:
    """Apply validated rules and preserve original fields and signed amount."""
    amount = record['amount']
    if amount == 0:
        raise ValueError('Zero amount is not an extraction candidate')
    patient = evaluate_rules(
        record, config['patient_rules'], 'patient',
        config['patient_default']['patient'],
        default_review_required=config['patient_default']['review_required'],
    )
    eligibility = evaluate_rules(
        record, config['eligibility_rules'], 'eligibility', config['eligibility_default'],
    )
    expense_type = evaluate_rules(
        record, config['expense_type_rules'], 'expense_type', config['expense_type_default'],
    )
    reasons: list[str] = []
    for key, result in (('patient', patient), ('eligibility', eligibility), ('expense_type', expense_type)):
        if result.conflict:
            reasons.append(f'{key}_conflict')
        elif result.review_required:
            reasons.append(f'{key}_review')
    if not record['content'].strip():
        reasons.append('provider_missing')
    positive = amount > 0
    if positive:
        reasons.append('positive_amount_review')
    return ClassifiedTransaction(
        **record,
        patient=patient.value,
        eligibility='review' if positive else (eligibility.value or 'review'),
        expense_type=expense_type.value,
        provider=record['content'],
        paid_amount=-amount if amount < 0 else 0,
        compensation_amount=0,
        record_type='positive_amount' if positive else 'expense',
        patient_rule_ids=patient.rule_ids,
        eligibility_rule_ids=eligibility.rule_ids,
        expense_type_rule_ids=expense_type.rule_ids,
        review_required=bool(reasons),
        review_reasons=tuple(reasons),
        confirmed=False,
    )


def classify_transactions(result: ExtractionResult, config: Mapping) -> list[ClassifiedTransaction]:
    """Classify all candidates in original CSV row order."""
    records = sorted([*result.expenses, *result.positive_amounts], key=lambda r: r['source_row'])
    return [classify_transaction(record, config) for record in records]
