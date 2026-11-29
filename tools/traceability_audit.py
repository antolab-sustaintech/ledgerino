"""Validate links between documented assumptions, code, tests, and rule groups."""

import argparse
import importlib
import re
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from tools.rules_audit import RuleFileError, load_registry

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "traceability.yaml"
DOCUMENTS = (
    "AGENTS.md",
    "README.md",
    "CHANGELOG.md",
    "DOMAIN.md",
    "SPEC.md",
    "TRACEABILITY.md",
    "first_prompt.md",
)
STATUSES = {"enforced", "partial", "planned"}
MARKDOWN_LINK = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)


def heading_anchors(path: Path) -> set[str]:
    """Approximate GitHub heading anchors for local Markdown validation."""
    anchors: set[str] = set()
    for match in HEADING.finditer(path.read_text(encoding="utf-8")):
        heading = match.group(1)
        heading = re.sub(r"`([^`]*)`", r"\1", heading)
        heading = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", heading)
        heading = heading.lower()
        heading = re.sub(r"[^\w\s-]", "", heading)
        heading = re.sub(r"\s+", "-", heading.strip())
        anchors.add(heading)
    return anchors


class TraceabilityFileError(ValueError):
    """Raised when traceability.yaml cannot be read."""


def load_manifest(path: str | Path = MANIFEST_PATH) -> dict[str, Any]:
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise TraceabilityFileError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TraceabilityFileError(f"{path}: top level must be a mapping")
    return data


def _nonempty_text(value: object, field: str, errors: list[str]) -> str:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{field} must be a non-empty string")
        return ""
    return value.strip()


def _string_list(value: object, field: str, errors: list[str]) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        errors.append(f"{field} must be a list of strings")
        return []
    return value


def _optional_string_list(value: object, field: str, errors: list[str]) -> list[str]:
    if value is None:
        return []
    return _string_list(value, field, errors)


def _resolve_symbol(reference: str) -> bool:
    parts = reference.split(".")
    for split_at in range(len(parts), 0, -1):
        module_name = ".".join(parts[:split_at])
        try:
            module = importlib.import_module(module_name)
        except (ImportError, ModuleNotFoundError):
            continue
        target: object = module
        try:
            for attribute in parts[split_at:]:
                target = getattr(target, attribute)
        except AttributeError:
            return False
        return True
    return False


def _validate_code_reference(reference: str, root: Path, prefix: str, errors: list[str]) -> None:
    if "::" in reference:
        path_text, marker = reference.split("::", 1)
        path = root / path_text
        if not path.is_file():
            errors.append(f"{prefix}: code path does not exist: {path_text}")
        elif not marker or marker not in path.read_text(encoding="utf-8"):
            errors.append(f"{prefix}: marker not found in {path_text}: {marker!r}")
        return
    if not _resolve_symbol(reference):
        errors.append(f"{prefix}: Python symbol does not resolve: {reference}")


def _validate_test_node(reference: str, root: Path, prefix: str, errors: list[str]) -> None:
    path_text, separator, node = reference.partition("::")
    path = root / path_text
    if not path.is_file():
        errors.append(f"{prefix}: test file does not exist: {path_text}")
        return
    if not separator:
        return
    function_name = node.split("::")[-1]
    if not function_name.startswith("test_"):
        errors.append(f"{prefix}: test node is not a test function: {node}")
        return
    source = path.read_text(encoding="utf-8")
    if f"def {function_name}(" not in source:
        errors.append(f"{prefix}: test function not found: {path_text}::{node}")


def _validate_check(command: str, root: Path, prefix: str, errors: list[str]) -> None:
    parts = shlex.split(command)
    if not parts:
        errors.append(f"{prefix}: check command is empty")
        return
    if parts[0] == "pytest":
        targets = [part for part in parts[1:] if not part.startswith("-")]
        if len(targets) != 1:
            errors.append(f"{prefix}: pytest check must have one target")
            return
        _validate_test_node(targets[0], root, prefix, errors)
        return
    if parts[:3] == ["python", "-m", "tools.rules_audit"]:
        if not (root / "tools" / "rules_audit.py").is_file():
            errors.append(f"{prefix}: rules audit module is missing")
        return
    errors.append(f"{prefix}: unsupported check command: {command}")


