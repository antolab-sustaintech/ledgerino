import pytest

from engine.projection import CoreProjectionError, project_core_taxes
from rulebook import load_tax_core_rules


@pytest.fixture(scope="module")
def rules():
    return load_tax_core_rules(2026)


def test_core_projection_deducts_inps_from_irpef_base(rules) -> None:
    result = project_core_taxes(
        tax_year=2026,
        professional_taxable_income_cents=1_000_000,
        other_taxable_income_cents=0,
        rules=rules,
    )
    assert result.inps.contribution_cents == 260_700
    assert result.irpef.taxable_income_cents == 739_300
    assert result.irpef.gross_tax_cents == 170_039
    assert result.irpef.calculated_detrazione_cents == 120_064
    assert result.irpef.net_tax_cents == 49_975
    assert result.total_estimated_taxes_cents == 310_675


def test_core_projection_includes_pg_supplied_other_income(rules) -> None:
    result = project_core_taxes(
        tax_year=2026,
        professional_taxable_income_cents=1_000_000,
        other_taxable_income_cents=500_000,
        rules=rules,
    )
    assert result.irpef.taxable_income_cents == 1_239_300
    assert result.total_estimated_taxes_cents > 310_675


def test_core_projection_surfaces_scope_and_review_warnings(rules) -> None:
    result = project_core_taxes(
        tax_year=2026,
        professional_taxable_income_cents=1_000_000,
        other_taxable_income_cents=0,
        rules=rules,
    )
    assert any("addizionali" in warning for warning in result.warnings)
    assert any("Ritenute" in warning for warning in result.warnings)
    assert any("No estimated unpaid-tax reserve" in warning for warning in result.warnings)
    assert any("pension rights" in warning for warning in result.warnings)
    assert any("professional confirmation" in warning for warning in result.warnings)
    assert any("payment dates" in warning for warning in result.trace.warnings)


def test_projection_rejects_year_mismatch(rules) -> None:
    with pytest.raises(CoreProjectionError, match="does not match"):
        project_core_taxes(
            tax_year=2027,
            professional_taxable_income_cents=0,
            other_taxable_income_cents=0,
            rules=rules,
        )


def test_projection_rejects_negative_taxable_income(rules) -> None:
    with pytest.raises(CoreProjectionError, match="non-negative"):
        project_core_taxes(
            tax_year=2026,
            professional_taxable_income_cents=-1,
            other_taxable_income_cents=0,
            rules=rules,
        )


def test_projection_rejects_high_income_above_reviewed_boundary(rules) -> None:
    with pytest.raises(CoreProjectionError, match="high-income"):
        project_core_taxes(
            tax_year=2026,
            professional_taxable_income_cents=rules.irpef.max_supported_income_cents + 1,
            other_taxable_income_cents=0,
            rules=rules,
        )
