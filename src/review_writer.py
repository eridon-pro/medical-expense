"""Write a human-review workbook; never overwrite an existing review."""
from pathlib import Path
from collections.abc import Iterable
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from .classifier import ClassifiedTransaction

# Stable column names for the future form reader.
COLUMNS = (
 ('patient','受診者',22), ('eligibility','控除可否',16),
 ('expense_type','医療費区分',18), ('provider','医療機関・支払先',36),
 ('paid_amount','支払金額',15), ('compensation_amount','補填金額',15),
 ('confirmed','確認済み',14), ('review_memo','確認メモ',36),
 ('date','日付',14), ('content','元の内容',40), ('amount','元の金額',15),
 ('account','金融機関',24), ('category','大項目',18), ('subcategory','中項目',18),
 ('memo','元のメモ',30), ('record_type','明細種別',20),
 ('review_required','自動要確認',15), ('review_reasons','要確認理由',40),
 ('patient_rule_ids','受診者ルール',28), ('eligibility_rule_ids','控除ルール',28),
 ('expense_type_rule_ids','区分ルール',28), ('source_row','CSV行番号',14),
 ('id','ID',28), ('included','計算対象',14), ('transfer','振替',12),
 ('original_patient','自動受診者',22), ('original_eligibility','自動控除可否',18),
 ('original_expense_type','自動区分',18),
)
ELIGIBILITY = {'eligible':'対象','ineligible':'対象外','review':'未確定'}
EXPENSE_TYPE = {'treatment':'診療・治療','medicine':'医薬品','nursing_care':'介護保険サービス','other':'その他'}


def _put(ws, row, col, value):
    cell = ws.cell(row, col, value)
    # Prevent spreadsheet formula injection from CSV and configuration text.
    if isinstance(value, str):
        cell.data_type = 's'
    return cell


def _header(ws, row, labels):
    for i, label in enumerate(labels, 1):
        c = _put(ws, row, i, label)
        c.fill = PatternFill('solid', fgColor='24445C')
        c.font = Font(bold=True, color='FFFFFF')
        c.alignment = Alignment(wrap_text=True, vertical='center')
    ws.row_dimensions[row].height = 30


def write_review(classified: Iterable[ClassifiedTransaction], patients: Iterable[str | None], output_path: str | Path) -> Path:
    """Create a new .xlsx file. Existing files are never overwritten."""
    rows = list(classified)
    names = sorted({p for p in patients if p is not None})
    if not names or any(not isinstance(p, str) or not p.strip() for p in names):
        raise ValueError('Invalid patient list')
    path = Path(output_path)
    if path.suffix.lower() != '.xlsx':
        raise ValueError('Output must be .xlsx')
    if path.exists():
        raise FileExistsError('Review workbook already exists')
    if len(rows) > 1048574:
        raise ValueError('Too many review rows')
    wb = Workbook()
    summary = wb.active
    summary.title = 'Summary'
    review = wb.create_sheet('Review')
    lists = wb.create_sheet('Lists')
    for col, (name, values) in enumerate((('Patients',names),('Eligibility',list(ELIGIBILITY.values())),('ExpenseTypes',list(EXPENSE_TYPE.values())),('Confirmed',['未確認','確認済み'])),1):
        _put(lists,1,col,name)
        for i,value in enumerate(values,2):
            _put(lists,i,col,value)
    _header(lists,1,['受診者','控除可否','医療費区分','確認済み'])
    for col,width in zip('ABCD',(24,18,24,18)):
        lists.column_dimensions[col].width=width
    _put(lists,1,6,'入力方法')
    _put(lists,2,6,'選択肢をコピーしてReviewの黄色セルに値のみ貼り付けてください。')
    _put(lists,3,6,'対象外の明細は受診者・医療費区分が空欄でも構いません。')
    _put(lists,4,6,'確認後は確認済みと入力してください。')
    lists.column_dimensions['F'].width=85
    _header(review,1,[c[1] for c in COLUMNS])
    for i,(key,_,width) in enumerate(COLUMNS,1):
        review.column_dimensions[get_column_letter(i)].width = width
    for n,r in enumerate(rows,2):
        values = dict(r)
        values.update(patient=r['patient'], eligibility=ELIGIBILITY[r['eligibility']],
                      expense_type=EXPENSE_TYPE.get(r['expense_type']),
                      confirmed='確認済み' if r['confirmed'] else '未確認', review_memo='',
                      original_patient=r['patient'], original_eligibility=r['eligibility'],
                      original_expense_type=r['expense_type'])
        for i,(key,_,_) in enumerate(COLUMNS,1):
            v = values.get(key)
            if isinstance(v,tuple): v = ', '.join(v)
            c = _put(review,n,i,v)
            c.fill = PatternFill('solid',fgColor='FFF4D6' if i<=8 else ('F1F5F9' if n%2 else 'FFFFFF'))
            if i in (5,6,11): c.number_format = '#,##0'
            if i == 9: c.number_format = 'yyyy/mm/dd'
    end = max(2,len(rows)+1)
    review.freeze_panes = 'D2'
    review.auto_filter.ref = f'A1:AB{end}'
    summary['A1']='医療費控除 確認用集計'
    summary['A1'].font=Font(size=18,bold=True,color='24445C')
    summary['A2']='Listsの選択肢を参照し、Reviewの黄色セルを編集してください。'
    summary['A3']='正の金額の明細は元の金額を確認し、関連支出の訂正・補填を別途反映してください。'
    summary['A4']='対象額は暫定値です。確認済みでも提出前に再検証が必要です。'
    _header(summary,6,['控除可否','件数','支払金額','補填金額'])
    b=f'Review!$B$2:$B${end}'; e=f'Review!$E$2:$E${end}'; f=f'Review!$F$2:$F${end}'
    for i,status in enumerate(ELIGIBILITY.values(),7):
        _put(summary,i,1,status)
        summary.cell(i,2,f'=COUNTIF({b},A{i})')
        summary.cell(i,3,f'=SUMIF({b},A{i},{e})')
        summary.cell(i,4,f'=SUMIF({b},A{i},{f})')
    summary['A11']='全明細数'; summary['B11']=len(rows)
    summary['A12']='確認済み'; summary['B12']=f'=COUNTIF(Review!G2:G{end},"確認済み")'
    summary['A13']='未確認'; summary['B13']='=B11-B12'
    _header(summary,15,['受診者（対象のみ）','件数','支払金額','補填金額'])
    a=f'Review!$A$2:$A${end}'
    for i,name in enumerate(names,16):
        _put(summary,i,1,name)
        summary.cell(i,2,f'=COUNTIFS({a},A{i},{b},"対象")')
        summary.cell(i,3,f'=SUMIFS({e},{a},A{i},{b},"対象")')
        summary.cell(i,4,f'=SUMIFS({f},{a},A{i},{b},"対象")')
    for row in summary.iter_rows(min_row=7,min_col=3,max_col=4):
        for c in row:
            if c.data_type=='f': c.number_format='#,##0'
    for col,width in zip('ABCD',(32,16,20,20)):
        summary.column_dimensions[col].width=width
    summary.freeze_panes='B7'
    path.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation prevents accidental destruction of human edits.
    with path.open('xb') as stream:
        try: wb.save(stream)
        except Exception:
            stream.close(); path.unlink(missing_ok=True); raise
    return path
