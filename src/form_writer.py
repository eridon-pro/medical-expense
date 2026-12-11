"""Validate reviewed expenses and populate the NTA Ver.3.1 workbook."""
from pathlib import Path
from datetime import date, datetime
from openpyxl import load_workbook
from .review_writer import COLUMNS, EXPENSE_TYPE

class FormValidationError(ValueError):
    pass

TYPE_COL = {EXPENSE_TYPE[k]: i for k,i in [('treatment',4),('medicine',5),('nursing_care',6),('other',7)]}

def _normalize_integer(value):
    """Accept integral Excel numeric values without rounding or coercing text."""
    if type(value) is float and value.is_integer():
        return int(value)
    return value


def read_review(review_path, patients, *, year):
    """Return eligible rows only; reject incomplete or invalid reviews."""
    names = {p for p in patients if p is not None}
    wb = load_workbook(review_path, data_only=False)
    try:
        if 'Review' not in wb.sheetnames:
            raise FormValidationError('Review sheet missing')
        ws = wb['Review']
        headers = [c[1] for c in COLUMNS]
        if [ws.cell(1,i).value for i in range(1,len(headers)+1)] != headers:
            raise FormValidationError('Review headers changed')
        errors, result, seen = [], [], set()
        for n, cells in enumerate(ws.iter_rows(min_row=2,max_col=len(headers)),2):
            if all(c.value is None for c in cells): continue
            r = dict(zip((c[0] for c in COLUMNS),(c.value for c in cells)))
            def err(msg): errors.append(f'Review row {n}: {msg}')
            if any(c.data_type in ('f','e') for c in cells):
                err('formula or error cell'); continue
            for key in ('source_row', 'amount', 'paid_amount', 'compensation_amount'):
                r[key] = _normalize_integer(r[key])
            source = r['source_row']
            if type(source) is not int or source < 2 or source in seen:
                err('invalid or duplicate CSV row number')
            seen.add(source)
            if r['confirmed'] != '確認済み': err('not confirmed')
            status = r['eligibility']
            if status not in ('対象','対象外'): err('eligibility unresolved'); continue
            if status == '対象外': continue
            if r['record_type'] != 'expense' or type(r['amount']) is not int or r['amount'] >= 0:
                err('not an original expense')
            if r['patient'] not in names or not isinstance(r['patient'],str) or len(r['patient']) > 10:
                err('invalid patient or exceeds 10 characters')
            provider = r['provider']
            if not isinstance(provider,str) or not provider.strip() or len(provider)>20:
                err('invalid provider or exceeds 20 characters')
            if r['expense_type'] not in TYPE_COL: err('invalid expense type')
            paid, comp = r['paid_amount'], r['compensation_amount']
            if type(paid) is not int or not 1 <= paid <= 999999999: err('invalid paid amount')
            if type(comp) is not int or not 0 <= comp <= 999999999: err('invalid compensation amount')
            if type(paid) is int and type(comp) is int and comp > paid: err('compensation exceeds paid amount')
            d = r['date']
            if isinstance(d,datetime): d = d.date()
            if isinstance(d,str):
                try: d = date.fromisoformat(d.replace('/','-'))
                except ValueError: pass
            if not isinstance(d,date) or d.year != year: err('invalid payment date or year')
            r['date'] = d
            result.append(r)
        if not seen: errors.append('No review records')
        if len(result)>995: errors.append('Template capacity exceeded (995)')
        if errors: raise FormValidationError('\n'.join(errors))
        return result
    finally: wb.close()

def write_form(review_path, patients, template_path, output_path, *, year):
    """Create a new NTA workbook; never overwrite an existing file."""
    path = Path(output_path)
    if path.suffix.lower() != '.xlsx': raise ValueError('Output must be .xlsx')
    if path.exists(): raise FileExistsError(path)
    rows = read_review(review_path, patients, year=year)
    wb = load_workbook(template_path)
    try:
        if '医療費集計フォーム' not in wb.sheetnames: raise FormValidationError('Template sheet missing')
        ws = wb['医療費集計フォーム']
        expected = {'A1':'医療費集計フォーム  Ver.3.1','B6':'医療を受けた人','C6':'病院・薬局などの名称','D7':'診療・治療','E7':'医薬品購入','F7':'介護保険サービス','G7':'その他の医療費','H6':'支払った医療費の金額','I6':'左のうち、補填される金額','J6':'支払年月日','M2':'該当する'}
        if any(ws[k].value != v for k,v in expected.items()): raise FormValidationError('Unexpected template layout')
        for n in range(9,1004):
            if ws.cell(n,1).data_type != 'f' or any(ws.cell(n,c).value is not None for c in range(2,11)):
                raise FormValidationError('Template is not blank or row layout changed')
        for n,r in enumerate(rows,9):
            for col,key in [(2,'patient'),(3,'provider')]:
                cell=ws.cell(n,col,r[key]); cell.data_type='s'
            ws.cell(n,TYPE_COL[r['expense_type']],'該当する')
            ws.cell(n,8,r['paid_amount']); ws.cell(n,9,r['compensation_amount'])
            ws.cell(n,10,r['date'].strftime('%Y/%m/%d'))
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as stream:
            try: wb.save(stream)
            except Exception:
                stream.close(); path.unlink(missing_ok=True); raise
        return path
    finally: wb.close()
