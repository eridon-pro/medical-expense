# medical-expense

Money Forward ME の収入・支出詳細 CSV から医療費控除の候補を抽出し、人による確認・修正を経て、国税庁の医療費集計フォーム（Ver.3.1）を生成する Python ツールです。

## 概要

毎年の確定申告における医療費集計の負担を軽減し、転記ミスや計上漏れを減らすことを目的としています。ルールベースの自動分類と Human-in-the-loop（人による最終確認）を組み合わせています。自動判定は税務上の適格性を保証するものではありません。

- 受診者・控除可否・医療費区分を YAML のルールで推定
- 通院交通費を含む候補明細を抽出
- 確認用 Excel（Google スプレッドシートでも編集可能）を生成
- 確認済みデータを検証し、国税庁の公式テンプレートへ転記
- 元の CSV 行番号、取引 ID、適用ルールを保持して追跡可能にする
- Python の処理はローカルで完結。外部 API、LLM、マイナポータル連携は不要

## 処理フロー

```mermaid
flowchart TD
    A[Money Forward ME CSV] --> B[CSV 読み込み・候補抽出]
    C[.env / rules.yaml] --> B
    B --> D[ルールベース分類]
    C --> D
    D --> E[確認用 xlsx]
    E --> F[人による確認・修正]
    F --> G[確認済み xlsx]
    G --> H[バリデーション]
    H --> I[国税庁フォーム生成]
    J[公式テンプレート Ver.3.1] --> I
    I --> K[e-Tax への取り込み]
```

## ディレクトリ構成

```text
medical-expense/
├── main.py                     # CLI エントリーポイント
├── pyproject.toml               # Python プロジェクト設定
├── uv.lock                     # 依存関係のロックファイル
├── .gitignore
├── .env                        # 受診者の実名（非公開）
├── config/
│   └── rules.yaml              # 個別の分類ルール（非公開）
├── src/
│   ├── config_loader.py        # 設定読み込み・検証
│   ├── rule_engine.py          # ルール評価
│   ├── csv_loader.py           # CSV 読み込み
│   ├── extractor.py            # 候補明細の抽出
│   ├── classifier.py           # 受診者・控除可否・区分の推定
│   ├── review_writer.py        # 確認用 Excel の生成
│   └── form_writer.py          # 確認済みデータの検証・公式フォーム生成
├── input/                      # 元の CSV（非公開）
├── output/                     # 生成ファイル（非公開）
├── templates/
│   └── iryouhi_form_v3.1.xlsx   # 国税庁公式テンプレート（各自取得）
├── tests/                      # 自動テスト（整備予定）
└── README.md
```

## セットアップ

### 動作環境

