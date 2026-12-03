# Changelog

All notable changes to Ledgerino are documented here.

This project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Version `0.1.0` is still under development; it will be dated when all initial checkpoints are complete. While the major version is zero, the public interface and persisted schema may still change between minor releases.

## [0.1.0] - Unreleased

### Added

- Local SQLite shadow ledger for invoices, invoice lines, partial receipts, expenses, expense payments, fixed-cost schedules, opening cash, owner draws, tax payments, scenarios, assumptions, and aggregate PG inputs.
- Exact integer-cent money primitives, contextual rounding helpers, immutable domain models, and explainable calculation traces.
- Numbered SQL migrations with ordering checks, checksums, and transactional application.
- Deterministic pre-tax monthly cash calendar with actual/forecast separation, inclusive recurrence expansion, short-month handling, and owner-draw tracking.
- Thin raw-table CSV ledger export.
- Source-gated 2026 tax rules with typed validation before calculation activation.
- Progressive 2026 IRPEF calculation, self-employment detrazione, and explicit rejection above the unreviewed high-income boundary.
- 2026 Gestione Separata professional contribution calculation with sourced rate and ceiling.
- Core direct-tax projection ordering INPS before IRPEF and deducting the INPS contribution from the IRPEF base.
- Monthly and quarterly IVA liquidations with output/input IVA, credit carry-forward, quarterly 1% interest, and nominal payment deadlines.
- Cash-basis professional income recognition from dated receipts, including partial-allocation reconciliation, withheld-tax income, and explicit invoice-component policy provenance.
- Cash-basis deductible-expense recognition from dated payments, including partial allocation, non-recoverable IVA policy, and stored deductibility percentages.
- Explicit loss reporting without unsupported offset or carry-forward behavior.
- Withholding-credit settlement against net IRPEF only, with separate tax burden, cash due, and excess-credit reporting.
- Ledger-to-core-tax composition that feeds derived taxable income and withholding credits into the INPS/IRPEF projection while preserving all review warnings.
- Structured rule audit with unresolved-rule reporting, research briefs, source metadata, and explicit carry-forward checks.
- Machine-checked traceability between assumptions, rules, code symbols, pytest nodes, and documentation anchors.
- Engine purity tests against clock, I/O, framework, network, filesystem, database, and binary-float access.
- Local Streamlit shell with Italian/English switching, translated navigation, overview metrics, and persisted language selection.
- Grouped settings page with compact toggles/menus, planning assumptions, contextual guidance, collapsed source notes, an unverified-only review filter, and red-triangle flags for unverified assumptions.
- Contextual helpers for IVA turnover eligibility, income-component inclusion, unsupported INPS profiles, unconfirmed impatriati, and planning summaries.
- Reproducible development setup through `pyproject.toml`, pinned `requirements-dev.txt`, and project documentation.

### Still to complete before 0.1.0

- INPS and IRPEF saldo/acconti calculations with payment dates.
- Regional and municipal addizionali, ritenute, credits, and baseline/impatriati scenarios.
- IVA December acconto, annual return, and F24 reconciliation.
- End-to-end tax liabilities and reserves in the cash calendar and required-invoicing solver.
- Complete data-entry, projection, and scenario UI; commercialista export packet.

### Security

- Local-first operation with no network access from the engine.
- Financial records remain in the local SQLite database and local CSV export.
- Rule audits operate offline; no customer or financial data is sent externally.

### Notes

- Ledgerino is not an official accounting system, e-invoicing product, tax return, or source of tax advice.
- Current 2026 tax calculations use `official_source_checked` rules but still require commercialista confirmation.
- Income component policy is caller-supplied and not yet a reviewed rule-pack value.
- No Streamlit UI, bank import, FatturaPA/PDF/OCR ingestion, required-invoicing solver, or official filing integration exists yet.
- Unsupported cross-border, credit-note, high-income, IVA acconto, refund, and reaction-timing cases fail explicitly or carry visible warnings.