def _validate_doc(reference: str, item_id: str, root: Path, prefix: str, errors: list[str]):
    path_text, _, anchor = reference.partition("#")
    if not path_text:
        errors.append(f"{prefix}: doc path is empty")
        return
    path = root / path_text
    if not path.is_file():
        errors.append(f"{prefix}: documentation file does not exist: {path_text}")
        return
    if item_id not in path.read_text(encoding="utf-8"):
        errors.append(f"{prefix}: ID {item_id} is not mentioned in {path_text}")
    if anchor and anchor not in heading_anchors(path):
        errors.append(f"{prefix}: documentation anchor does not exist: {reference}")


def validate_document_links(root: str | Path = ROOT) -> list[str]:
    root = Path(root)
    errors: list[str] = []
    for document_name in DOCUMENTS:
        document = root / document_name
        if not document.is_file():
            errors.append(f"documentation file does not exist: {document_name}")
            continue
        text = document.read_text(encoding="utf-8")
        for target in MARKDOWN_LINK.findall(text):
            target = target.strip()
            if target.startswith(("http://", "https://", "mailto:", "#")):
                if target.startswith("#"):
                    if target[1:] not in heading_anchors(document):
                        errors.append(f"{document_name}: missing local anchor {target}")
                continue
            path_text, separator, anchor = target.partition("#")
            linked_path = (document.parent / path_text).resolve()
            try:
                linked_path.relative_to(root.resolve())
            except ValueError:
                errors.append(f"{document_name}: link leaves repository: {target}")
                continue
            if not linked_path.is_file() and not linked_path.is_dir():
                errors.append(f"{document_name}: linked file does not exist: {target}")
                continue
            if separator and anchor and linked_path.suffix == ".md":
                if anchor not in heading_anchors(linked_path):
                    errors.append(f"{document_name}: linked anchor does not exist: {target}")
    return errors


