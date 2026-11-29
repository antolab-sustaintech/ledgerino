"""Offline validation and research-brief generation for rule registries."""

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml
from yaml.constructor import ConstructorError

ROOT = Path(__file__).resolve().parents[1]
RULE_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_.]+$")
RULE_STATUSES = {"provisional", "official_source_checked", "professional_confirmed"}
PROVISIONAL_REASONS = {
    "awaiting_source",
    "awaiting_2026_review",
    "professional_review_pending",
    "carried_forward_assumed_unchanged",
}
CATEGORY_STATUSES = {"provisional", "official_source_checked", "professional_confirmed"}
ASSET_SUGGESTIONS = {"expense", "capitalize", "either"}


class RuleFileError(ValueError):
    """Raised when a rules file is malformed or internally inconsistent."""

    def __init__(self, path: Path, errors: Sequence[str]) -> None:
        self.path = path
        self.errors = tuple(errors)
        details = "\n".join(f"  - {error}" for error in self.errors)
        super().__init__(f"{path}: invalid rules registry\n{details}")


class _UniqueKeyLoader(yaml.SafeLoader):
    pass


def _construct_unique_mapping(
    loader: _UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[object, object]:
    loader.flatten_mapping(node)
    mapping: dict[object, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping
)


@dataclass(frozen=True, slots=True)
class RuleSource:
    authority: str
    title: str | None
    url: str | None
    section: str | None
    retrieved_at: str | None

    @property
    def is_complete(self) -> bool:
        return all((self.authority, self.title, self.url, self.retrieved_at))


@dataclass(frozen=True, slots=True)
class Rule:
    rule_id: str
    description: str
    value: object
    unit: str
    status: str
    to_verify: bool
    question: str
    source: RuleSource
    provisional_reason: str | None = None
    carried_from_year: int | None = None
    source_rule_id: str | None = None


@dataclass(frozen=True, slots=True)
class RuleRegistry:
    tax_year: int
    rules: dict[str, Rule]
    path: Path

    def unresolved(self) -> tuple[Rule, ...]:
        return tuple(
            rule
            for rule in self.rules.values()
            if rule.status != "professional_confirmed" or rule.to_verify
        )


@dataclass(frozen=True, slots=True)
class ExpenseCategory:
    key: str
    label: str
    status: str
    to_verify: bool
    question: str
    source: RuleSource
    iva_detraibile_pct: Decimal | None
    deducibile_pct: Decimal | None
    asset_treatment_suggestion: str


@dataclass(frozen=True, slots=True)
class CategoryRegistry:
    categories: dict[str, ExpenseCategory]
    path: Path


def _load_yaml(path: Path) -> dict[str, object]:
    try:
        content = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    except (OSError, yaml.YAMLError, ConstructorError) as exc:
        raise RuleFileError(path, [f"cannot parse YAML: {exc}"]) from exc
    if not isinstance(content, dict):
        raise RuleFileError(path, ["top level must be a mapping"])
    return content


def _has_float(value: object) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, dict):
        return any(_has_float(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_float(item) for item in value)
    return False


def _required_text(mapping: dict[str, object], key: str, prefix: str, errors: list[str]) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{prefix}.{key} must be a non-empty string")
        return ""
    return value.strip()


def _optional_text(
    mapping: dict[str, object], key: str, prefix: str, errors: list[str]
) -> str | None:
    value = mapping.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{prefix}.{key} must be null or a non-empty string")
        return None
    return value.strip()


def _source(mapping: object, prefix: str, errors: list[str]) -> RuleSource:
    if not isinstance(mapping, dict):
        errors.append(f"{prefix}.source must be a mapping")
        return RuleSource("", None, None, None, None)
    authority = _required_text(mapping, "authority", f"{prefix}.source", errors)
    title = _optional_text(mapping, "title", f"{prefix}.source", errors)
    url = _optional_text(mapping, "url", f"{prefix}.source", errors)
    section = _optional_text(mapping, "section", f"{prefix}.source", errors)
    retrieved_at = _optional_text(mapping, "retrieved_at", f"{prefix}.source", errors)
    return RuleSource(authority, title, url, section, retrieved_at)


def load_registry(path: str | Path, expected_year: int | None = None) -> RuleRegistry:
    path = Path(path)
    data = _load_yaml(path)
    errors: list[str] = []
    if data.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    tax_year = data.get("tax_year")
    if isinstance(tax_year, bool) or not isinstance(tax_year, int):
        errors.append("tax_year must be an integer")
        tax_year = expected_year or 0
    elif expected_year is not None and tax_year != expected_year:
        errors.append(f"tax_year is {tax_year}, expected {expected_year}")
    rules_data = data.get("rules")
    if not isinstance(rules_data, dict):
        errors.append("rules must be a mapping")
        rules_data = {}

    rules: dict[str, Rule] = {}
    for raw_id, raw_rule in rules_data.items():
        if not isinstance(raw_id, str) or not RULE_ID_PATTERN.fullmatch(raw_id):
            errors.append(f"invalid rule ID: {raw_id!r}")
            continue
        if not isinstance(raw_rule, dict):
            errors.append(f"rule {raw_id} must be a mapping")
            continue

        prefix = f"rules.{raw_id}"
        description = _required_text(raw_rule, "description", prefix, errors)
        unit = _required_text(raw_rule, "unit", prefix, errors)
        question = _required_text(raw_rule, "question", prefix, errors)
        source = _source(raw_rule.get("source"), prefix, errors)
        status = raw_rule.get("status")
        if status not in RULE_STATUSES:
            errors.append(f"{prefix}.status must be one of {sorted(RULE_STATUSES)}")
            status = "provisional"
        to_verify = raw_rule.get("to_verify")
        if not isinstance(to_verify, bool):
            errors.append(f"{prefix}.to_verify must be a boolean")
            to_verify = True
        value = raw_rule.get("value")
        if _has_float(value):
            errors.append(f"{prefix}.value must not contain YAML floats; quote exact values")
        if status != "provisional":
            if value is None:
                errors.append(f"{prefix}.value is required for status {status}")
            if not source.is_complete:
                errors.append(f"{prefix}.source is incomplete for status {status}")

        provisional_reason = raw_rule.get("provisional_reason")
        if provisional_reason is not None:
            if provisional_reason not in PROVISIONAL_REASONS:
                errors.append(
                    f"{prefix}.provisional_reason must be one of {sorted(PROVISIONAL_REASONS)}"
                )
        if status == "provisional" and provisional_reason is None:
            errors.append(f"{prefix}.provisional_reason is required while provisional")

        carried_from_year = raw_rule.get("carried_from_year")
        source_rule_id = raw_rule.get("source_rule_id")
        if provisional_reason == "carried_forward_assumed_unchanged":
            if isinstance(carried_from_year, bool) or not isinstance(carried_from_year, int):
                errors.append(f"{prefix}.carried_from_year is required for carried values")
            if not isinstance(source_rule_id, str) or not RULE_ID_PATTERN.fullmatch(source_rule_id):
                errors.append(f"{prefix}.source_rule_id is required for carried values")
        elif carried_from_year is not None or source_rule_id is not None:
            errors.append(
                f"{prefix} may only set carried_from_year/source_rule_id for carried values"
            )

        rules[raw_id] = Rule(
            rule_id=raw_id,
            description=description,
            value=value,
            unit=unit,
            status=status,
            to_verify=to_verify,
            question=question,
            source=source,
            provisional_reason=provisional_reason,
            carried_from_year=carried_from_year,
            source_rule_id=source_rule_id,
        )

    if errors:
        raise RuleFileError(path, errors)
    return RuleRegistry(tax_year, rules, path)


def _optional_percentage(
    mapping: dict[str, object], key: str, prefix: str, errors: list[str]
) -> Decimal | None:
    value = mapping.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        errors.append(f"{prefix}.{key} must be a quoted decimal string or null")
        return None
    try:
        percentage = Decimal(value)
    except InvalidOperation:
        errors.append(f"{prefix}.{key} is not a valid decimal")
        return None
    if not percentage.is_finite() or not 0 <= percentage <= 100:
        errors.append(f"{prefix}.{key} must be between 0 and 100")
        return None
    return percentage


def load_categories(path: str | Path) -> CategoryRegistry:
    path = Path(path)
    data = _load_yaml(path)
    errors: list[str] = []
    if data.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    raw_categories = data.get("categories")
    if not isinstance(raw_categories, dict):
        errors.append("categories must be a mapping")
        raw_categories = {}

    categories: dict[str, ExpenseCategory] = {}
    for raw_key, raw_category in raw_categories.items():
        if not isinstance(raw_key, str) or not RULE_ID_PATTERN.fullmatch(raw_key):
            errors.append(f"invalid category key: {raw_key!r}")
            continue
        if not isinstance(raw_category, dict):
            errors.append(f"category {raw_key} must be a mapping")
            continue
        prefix = f"categories.{raw_key}"
        label = _required_text(raw_category, "label", prefix, errors)
        question = _required_text(raw_category, "question", prefix, errors)
        source = _source(raw_category.get("source"), prefix, errors)
        status = raw_category.get("status")
        if status not in CATEGORY_STATUSES:
            errors.append(f"{prefix}.status must be one of {sorted(CATEGORY_STATUSES)}")
            status = "provisional"
        to_verify = raw_category.get("to_verify")
        if not isinstance(to_verify, bool):
            errors.append(f"{prefix}.to_verify must be a boolean")
            to_verify = True
        suggestion = raw_category.get("asset_treatment_suggestion")
        if suggestion not in ASSET_SUGGESTIONS:
            errors.append(f"{prefix}.asset_treatment_suggestion must be in {ASSET_SUGGESTIONS}")
            suggestion = "either"
        iva_pct = _optional_percentage(raw_category, "iva_detraibile_pct", prefix, errors)
        deducibile_pct = _optional_percentage(raw_category, "deducibile_pct", prefix, errors)
        if status != "provisional" and (
            iva_pct is None or deducibile_pct is None or not source.is_complete
        ):
            errors.append(f"{prefix} needs percentages and complete source when not provisional")
        if (iva_pct is not None or deducibile_pct is not None) and to_verify:
            errors.append(f"{prefix} has values but is still marked to_verify")

        categories[raw_key] = ExpenseCategory(
            key=raw_key,
            label=label,
            status=status,
            to_verify=to_verify,
            question=question,
            source=source,
            iva_detraibile_pct=iva_pct,
            deducibile_pct=deducibile_pct,
            asset_treatment_suggestion=suggestion,
        )

    if errors:
        raise RuleFileError(path, errors)
    return CategoryRegistry(categories, path)


def validate_carried_rules(registry: RuleRegistry, root: str | Path = ROOT) -> list[str]:
    """Check carried-forward cross-references against the source year registry."""
    errors: list[str] = []
    cache: dict[int, RuleRegistry] = {registry.tax_year: registry}
    for rule in registry.rules.values():
        if rule.provisional_reason != "carried_forward_assumed_unchanged":
            continue
        if rule.carried_from_year is None:
            continue
        source_registry = cache.get(rule.carried_from_year)
        if source_registry is None:
            source_path = Path(root) / "rules" / f"{rule.carried_from_year}.yaml"
            try:
                source_registry = load_registry(source_path, rule.carried_from_year)
            except (OSError, RuleFileError) as exc:
                errors.append(f"{rule.rule_id}: cannot load carried source: {exc}")
                continue
            cache[rule.carried_from_year] = source_registry
        if rule.source_rule_id not in source_registry.rules:
            errors.append(
                f"{rule.rule_id}: source rule {rule.source_rule_id!r} not found "
                f"in {rule.carried_from_year}"
            )
    return errors


def research_brief(registry: RuleRegistry) -> str:
    lines = [
        f"Research brief for tax year {registry.tax_year}",
        f"Rules file: {registry.path}",
        f"Unresolved rules: {len(registry.unresolved())} of {len(registry.rules)}",
        "",
        "Use official sources first: Normattiva, Gazzetta Ufficiale, Agenzia delle Entrate,",
        "INPS, and the user's Regione/Comune. Do not enter a value without a citation.",
        "",
    ]
    for rule in registry.unresolved():
        lines.extend(
            [
                f"[{rule.status.upper()}] {rule.rule_id}",
                f"  Question: {rule.question}",
                f"  Authority to start from: {rule.source.authority}",
                f"  Current value: {rule.value!r}",
                f"  Review status: {rule.status}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, required=True, help="tax year to audit")
    parser.add_argument(
        "--research-brief",
        action="store_true",
        help="print unresolved questions and official starting points",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help=argparse.SUPPRESS,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    root = args.root
    try:
        registry = load_registry(root / "rules" / f"{args.year}.yaml", args.year)
        categories = load_categories(root / "rules" / "categories.yaml")
    except (OSError, RuleFileError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    carried_errors = validate_carried_rules(registry, root)
    if carried_errors:
        for error in carried_errors:
            print(error, file=sys.stderr)
        return 1

    if args.research_brief:
        print(research_brief(registry), end="")
    else:
        unresolved = registry.unresolved()
        provisional_categories = sum(
            category.to_verify for category in categories.categories.values()
        )
        print(f"Tax year: {registry.tax_year}")
        print(f"Rules: {len(registry.rules)} total, {len(unresolved)} unresolved")
        print(
            f"Expense categories: {len(categories.categories)} total, "
            f"{provisional_categories} unresolved"
        )
        print("Validation: OK")
        for rule in unresolved:
            print(f"  TO_VERIFY  {rule.rule_id}: {rule.question}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
