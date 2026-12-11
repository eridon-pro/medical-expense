"""Local CLI for the medical expense review and export workflow."""
import argparse
import sys
from pathlib import Path
from zipfile import BadZipFile

from openpyxl.utils.exceptions import InvalidFileException
from src.config_loader import load_config, load_patients
from src.csv_loader import load_csv
from src.extractor import extract_transactions
from src.classifier import classify_transactions
from src.review_writer import write_review
from src.form_writer import read_review, write_form


def target_year(value):
    try:
        year = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError('年は整数で指定してください') from None
    if not 1900 <= year <= 9999:
        raise argparse.ArgumentTypeError('年は1900〜9999で指定してください')
    return year


def build_parser():
    parser = argparse.ArgumentParser(description='医療費控除集計ツール')
    sub = parser.add_subparsers(dest='command', required=True)
    for name, help_text in [('review', '確認用Excel生成'), ('validate', '確認済みExcel検証'), ('export', '国税庁フォーム生成')]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument('--year', required=True, type=target_year)
        p.add_argument('--env', type=Path, default=Path('.env'))
        if name == 'review':
            p.add_argument('--csv', type=Path)
            p.add_argument('--config', type=Path, default=Path('config/rules.yaml'))
        else:
            p.add_argument('--review', type=Path, help='確認済みxlsxのパス')
        if name == 'export':
            p.add_argument('--template', type=Path, default=Path('templates/iryouhi_form_v3.1.xlsx'))
        if name != 'validate':
            p.add_argument('--output', type=Path)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    year = args.year
    try:
        patients = load_patients(args.env)
        if args.command == 'review':
            config = load_config(args.config, args.env)
            records = load_csv(args.csv or Path(f'input/収入・支出詳細_{year}.csv'))
            result = extract_transactions(records, config['extraction_rules'], year=year)
            rows = classify_transactions(result, config)
            if not rows:
                raise ValueError('抽出候補がありません。CSV・対象年・抽出ルールを確認してください。')
            path = write_review(rows, patients, args.output or Path(f'output/review_{year}.xlsx'))
            print(f'CSV明細: {len(records)}件 / 抽出候補: {len(rows)}件')
            print(f'返金・入金候補: {len(result.positive_amounts)}件')
            for status in ('eligible', 'ineligible', 'review'):
                group = [r for r in rows if r['eligibility'] == status]
                print(f'{status}: {len(group)}件 / {sum(r["paid_amount"] for r in group):,}円')
            print(f'出力: {path}')
        else:
            review = args.review or Path(f'output/review_{year}_confirmed.xlsx')
            if args.command == 'validate':
                rows = read_review(review, patients, year=year)
                paid = sum(r['paid_amount'] for r in rows)
                comp = sum(r['compensation_amount'] for r in rows)
                print(f'検証成功: 控除対象 {len(rows)}件')
                print(f'支払額: {paid:,}円 / 補填額: {comp:,}円 / 差引額: {paid-comp:,}円')
            else:
                path = write_form(review, patients, args.template, args.output or Path(f'output/iryouhi_{year}.xlsx'), year=year)
                print(f'出力: {path}')
        return 0
    except (ValueError, OSError, BadZipFile, InvalidFileException) as exc:
        print(f'エラー: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
