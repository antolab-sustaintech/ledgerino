# Ledgerino

Local-first shadow ledger and cash planner for one Italian freelance p.IVA in regime ordinario.

The product question is:

> How much do I need to invoice and collect, and when, to remain cash positive after costs and projected taxes?

Ledgerino is not an official accounting system, e-invoicing product, tax return, or source of tax advice.

## Current status

Checkpoints 0, 1A, 1B, 2A, 2B, and 2C are implemented. Only an overview and Settings UI exist so far. The current useful pieces are:

- SQLite ledger schema and raw CSV export.
- Deterministic pre-tax monthly cash calendar.
- Source-gated 2026 IRPEF and Gestione Separata calculations.
- Monthly/quarterly IVA liquidations with credit carry-forward.
- Cash-basis professional income and deductible-expense recognition from receipts and payments with an explicit component policy.
- IRPEF withholding-credit settlement separated from tax burden and INPS.
- Rule, traceability, and test audits.
- Bilingual Italian/English Streamlit shell with an overview and grouped settings page, red-triangle flags, review filters, and contextual helpers.

The full data-entry and projection UI is not built yet; the bilingual shell, overview, and Settings page are available. Run it with:

```bash
streamlit run app/Home.py
```

The local database defaults to `~/.ledgerino/ledgerino.sqlite3`; set `LEDGERINO_DB` to use another path. The app binds to `127.0.0.1`, disables Streamlit usage telemetry, and defaults to Italian with an English switch.

Read [`SPEC.md`](SPEC.md) for checkpoint status and scope, [`DOMAIN.md`](DOMAIN.md) for domain semantics, [`TRACEABILITY.md`](TRACEABILITY.md) for the assumption/rule-to-code-and-test map, and [`CHANGELOG.md`](CHANGELOG.md) for release history.

## Environment

No pyenv setup is required. Use any Python 3.12 or 3.13 installation. The project metadata in `pyproject.toml` is canonical; `requirements-dev.txt` only pins the currently verified development tool versions.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

Alternatively, without the pinned development file:

```bash
python -m pip install -e '.[dev]'
```

## Checks

```bash
python -m tools.traceability_audit
python -m tools.rules_audit --year 2026
python -m tools.rules_audit --year 2027 --research-brief
ruff format --check .
ruff check .
pytest -q
```

## Preview core direct taxes

This preview does not yet derive taxable income from ledger records and excludes IVA, addizionali, ritenute, acconti, and impatriati.

```bash
python - <<'PY'
from decimal import Decimal

from engine.money import format_eur, to_cents
from engine.projection import project_core_taxes
from rulebook import load_tax_core_rules

income = to_cents(Decimal(input("Annual professional taxable income (EUR): ")))
result = project_core_taxes(
    tax_year=2026,
    professional_taxable_income_cents=income,
    other_taxable_income_cents=0,
    tax_withheld_credits_cents=0,
    other_irpef_credits_cents=0,
    rules=load_tax_core_rules(2026),
)
print("INPS:        ", format_eur(result.inps.contribution_cents))
print("Net IRPEF:   ", format_eur(result.irpef.net_tax_cents))
print("Core taxes:  ", format_eur(result.total_estimated_taxes_cents))
for warning in result.warnings:
    print("-", warning)
PY
```
