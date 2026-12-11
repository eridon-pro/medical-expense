"""Load and validate version 1 medical-expense rules."""
from pathlib import Path
from typing import Any
import re
import yaml
from dotenv import dotenv_values


class ConfigError(ValueError):
    """Invalid or unreadable configuration."""


ELIGIBILITIES = {'eligible', 'ineligible', 'review'}
EXPENSE_TYPES = {'treatment', 'medicine', 'nursing_care', 'other', None}
MATCH_KEYS = {f'{field}_{op}' for field in ('content', 'account', 'category', 'subcategory') for op in ('equals', 'contains')}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ConfigError(message)


def mapping(value: Any, required: set, optional: set, location: str) -> dict:
    require(isinstance(value, dict), f'{location}: マッピングが必要です')
    require(required <= value.keys(), f'{location}: 必須項目が不足: {required - value.keys()}')
    require(value.keys() <= required | optional, f'{location}: 未定義項目があります')
    return value


def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def allowed(value: Any, choices: set) -> bool:
    return (value is None or isinstance(value, str)) and value in choices


class UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader rejecting duplicate mapping keys."""


def _unique_mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        try:
            duplicate = key in result
        except TypeError as exc:
            raise ConfigError('YAML: 不正なキー') from exc
        require(not duplicate, f'YAML: キーの重複 (行 {key_node.start_mark.line + 1})')
        result[key] = loader.construct_object(value_node)
    return result


UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def load_patients(env_path: str | Path = '.env') -> set[str | None]:
    """Read patient names without modifying process environment variables."""
    path = Path(env_path)
    require(path.is_file(), '.env ファイルが見つかりません')
    try:
        env = dotenv_values(path, encoding='utf-8-sig', interpolate=False)
    except (OSError, UnicodeError):
        raise ConfigError('.env ファイルを読み込めません') from None
    patients: set[str | None] = {None}
    for key, value in env.items():
        if not re.fullmatch(r'PATIENT[1-9][0-9]*', key):
            continue
        name = (value or '').strip()
        require(bool(name), f'{key}: 氏名が空です')
        require(name not in patients, f'{key}: 氏名が重複しています')
        patients.add(name)
    require(len(patients) > 1, '.env: 受診者が定義されていません')
    return patients


def validate_config(config: Any, patients: set[str | None]) -> None:
    required = {'version', 'patient_default', 'patient_rules', 'extraction_rules', 'eligibility_default', 'eligibility_rules', 'expense_type_default', 'expense_type_rules'}
    mapping(config, required, set(), 'rules.yaml')
    require(type(config['version']) is int and config['version'] == 1, 'version: 1 のみ対応')
    default = mapping(config['patient_default'], {'patient', 'review_required'}, set(), 'patient_default')
    require(allowed(default['patient'], patients), 'patient_default.patient: 不正な値')
    require(type(default['review_required']) is bool, 'patient_default.review_required: 真偽値が必要')
    require(default['patient'] is not None or default['review_required'], 'patient_default: 未判定の場合は要確認が必要')
    require(allowed(config['eligibility_default'], ELIGIBILITIES), 'eligibility_default: 不正な値')
    require(allowed(config['expense_type_default'], EXPENSE_TYPES), 'expense_type_default: 不正な値')

    seen_ids = set()
    for section, field, choices in (
        ('patient_rules', 'patient', patients),
        ('eligibility_rules', 'eligibility', ELIGIBILITIES),
        ('expense_type_rules', 'expense_type', EXPENSE_TYPES),
    ):
        rules = config[section]
        require(isinstance(rules, list), f'{section}: リストが必要')
        for i, rule in enumerate(rules):
            loc = f'{section}[{i}]'
            mapping(rule, {'id', 'priority', 'match', field}, {'review_required'} if field == 'patient' else set(), loc)
            require(nonempty(rule['id']), f'{loc}.id: 空でない文字列が必要')
            require(rule['id'] not in seen_ids, f'{loc}.id: IDが重複')
            seen_ids.add(rule['id'])
            require(type(rule['priority']) is int, f'{loc}.priority: 整数が必要')
            conditions = rule['match']
            require(isinstance(conditions, dict) and bool(conditions), f'{loc}.match: 空でないマッピングが必要')
            require(conditions.keys() <= MATCH_KEYS, f'{loc}.match: 未定義の条件')
            require(all(nonempty(v) for v in conditions.values()), f'{loc}.match: 空でない文字列が必要')
            require(allowed(rule[field], choices), f'{loc}.{field}: 不正な値')
            if 'review_required' in rule:
                require(type(rule['review_required']) is bool, f'{loc}.review_required: 真偽値が必要')
                require(rule[field] is not None or rule['review_required'], f'{loc}: 未判定の場合は要確認が必要')

    extraction = config['extraction_rules']
    require(isinstance(extraction, list) and bool(extraction), 'extraction_rules: 空でないリストが必要')
    for i, rule in enumerate(extraction):
        loc = f'extraction_rules[{i}]'
        mapping(rule, {'category', 'subcategories'}, set(), loc)
        require(nonempty(rule['category']), f'{loc}.category: 空でない文字列が必要')
        subs = rule['subcategories']
        require(isinstance(subs, list) and bool(subs) and all(nonempty(v) for v in subs), f'{loc}.subcategories: 空でない文字列のリストが必要')


def load_config(path: str | Path = 'config/rules.yaml', env_path: str | Path = '.env') -> dict:
    """Return validated configuration; raise ConfigError on failure."""
    try:
        with Path(path).open(encoding='utf-8-sig') as stream:
            config = yaml.load(stream, Loader=UniqueKeyLoader)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ConfigError('設定ファイルを読み込めません') from None
    validate_config(config, load_patients(env_path))
    return config
