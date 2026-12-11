"""Read Money Forward ME CSV exports without filtering transactions."""
import csv
import io
import re
from datetime import date
from pathlib import Path
from typing import TypedDict


class CSVLoadError(ValueError):
    """Invalid or unreadable CSV input."""


class Transaction(TypedDict):
    included: bool
    date: date
    content: str
    amount: int
    account: str
    category: str
    subcategory: str
    memo: str
    transfer: bool
    id: str
    source_row: int


HEADERS = (
    '計算対象', '日付', '内容', '金額（円）', '保有金融機関',
    '大項目', '中項目', 'メモ', '振替', 'ID',
)


def _decode(path: Path) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        raise CSVLoadError('CSVファイルを読み込めません') from None
    for encoding in ('utf-8-sig', 'cp932'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CSVLoadError('CSVの文字コードを認識できません')


def _flag(value: str, field: str, row: int) -> bool:
    value = value.strip()
    if value not in ('0', '1'):
        raise CSVLoadError(f'{row}行目: {field}は0または1である必要があります')
    return value == '1'


def _date(value: str, row: int) -> date:
    match = re.fullmatch(r'([0-9]{4})([/\-])([0-9]{1,2})\2([0-9]{1,2})', value.strip())
    if match:
        try:
            return date(int(match[1]), int(match[3]), int(match[4]))
        except ValueError:
            pass
    raise CSVLoadError(f'{row}行目: 日付が不正です')


def _amount(value: str, row: int) -> int:
    value = value.strip()
    if not re.fullmatch(r'[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)', value):
        raise CSVLoadError(f'{row}行目: 金額が不正です')
    return int(value.replace(',', ''))


def load_csv(path: str | Path) -> list[Transaction]:
    """Return all transactions in source order; preserve signed yen amounts.

    source_row is the starting physical line number of the CSV record.
    Extra columns are allowed; duplicate headers and ragged rows are rejected.
    """
    reader = csv.reader(io.StringIO(_decode(Path(path)), newline=''), strict=True)
    records: list[Transaction] = []
    try:
        header = next(reader, None)
        if not header:
            raise CSVLoadError('CSVヘッダーがありません')
        header = [name.strip() for name in header]
        if len(header) != len(set(header)):
            raise CSVLoadError('CSVヘッダーが重複しています')
        missing = [name for name in HEADERS if name not in header]
        if missing:
            raise CSVLoadError('必須カラムがありません: ' + ', '.join(missing))
        while True:
            row = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            if not values:
                continue
            if len(values) != len(header):
                raise CSVLoadError(f'{row}行目: カラム数が不正です')
            fields = dict(zip(header, values))
            records.append(Transaction(
                included=_flag(fields['計算対象'], '計算対象', row),
                date=_date(fields['日付'], row),
                content=fields['内容'],
                amount=_amount(fields['金額（円）'], row),
                account=fields['保有金融機関'],
                category=fields['大項目'],
                subcategory=fields['中項目'],
                memo=fields['メモ'],
                transfer=_flag(fields['振替'], '振替', row),
                id=fields['ID'],
                source_row=row,
            ))
    except csv.Error:
        raise CSVLoadError(f'{reader.line_num}行目付近: CSV形式が不正です') from None
    return records
