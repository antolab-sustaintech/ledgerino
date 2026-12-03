import copy
from pathlib import Path

import pytest
import yaml

from tools.traceability_audit import (
    DOCUMENTS,
    MANIFEST_PATH,
    ROOT,
    TraceabilityFileError,
    load_manifest,
    main,
    summary,
    validate_document_links,
    validate_manifest,
)

EXPECTED_REQUIREMENTS = {
    "A-01",
    "A-02",
    "A-03",
    "A-04",
    "A-05",
    "A-06",
    "A-07",
    "A-08",
    "A-09",
    "A-10",
    "A-11",
    "A-12",
    "A-13",
    "A-14",
    "A-15",
    "A-16",
    "A-17",
    "A-18",
    "A-19",
    "A-20",
    "A-21",
    "A-22",
    "A-23",
    "A-24",
    "A-25",
    "A-26",
    "A-27",
    "A-28",
    "A-29",
    "A-30",
    "A-31",
    "A-32",
    "A-33",
}


def _manifest() -> dict:
    return load_manifest(MANIFEST_PATH)


def _write_manifest(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "traceability.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_current_manifest_links_everything() -> None:
    data = _manifest()
    assert validate_manifest(data, ROOT) == []
    assert {item["id"] for item in data["requirements"]} == EXPECTED_REQUIREMENTS
    enforced = [item for item in data["requirements"] if item["status"] == "enforced"]
    planned = [item for item in data["requirements"] if item["status"] == "planned"]
    assert len(enforced) == 31
    assert len(planned) == 2
    assert all(item["planned_engine"] for item in planned)
    assert all(item["required_checks"] for item in planned)
    assert "Requirements: 33 (31 enforced, 2 planned)" in summary(data)
    assert "Registry rules covered: 25" in summary(data)


def test_every_registry_rule_is_assigned_once() -> None:
    data = _manifest()
    assigned = [rule_id for group in data["rule_groups"] for rule_id in group["registry_ids"]]
    assert len(assigned) == len(set(assigned)) == 25


def test_missing_code_symbol_is_rejected() -> None:
    data = copy.deepcopy(_manifest())
    data["requirements"][0]["code"][0] = "engine.money.does_not_exist"
    errors = validate_manifest(data, ROOT)
    assert any("Python symbol does not resolve" in error for error in errors)


def test_stale_test_node_is_rejected() -> None:
    data = copy.deepcopy(_manifest())
    data["requirements"][0]["checks"][0] = (
        "pytest tests/engine/test_money.py::test_this_does_not_exist"
    )
    errors = validate_manifest(data, ROOT)
    assert any("test function not found" in error for error in errors)


def test_unmapped_rule_is_rejected() -> None:
    data = copy.deepcopy(_manifest())
    irpef = next(group for group in data["rule_groups"] if group["id"] == "RULE-IRPEF")
    irpef["registry_ids"].remove("irpef.brackets")
    errors = validate_manifest(data, ROOT)
    assert any("irpef.brackets" in error and "missing" in error for error in errors)


def test_duplicate_requirement_id_is_rejected() -> None:
    data = copy.deepcopy(_manifest())
    duplicate = copy.deepcopy(data["requirements"][0])
    data["requirements"].append(duplicate)
    errors = validate_manifest(data, ROOT)
    assert any("duplicate requirement ID A-01" in error for error in errors)


def test_missing_documented_assumption_id_is_rejected() -> None:
    data = copy.deepcopy(_manifest())
    data["requirements"][0]["id"] = "A-99"
    errors = validate_manifest(data, ROOT)
    assert any("ID A-99 is not mentioned" in error for error in errors)


def test_stale_document_anchor_is_rejected() -> None:
    data = copy.deepcopy(_manifest())
    data["requirements"][0]["doc"] = "TRACEABILITY.md#a-01-missing-heading"
    errors = validate_manifest(data, ROOT)
    assert any("documentation anchor does not exist" in error for error in errors)


def test_repository_document_links_are_valid() -> None:
    assert validate_document_links(ROOT) == []


def test_broken_relative_markdown_link_is_rejected(tmp_path: Path) -> None:
    for document_name in DOCUMENTS:
        content = "# Test\n"
        if document_name == "TRACEABILITY.md":
            content += "\n[broken](missing-file.md)\n"
        (tmp_path / document_name).write_text(content, encoding="utf-8")
    errors = validate_document_links(tmp_path)
    assert any("linked file does not exist: missing-file.md" in error for error in errors)


def test_planned_group_cannot_claim_active_code() -> None:
    data = copy.deepcopy(_manifest())
    group = next(group for group in data["rule_groups"] if group["id"] == "RULE-ADDIZIONALI")
    group["code"] = ["engine.money.to_cents"]
    errors = validate_manifest(data, ROOT)
    assert any("planned group must not claim code" in error for error in errors)


def test_malformed_manifest_cannot_be_loaded(tmp_path: Path) -> None:
    path = tmp_path / "traceability.yaml"
    path.write_text("- not a mapping\n", encoding="utf-8")
    with pytest.raises(TraceabilityFileError, match="top level"):
        load_manifest(path)


def test_cli_audit_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    output = capsys.readouterr().out
    assert "Requirements: 33 (31 enforced, 2 planned)" in output
    assert "Registry rules covered: 25" in output
    assert "Validation: OK" in output