- Python 3.14 以上
- [uv](https://docs.astral.sh/uv/)
- openpyxl、PyYAML、python-dotenv
- 確認用 xlsx を編集できる表計算ソフト、または Google スプレッドシート

macOS で実データによる動作確認を実施しています。

リポジトリを取得後、プロジェクトルートで実行します。

```bash
uv sync
mkdir -p input output config templates
uv run python main.py --help
```

依存関係がまだプロジェクトに登録されていない場合は、`uv add openpyxl pyyaml python-dotenv` を実行してください。

### 受診者の設定

ルートに `.env` を作成します。以下は架空の氏名です。実際の利用時には申告に使用する氏名を設定してください。

サンプルファイルをコピーして、プロジェクトルートに `.env` を作成します。

```bash
cp -n .env.example .env
```

`.env` を編集し、実際の受診者の氏名を設定してください。以下は架空の氏名による設定例です。

```dotenv
PATIENT1="山田 太郎"
PATIENT2="山田 花子"
```

`PATIENT3` 以降も追加可能です。人数や家族関係は固定していません。氏名は重複不可で、ルールの `patient` と一致させてください。

### 分類ルールの設定

`config/rules.yaml` を作成します。以下は動作する設定例です。実際の取引内容やカテゴリに合わせて調整してください。

サンプルファイルをコピーして、`config/rules.yaml` を作成します。

```bash
cp -n config/rules.example.yaml config/rules.yaml
```

`config/rules.yaml` を編集し、受診者の氏名や実際の取引内容、カテゴリに合わせて調整してください。以下は動作する設定例です。

```yaml
version: 1
patient_default:
  patient: null
  review_required: true
patient_rules:
  - id: patient_001
    priority: 100
    match:
      content_contains: "山田 太郎"
    patient: "山田 太郎"
extraction_rules:
  - category: "健康・医療"
    subcategories: ["医療費", "薬"]
  - category: "交通費"
    subcategories: ["電車", "バス", "タクシー"]
eligibility_default: review
eligibility_rules:
  - id: eligibility_001
    priority: 100
    match: {content_contains: "予防接種"}
    eligibility: ineligible
  - id: eligibility_002
    priority: 100
    match: {content_contains: "人間ドック"}
    eligibility: review
  - id: eligibility_003
    priority: 60
    match: {category_equals: "健康・医療", subcategory_equals: "医療費"}
    eligibility: eligible
  - id: eligibility_004
    priority: 60
    match: {category_equals: "健康・医療", subcategory_equals: "薬"}
    eligibility: review
expense_type_default: null
expense_type_rules:
  - id: expense_type_001
    priority: 80
    match: {content_contains: "薬局"}
    expense_type: medicine
  - id: expense_type_002
    priority: 60
    match: {category_equals: "健康・医療", subcategory_equals: "医療費"}
    expense_type: treatment
  - id: expense_type_003
    priority: 60
    match: {category_equals: "健康・医療", subcategory_equals: "薬"}
    expense_type: medicine
  - id: expense_type_004
    priority: 60
    match: {category_equals: "交通費"}
    expense_type: other
```

ルールは `content`（内容）、`account`（金融機関）、`category`（大項目）、`subcategory`（中項目）に対する `_contains`（部分一致）と `_equals`（完全一致）を使用できます。複数条件は AND、文字列は NFKC 正規化と前後空白除去をして比較します。最大 priority の一致ルールを採用し、同順位で結果が競合する場合は要確認とします。未一致時は default を使用します。ルール ID は全セクションで一意にしてください。

カード名義人と受診者は必ずしも一致しません。また、医療費カテゴリの支出でも予防接種、健診、日用品などが含まれる場合があります。人間ドックは疾病の発見後に治療につながった場合などの例外もあるため個別に確認してください。

### 公式テンプレートの準備

国税庁の公式テンプレートはリポジトリに同梱しません。利用者が国税庁のサイトから直接取得してください。

1. [国税庁：医療費集計フォームのダウンロード](https://www.nta.go.jp/taxes/shiraberu/shinkoku/tokushu/keisubetsu/iryou-shuukei.htm) を開きます。または [確定申告書等作成コーナー](https://www.keisan.nta.go.jp/) のトップページから「医療費集計フォーム」を選択します。
2. 利用上の注意事項を確認し、Excel 形式（`.xlsx`）のフォームをダウンロードします。
3. フォームの表題が `医療費集計フォーム  Ver.3.1` であることを確認します。本ツールは Ver.3.1 のみ対応しています。異なるバージョンをファイル名の変更だけで使用することはできません。
4. 未入力・未編集のファイルを、プロジェクトルートから見て `templates/iryouhi_form_v3.1.xlsx` に配置します。ダウンロード時のファイル名が異なる場合は、配置時に変更してください。

```text
medical-expense/
└── templates/
    └── iryouhi_form_v3.1.xlsx
```

配置後、プロジェクトルートで確認します。

```bash
ls -lh templates/iryouhi_form_v3.1.xlsx
```

テンプレートは Google スプレッドシート等で再保存せず、ダウンロードした原本を使用してください。毎年の申告時には国税庁の案内と対応バージョンを確認してください。

## 使用方法

以下は2026年分の例です。毎年 `--year` とファイル名を対象年に変更します。すべてプロジェクトルートから実行してください。

### 1. CSV の準備

Money Forward ME から対象年の収入・支出詳細 CSV を取得し、`input/収入・支出詳細_2026.csv` に配置します。UTF-8（BOM 付き含む）と CP932 に対応します。

必要な列は `計算対象`、`日付`、`内容`、`金額（円）`、`保有金融機関`、`大項目`、`中項目`、`メモ`、`振替`、`ID` です。

対象年外、計算対象外、振替、抽出カテゴリ外、ゼロ円の明細を除外します。負の金額を支出として扱い、正の金額は返金・入金候補として別途確認します。

### 2. 確認用 Excel の生成

```bash
uv run python main.py review --year 2026
```

出力: `output/review_2026.xlsx`

### 3. 明細の確認・修正

確認用 Excel には次の3シートがあります。

| シート | 内容 |
|---|---|
| Summary | 件数・金額の暫定集計 |
| Review | 自動分類結果、編集欄、元データ、適用ルール |
| Lists | 入力可能な値の一覧 |

`Review` の黄色セル（A〜H列）を編集します。

| 列 | 項目 | 入力方法 |
|---|---|---|
| A | 受診者 | `.env` に登録した氏名 |
| B | 控除可否 | `対象` / `対象外`（`未確定` を残さない） |
| C | 医療費区分 | `診療・治療` / `医薬品` / `介護保険サービス` / `その他` |
| D | 医療機関・支払先 | 識別可能な名称（20文字以内） |
| E | 支払金額 | 正の整数（円） |
| F | 補填金額 | 0以上の整数（円） |
| G | 確認済み | `確認済み` |
| H | 確認メモ | 任意 |

対象外も含め全明細を確認済みにしてください。対象外の受診者・医療費区分は空欄でも構いません。I〜AB列の元データ・監査情報、ヘッダー、シート名は変更しないでください。行の削除も避けてください。

通院交通費は実際の通院目的と経路を確認します。正の金額の候補はそのまま対象にせず、関連する支出の訂正・補填金額を適切に反映し、候補自体は対象外として確認します。

Google スプレッドシートを使用する場合は、xlsx を Google Drive にアップロードし、編集後に「ファイル → ダウンロード → Microsoft Excel（.xlsx）」で書き出します。互換性を優先し、Excel 固有のプルダウンや名前付き範囲、非表示シートには依存しません。必要なら Google スプレッドシート側で入力規則を設定できます。

確認済みファイルを `output/review_2026_confirmed.xlsx` に保存します。元の確認用ファイルは比較用に保持してください。

### 4. バリデーション

```bash
uv run python main.py validate --year 2026
```

全明細の確認状態・控除可否、CSV 行番号の形式・重複、対象明細の受診者、支払先、区分、金額、支払年などを検証します。受診者は10文字以内、支払先は20文字以内、金額は整数かつ所定の範囲内である必要があります。補填額が支払額を超える場合や Review 内の数式・エラーセルは拒否します。

Google スプレッドシートからの書き出しで整数相当の float（例: `1200.0`）になった値は整数に変換します。端数や数値文字列を自動補正することはありません。

### 5. 国税庁フォームの生成

```bash
uv run python main.py export --year 2026
```

出力: `output/iryouhi_2026.xlsx`

export 時にもバリデーションを実施します。生成後、明細件数・受診者・支払先・支払日・金額を照合してください。e-Tax には Python が生成したファイルを使用し、公式フォームを Google スプレッドシートで再保存しないでください。

### CLI オプション

| コマンド | オプション | 既定値 |
|---|---|---|
| 全コマンド | `--year` | 必須 |
| 全コマンド | `--env` | `.env` |
| review | `--csv` | `input/収入・支出詳細_<year>.csv` |
| review | `--config` | `config/rules.yaml` |
| review | `--output` | `output/review_<year>.xlsx` |
| validate / export | `--review` | `output/review_<year>_confirmed.xlsx` |
| export | `--template` | `templates/iryouhi_form_v3.1.xlsx` |
| export | `--output` | `output/iryouhi_<year>.xlsx` |

既存の出力ファイルは上書きしません。再生成時は別名を指定してください。

```bash
uv run python main.py export --year 2026 --output output/iryouhi_2026_v2.xlsx
```

## セキュリティ・プライバシー

CSV、受診者氏名、分類ルール、生成ファイルには個人情報・医療情報・金融情報が含まれます。GitHub へコミットしないでください。`.gitignore` の設定例:

```gitignore
/input/
/output/
/config/rules.yaml
/templates/*.xlsx
.env
.env.*
!.env.example
.venv/
__pycache__/
*.py[cod]
```

コミット前に `git status` と `git diff --cached` を確認してください。既に追跡済みのファイルは `.gitignore` だけでは除外されません。サンプル設定やテストには架空のデータのみを使用してください。

Google スプレッドシートを使用する場合、データはクラウドに保存されるため完全ローカル運用ではなくなります。共有範囲・アカウント管理・保存期間に注意してください。

CSV 由来の文字列は確認用 Excel に文字列として書き込み、数式インジェクションを抑制します。ただし外部表計算ソフトでの編集や再保存まで安全性を保証するものではありません。

## 検証状況と制約

2026年12月時点で、実データによる CSV 読み込み、自動分類、Google スプレッドシートでの編集・xlsx 再出力、バリデーション、公式フォーム生成を確認済みです。手作業で作成したフォームとの突合により、金額差の原因も確認しました。

- e-Tax への実際のインポートは未検証です。
- Ver.3.1 の最大995明細に対応します。明細の自動集約は行いません。
- 元の CSV に存在しない現金払い・交通費等の手動追加機能は未実装です。
- CSV との完全な再照合や明細削除・改変の検知は未実装です。
- 自動判定の正確性はルールと元データに依存します。医療費控除の可否は利用者が最終判断してください。
- 税額計算、確定申告書の作成・提出、マイナポータル連携は対象外です。

## 今後の改善予定

- [ ] 分類ルールの改善
- [ ] CSV 未記録明細の手動追加
- [ ] 元データとの再照合・欠落検知
- [ ] pytest による単体・結合テストの整備
- [ ] e-Tax インポートの検証

## 参考情報

- [国税庁：医療費を支払ったとき（医療費控除）](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1120.htm)
- [国税庁：医療費控除の対象となる医療費](https://www.nta.go.jp/taxes/shiraberu/taxanswer/shotoku/1122.htm)
- [Money Forward ME](https://moneyforward.com/)
- [openpyxl](https://openpyxl.readthedocs.io/)

本ツールは国税庁およびマネーフォワードの公式製品ではありません。