def validate_manifest(data: dict[str, Any], root: str | Path = ROOT) -> list[str]:
    root = Path(root)
    errors: list[str] = []
    if data.get("schema_version") != 1:
        errors.append("schema_version must be 1")

    requirements = data.get("requirements")
    if not isinstance(requirements, list):
        errors.append("requirements must be a list")
        requirements = []
    rule_groups = data.get("rule_groups")
    if not isinstance(rule_groups, list):
        errors.append("rule_groups must be a list")
        rule_groups = []

    seen_requirements: set[str] = set()
    for index, raw in enumerate(requirements):
        prefix = f"requirements[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{prefix} must be a mapping")
            continue
        item_id = _nonempty_text(raw.get("id"), f"{prefix}.id", errors)
        _nonempty_text(raw.get("statement"), f"{prefix}.statement", errors)
        doc = _nonempty_text(raw.get("doc"), f"{prefix}.doc", errors)
        status = raw.get("status")
        if status not in STATUSES:
            errors.append(f"{prefix}.status must be one of {sorted(STATUSES)}")
        code = _string_list(raw.get("code"), f"{prefix}.code", errors)
        checks = _string_list(raw.get("checks"), f"{prefix}.checks", errors)
        planned_engine = _optional_string_list(
            raw.get("planned_engine"), f"{prefix}.planned_engine", errors
        )
        required_checks = _optional_string_list(
            raw.get("required_checks"), f"{prefix}.required_checks", errors
        )
        if item_id:
            if item_id in seen_requirements:
                errors.append(f"{prefix}: duplicate requirement ID {item_id}")
            seen_requirements.add(item_id)
        if doc:
            _validate_doc(doc, item_id, root, prefix, errors)
        if status in {"enforced", "partial"}:
            if not code:
                errors.append(f"{prefix}: {status} requirement needs code links")
            if not checks:
                errors.append(f"{prefix}: {status} requirement needs executable checks")
        if status == "planned":
            if code or checks:
                errors.append(f"{prefix}: planned requirement must not claim code or checks")
            if not planned_engine:
                errors.append(f"{prefix}: planned requirement needs planned_engine paths")
            if not required_checks:
                errors.append(f"{prefix}: planned requirement needs required_checks")
        for reference in code:
            _validate_code_reference(reference, root, prefix, errors)
        for command in checks:
            _validate_check(command, root, prefix, errors)

    seen_groups: set[str] = set()
    assigned_rules: dict[str, str] = {}
    for index, raw in enumerate(rule_groups):
        prefix = f"rule_groups[{index}]"
        if not isinstance(raw, dict):
            errors.append(f"{prefix} must be a mapping")
            continue
        group_id = _nonempty_text(raw.get("id"), f"{prefix}.id", errors)
        _nonempty_text(raw.get("statement"), f"{prefix}.statement", errors)
        doc = _nonempty_text(raw.get("doc"), f"{prefix}.doc", errors)
        status = raw.get("status")
        if status not in STATUSES:
            errors.append(f"{prefix}.status must be one of {sorted(STATUSES)}")
        code = _string_list(raw.get("code"), f"{prefix}.code", errors)
        checks = _string_list(raw.get("checks"), f"{prefix}.checks", errors)
        registry_ids = _string_list(raw.get("registry_ids"), f"{prefix}.registry_ids", errors)
        planned_engine = _optional_string_list(
            raw.get("planned_engine"), f"{prefix}.planned_engine", errors
        )
        required_checks = _optional_string_list(
            raw.get("required_checks"), f"{prefix}.required_checks", errors
        )
        if group_id:
            if group_id in seen_groups:
                errors.append(f"{prefix}: duplicate rule group ID {group_id}")
            seen_groups.add(group_id)
        if doc:
            _validate_doc(doc, group_id, root, prefix, errors)
        if status in {"enforced", "partial"}:
            if not code:
                errors.append(f"{prefix}: {status} group needs code links")
            if not checks:
                errors.append(f"{prefix}: {status} group needs executable checks")
        if status == "planned":
            if code or checks:
                errors.append(f"{prefix}: planned group must not claim code or checks")
            if not planned_engine:
                errors.append(f"{prefix}: planned group needs planned_engine paths")
            if not required_checks:
                errors.append(f"{prefix}: planned group needs required_checks")
        if status in {"planned", "partial"}:
            if not planned_engine:
                errors.append(f"{prefix}: {status} group needs planned_engine paths")
            if not required_checks:
                errors.append(f"{prefix}: {status} group needs required_checks")
        for reference in code:
            _validate_code_reference(reference, root, prefix, errors)
        for command in checks:
            _validate_check(command, root, prefix, errors)
        for rule_id in registry_ids:
            previous = assigned_rules.get(rule_id)
            if previous is not None:
                errors.append(f"{prefix}: rule {rule_id} already assigned to {previous}")
            assigned_rules[rule_id] = group_id

    registry_ids_by_year: dict[int, set[str]] = {}
    for year in (2026, 2027):
        path = root / "rules" / f"{year}.yaml"
        try:
            registry = load_registry(path, year)
        except (OSError, RuleFileError) as exc:
            errors.append(f"cannot load rule registry for coverage check: {exc}")
            continue
        registry_ids_by_year[year] = set(registry.rules)
        missing = set(registry.rules) - set(assigned_rules)
        if missing:
            errors.append(
                f"{year} rules missing a traceability group: {', '.join(sorted(missing))}"
            )
    all_registry_ids = set().union(*registry_ids_by_year.values())
    unknown = set(assigned_rules) - all_registry_ids
    if unknown:
        errors.append(
            "traceability groups reference unknown rule IDs: " + ", ".join(sorted(unknown))
        )

    return errors


def summary(data: dict[str, Any]) -> str:
    requirements = data.get("requirements", [])
    groups = data.get("rule_groups", [])
    enforced = sum(item.get("status") == "enforced" for item in requirements)
    planned = sum(item.get("status") == "planned" for item in requirements)
    covered_rules = sum(len(item.get("registry_ids", [])) for item in groups)
    by_status = {
        status: sum(group.get("status") == status for group in groups)
        for status in ("enforced", "partial", "planned")
    }
    return (
        f"Requirements: {len(requirements)} ({enforced} enforced, {planned} planned)\n"
        f"Rule groups: {len(groups)} "
        f"({by_status['enforced']} enforced, {by_status['partial']} partial, "
        f"{by_status['planned']} planned)\n"
        f"Registry rules covered: {covered_rules}"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        data = load_manifest(args.root / "traceability.yaml")
    except TraceabilityFileError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    errors = validate_manifest(data, args.root)
    errors.extend(validate_document_links(args.root))
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print(summary(data))
    print(f"Documentation links: {len(DOCUMENTS)} files checked")
    print("Validation: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
