import textwrap
from pathlib import Path

import pytest

from tools.rules_audit import (
    ROOT,
    RuleFileError,
    load_categories,
    load_registry,
    main,
    research_brief,
    validate_carried_rules,
)

EXPECTED_RULE_IDS_2026 = {
    "acconti.irpef_addizionali",
    "addizionali.municipal",
    "addizionali.regional",
    "assets.depreciation",
    "assets.immediate_expensing",
    "bollo.domestic_applicability",
    "cassa_rivalsa.applicability_and_base",
    "eu_b2b_services.bollo",
    "eu_b2b_services.reporting",
    "eu_b2b_services.treatment",
    "expenses.category_treatment",
    "impatriati.direct_tax_treatment",
    "impatriati.eligibility",
    "inps.gestione_separata",
    "inps.saldo_and_acconti",
    "irap.applicability",
    "irpef.brackets",
    "irpef.deductions_and_limits",
    "irpef.detrazioni",
    "irpef.high_income_interactions",
    "iva.credit_carry_forward_or_refund",
    "iva.december_acconto",
    "iva.periodicity_and_deadlines",
    "iva.rounding_and_payment",
    "ritenuta.applicability_and_base",
}

EXPECTED_CATEGORIES = {
    "car",
    "commercialista_fees",
    "computers_equipment",
    "coworking",
    "furniture",
    "home_office",
    "meals_hotels",
    "mobile_phone",
    "software_saas",
    "training",
}


def test_2026_and_2027_registries_cover_the_domain_placeholders() -> None:
    registry_2026 = load_registry(ROOT / "rules" / "2026.yaml", 2026)
    registry_2027 = load_registry(ROOT / "rules" / "2027.yaml", 2027)

    assert set(registry_2026.rules) == EXPECTED_RULE_IDS_2026
    assert set(registry_2027.rules) == EXPECTED_RULE_IDS_2026
    reviewed_2026 = {
        "irpef.brackets",
        "irpef.detrazioni",
        "irpef.high_income_interactions",
        "inps.gestione_separata",
        "iva.periodicity_and_deadlines",
        "iva.credit_carry_forward_or_refund",
    }
    assert {
        rule_id for rule_id, rule in registry_2026.rules.items() if rule.value is not None
    } == reviewed_2026
    assert {
        rule_id
        for rule_id, rule in registry_2026.rules.items()
        if rule.status == "official_source_checked"
    } == reviewed_2026
    assert all(registry_2026.rules[rule_id].source.is_complete for rule_id in reviewed_2026)
    assert all(rule.value is None for rule in registry_2027.rules.values())
    assert all(rule.to_verify for rule in registry_2027.rules.values())
    assert all(rule.status == "provisional" for rule in registry_2027.rules.values())


def test_category_registry_is_only_unfilled_suggestions() -> None:
    registry = load_categories(ROOT / "rules" / "categories.yaml")
    assert set(registry.categories) == EXPECTED_CATEGORIES
    assert all(category.to_verify for category in registry.categories.values())
    assert all(
        category.iva_detraibile_pct is None and category.deducibile_pct is None
        for category in registry.categories.values()
    )


def test_research_brief_lists_every_unresolved_rule() -> None:
    registry = load_registry(ROOT / "rules" / "2026.yaml", 2026)
    brief = research_brief(registry)
    assert "Research brief for tax year 2026" in brief
    for rule in registry.unresolved():
        assert rule.rule_id in brief
    assert "irpef.brackets" in brief
    assert "irpef.detrazioni" in brief
    assert brief.count("[PROVISIONAL]") == 19
    assert brief.count("[OFFICIAL_SOURCE_CHECKED]") == 6


def test_cli_audit_and_brief_are_offline(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--year", "2027"]) == 0
    output = capsys.readouterr().out
    assert "Rules: 25 total, 25 unresolved" in output
    assert "Validation: OK" in output

    assert main(["--year", "2026", "--research-brief"]) == 0
    brief = capsys.readouterr().out
    assert "irpef.brackets" in brief
    assert "Normattiva" in brief


def _rule_yaml(
    *,
    rule_id: str = "irpef.brackets",
    value: str = "null",
    status: str = "provisional",
    to_verify: str = "true",
    reason: str | None = "awaiting_source",
    source: str = textwrap.dedent(
        """
        authority: Normattiva
        title: null
        url: null
        section: null
        retrieved_at: null
        """
    ).strip(),
    carried: str = "",
    tax_year: int = 2026,
) -> str:
    lines = [
        "schema_version: 1",
        f"tax_year: {tax_year}",
        "rules:",
        f"  {rule_id}:",
        "    description: Test rule",
        f"    value: {value}",
        "    unit: rules",
        f"    status: {status}",
        f"    to_verify: {to_verify}",
        "    question: What is this rule?",
    ]
    if reason is not None:
        lines.append(f"    provisional_reason: {reason}")
    if carried:
        lines.extend(f"    {line}" for line in carried.splitlines())
    lines.append("    source:")
    lines.extend(f"      {line}" for line in source.splitlines())
    return "\n".join(lines) + "\n"


def test_registry_validation_rejects_float_values(tmp_path: Path) -> None:
    path = tmp_path / "2026.yaml"
    path.write_text(_rule_yaml(value="0.23"), encoding="utf-8")
    with pytest.raises(RuleFileError, match="must not contain YAML floats"):
        load_registry(path)


def test_registry_validation_requires_complete_source_for_checked_rule(
    tmp_path: Path,
) -> None:
    path = tmp_path / "2026.yaml"
    path.write_text(
        _rule_yaml(
            value="'23'",
            status="official_source_checked",
            to_verify="false",
            reason=None,
        ),
        encoding="utf-8",
    )
    with pytest.raises(RuleFileError, match="source is incomplete"):
        load_registry(path)


def test_registry_validation_rejects_duplicate_yaml_keys(tmp_path: Path) -> None:
    path = tmp_path / "2026.yaml"
    path.write_text(
        textwrap.dedent(
            """
            schema_version: 1
            tax_year: 2026
            rules:
              irpef.brackets: {}
              irpef.brackets: {}
            """
        ),
        encoding="utf-8",
    )
    with pytest.raises(RuleFileError, match="duplicate key"):
        load_registry(path)


def test_carried_value_requires_valid_source_year_and_rule(tmp_path: Path) -> None:
    rules = tmp_path / "rules"
    rules.mkdir()
    source = _rule_yaml(value="'23'", to_verify="false")
    (rules / "2026.yaml").write_text(source, encoding="utf-8")
    carried = _rule_yaml(
        value="'23'",
        to_verify="false",
        reason="carried_forward_assumed_unchanged",
        carried="carried_from_year: 2026\nsource_rule_id: irpef.brackets",
        tax_year=2027,
    )
    carried_path = rules / "2027.yaml"
    carried_path.write_text(carried, encoding="utf-8")

    registry = load_registry(carried_path, 2027)
    assert validate_carried_rules(registry, tmp_path) == []
