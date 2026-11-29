from decimal import Decimal

import pytest

from engine.rules import RulebookError, parse_tax_core_rules
from rulebook import load_tax_core_rules


def test_official_2026_core_rules_load_from_registry() -> None:
    rules = load_tax_core_rules(2026)
    assert rules.tax_year == 2026
    assert [bracket.rate_pct for bracket in rules.irpef.brackets] == [
        Decimal("23"),
        Decimal("33"),
        Decimal("43"),
    ]
    assert [bracket.up_to_cents for bracket in rules.irpef.brackets] == [
        2_800_000,
        5_000_000,
        None,
    ]
    assert rules.irpef.detrazione.full_detraction_cents == 126_500
    assert rules.inps.rate_pct == Decimal("26.07")
    assert rules.inps.ivs_rate_pct + rules.inps.additional_rate_pct == Decimal("25.72")
    assert rules.inps.ceiling_cents == 12_229_500
    assert rules.inps.irpef_deductible is True
    assert rules.unconfirmed_rule_ids == (
        "irpef.brackets",
        "irpef.detrazioni",
        "irpef.high_income_interactions",
        "inps.gestione_separata",
    )


def test_unfilled_2027_rules_cannot_be_activated() -> None:
    with pytest.raises(RulebookError, match="required rule values are missing"):
        load_tax_core_rules(2027)


def test_provisional_rules_cannot_be_activated() -> None:
    values = {
        "irpef.brackets": [
            {"up_to_cents": None, "rate_pct": "23"},
        ],
        "irpef.detrazioni": {
            "self_employment": {
                "full_detraction_cents": 100,
                "full_income_limit_cents": 100,
                "phaseout_base_cents": 50,
                "first_phaseout_limit_cents": 200,
                "second_phaseout_limit_cents": 300,
            }
        },
        "irpef.high_income_interactions": {
            "max_supported_income_cents": 20_000_000,
            "above_limit_policy": "reject_until_reviewed",
        },
        "inps.gestione_separata": {
            "profile": "not_other_coverage_not_pensioner",
            "base": "professional_income_art53_comma1",
            "rate_pct": "26.07",
            "ivs_rate_pct": "25.00",
            "additional_rate_pct": "0.72",
            "iscro_rate_pct": "0.35",
            "ceiling_cents": 12_229_500,
            "irpef_deductible": True,
        },
    }
    statuses = {
        "irpef.brackets": "provisional",
        "irpef.detrazioni": "official_source_checked",
        "irpef.high_income_interactions": "official_source_checked",
        "inps.gestione_separata": "official_source_checked",
    }
    with pytest.raises(RulebookError, match="sourced non-provisional"):
        parse_tax_core_rules(2026, values, statuses)


def test_unknown_rule_status_cannot_be_activated() -> None:
    rules = load_tax_core_rules(2026)
    values = {
        "irpef.brackets": [
            {"up_to_cents": bracket.up_to_cents, "rate_pct": str(bracket.rate_pct)}
            for bracket in rules.irpef.brackets
        ],
        "irpef.detrazioni": {
            "self_employment": {
                "full_detraction_cents": 126_500,
                "full_income_limit_cents": 550_000,
                "phaseout_base_cents": 50_000,
                "first_phaseout_limit_cents": 2_800_000,
                "second_phaseout_limit_cents": 5_000_000,
            }
        },
        "irpef.high_income_interactions": {
            "max_supported_income_cents": 20_000_000,
            "above_limit_policy": "reject_until_reviewed",
        },
        "inps.gestione_separata": {
            "profile": "not_other_coverage_not_pensioner",
            "base": "professional_income_art53_comma1",
            "rate_pct": "26.07",
            "ivs_rate_pct": "25.00",
            "additional_rate_pct": "0.72",
            "iscro_rate_pct": "0.35",
            "ceiling_cents": 12_229_500,
            "irpef_deductible": True,
        },
    }
    statuses = {rule_id: "made_up_status" for rule_id in values}
    with pytest.raises(RulebookError, match="sourced non-provisional"):
        parse_tax_core_rules(2026, values, statuses)


def test_inps_component_rates_must_reconcile() -> None:
    values = {
        "irpef.brackets": [{"up_to_cents": None, "rate_pct": "23"}],
        "irpef.detrazioni": {
            "self_employment": {
                "full_detraction_cents": 126_500,
                "full_income_limit_cents": 550_000,
                "phaseout_base_cents": 50_000,
                "first_phaseout_limit_cents": 2_800_000,
                "second_phaseout_limit_cents": 5_000_000,
            }
        },
        "irpef.high_income_interactions": {
            "max_supported_income_cents": 20_000_000,
            "above_limit_policy": "reject_until_reviewed",
        },
        "inps.gestione_separata": {
            "profile": "not_other_coverage_not_pensioner",
            "base": "professional_income_art53_comma1",
            "rate_pct": "26.07",
            "ivs_rate_pct": "25.00",
            "additional_rate_pct": "0.72",
            "iscro_rate_pct": "0.34",
            "ceiling_cents": 12_229_500,
            "irpef_deductible": True,
        },
    }
    statuses = {rule_id: "official_source_checked" for rule_id in values}
    with pytest.raises(RulebookError, match="component rates"):
        parse_tax_core_rules(2026, values, statuses)
