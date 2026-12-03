# TRACEABILITY.md: assumptions, rules, code, and checks

This document is the human-readable traceability contract for Ledgerino. The machine-readable companion is [`traceability.yaml`](traceability.yaml).

Run the checks after any implementation or documentation change:

```text
python -m tools.traceability_audit
python -m tools.rules_audit --year 2026
ruff check . && pytest -q
```

`tools.traceability_audit` fails if an assumption ID is missing from this document, a referenced Python symbol no longer exists, a test node is stale, or a rule-registry ID has no mapped implementation group.

## 1. Current implementation assumptions

These are assumptions already enforced by code. They are not tax-law conclusions.

### A-01 Exact money and no binary floats

- **Statement:** Monetary values use integer cents; percentages and rates use exact decimals. Binary floats are rejected at persistence and rule-validation boundaries.
- **Specification:** [`DOMAIN.md` §6](DOMAIN.md#6-rounding-and-trace), [`AGENTS.md` rule 3](AGENTS.md#4-non-negotiable-implementation-rules).
- **Code:** [`engine/money.py`](engine/money.py), [`engine/models.py`](engine/models.py), [`db/repo.py`](db/repo.py).
- **Checks:**
  - `pytest tests/engine/test_money.py::test_to_cents_rejects_floats_booleans_and_invalid_quantum`
  - `pytest tests/engine/test_money.py::test_format_eur_never_uses_binary_float`
  - `pytest tests/db/test_repository.py::test_scenarios_and_assumptions_upsert`

### A-02 Rounding is explicit and contextual

- **Statement:** Conversion to cents requires an explicit quantum and rounding mode; annual/filing contexts are not silently rounded like internal amounts.
- **Specification:** [`DOMAIN.md` §6](DOMAIN.md#6-rounding-and-trace).
- **Code:** `engine.money.to_cents`.
- **Checks:**
  - `pytest tests/engine/test_money.py::test_to_cents_rounds_half_up_and_accepts_exact_strings`
  - `pytest tests/engine/test_money.py::test_to_cents_requires_an_explicit_contextual_quantum`

### A-03 Actual and forecast remain distinct

- **Statement:** Actual/forecast provenance and document/payment state are separate dimensions. Actual receipts cannot settle forecast invoices.
- **Specification:** [`DOMAIN.md` §2](DOMAIN.md#2-core-terms), [`SPEC.md` US-2](SPEC.md#us-2-record-invoices-and-collections).
- **Code:** `engine.models.RecordType`, `engine.models.Invoice`, `db.repo.Repository.add_invoice`, `db.migrations.migrate`, `db/migrations/001_initial.sql::CREATE TABLE invoices`.
- **Checks:**
  - `pytest tests/engine/test_models.py::test_invoice_reconciles_components_and_requires_lines`
  - `pytest tests/db/test_repository.py::test_actual_receipt_cannot_settle_forecast_invoice`
  - `pytest tests/db/test_repository.py::test_sql_schema_rejects_invalid_actual_forecast_combinations`

### A-04 Receipts support partial allocation but never over-allocation

- **Statement:** One invoice may have several receipts. Allocated cash plus withheld tax cannot exceed the invoice total. A forecast receipt may be attached to an actual invoice.
- **Specification:** [`DOMAIN.md` §4](DOMAIN.md#4-documents-and-transactions).
- **Code:** `engine.models.Receipt`, `db.repo.Repository.add_receipt`.
- **Checks:**
  - `pytest tests/engine/test_models.py::test_receipt_must_allocate_a_positive_amount`
  - `pytest tests/db/test_repository.py::test_partial_and_forecast_receipts_are_supported`
  - `pytest tests/db/test_repository.py::test_receipt_cannot_over_allocate_invoice`

### A-05 EU B2B support requires explicit evidence

- **Statement:** The only supported foreign invoice case is EU B2B professional services with non-Italian EU country, business customer, VAT ID/status, reviewed treatment reference, and IVA nature codes. All other foreign cases are rejected.
- **Specification:** [`DOMAIN.md` §4](DOMAIN.md#eu-b2b-professional-services), [`SPEC.md` US-2](SPEC.md#us-2-record-invoices-and-collections).
- **Code:** `engine.models.EU_B2B_COUNTRY_CODES`, `db.repo.Repository._validate_invoice_scope`.
- **Checks:**
  - `pytest tests/db/test_repository.py::test_supported_eu_b2b_invoice_round_trip`
  - `pytest tests/db/test_repository.py::test_eu_b2b_requires_supported_customer_evidence`
  - `pytest tests/db/test_repository.py::test_eu_b2b_requires_treatment_rule_and_nature_codes`
  - `pytest tests/db/test_repository.py::test_domestic_treatment_rejects_foreign_customer`

### A-06 Credit notes are unsupported until designed

- **Statement:** The schema reserves a document kind, but persistence rejects credit notes rather than assigning guessed cash or VAT treatment.
- **Specification:** [`DOMAIN.md` §4](DOMAIN.md#invoice), [`SPEC.md` US-2](SPEC.md#us-2-record-invoices-and-collections).
- **Code:** `db.repo.Repository.add_invoice`.
- **Checks:**
  - `pytest tests/db/test_repository.py::test_credit_notes_are_explicitly_unsupported`

### A-07 Expense invoice and payment amounts reconcile

- **Statement:** Taxable amount plus IVA equals expense total; cumulative payments cannot exceed that total; actual payments cannot settle forecast expenses.
- **Specification:** [`DOMAIN.md` §4](DOMAIN.md#expense).
- **Code:** `engine.models.Expense`, `engine.models.ExpensePayment`, `db.repo.Repository.add_expense_payment`.
- **Checks:**
  - `pytest tests/db/test_repository.py::test_expense_round_trip_and_payment_limits`

### A-08 Manual PG tax forecasts are explicit alternatives

- **Statement:** Manual forecasts are dated, require a source note, and cannot masquerade as actual tax payments.
- **Specification:** [`DOMAIN.md` §2](DOMAIN.md#2-core-terms), [`SPEC.md` US-3](SPEC.md#us-3-record-costs-and-tax-payments).
- **Code:** `engine.models.TaxPayment`, `db.repo.Repository.add_tax_payment`.
- **Checks:**
  - `pytest tests/engine/test_models.py::test_tax_payment_distinguishes_actual_and_manual_forecast`
  - `pytest tests/db/test_repository.py::test_tax_payment_requires_manual_source_and_round_trips`

### A-09 Missing PG input is not confirmed zero

- **Statement:** Aggregate other-taxable-income/credit inputs preserve null versus explicitly reviewed zero.
- **Specification:** [`DOMAIN.md` §5](DOMAIN.md#irpef-and-addizionali), [`SPEC.md` US-1](SPEC.md#us-1-set-up-the-planning-position).
- **Code:** `engine.models.YearTaxInput`, `db.repo.Repository.set_year_tax_input`.
- **Checks:**
  - `pytest tests/engine/test_models.py::test_year_tax_input_preserves_missing_versus_explicit_zero`
  - `pytest tests/db/test_repository.py::test_year_tax_input_preserves_null_versus_reviewed_zero`

### A-10 Scenario values cannot smuggle binary rates

- **Statement:** Scenarios/assumptions use valid JSON, and nested float values are rejected in favour of integer cents or quoted decimals.
- **Specification:** [`AGENTS.md` rules 3 and 10](AGENTS.md#4-non-negotiable-implementation-rules), [`DOMAIN.md` §6](DOMAIN.md#6-rounding-and-trace).
- **Code:** `engine.models.Assumption`, `db.repo.Repository.set_assumption`.
- **Checks:**
  - `pytest tests/db/test_repository.py::test_scenarios_and_assumptions_upsert`

### A-11 Migrations are ordered, atomic, and tamper-evident

- **Statement:** Migration versions are contiguous; failed migrations are rolled back; checksums prevent silently editing an applied migration.
- **Specification:** [`AGENTS.md` §3](AGENTS.md#3-minimal-stack-and-layout).
- **Code:** `db.migrations.migrate`, `db.migrations.applied_migrations`, `db/connection.py`.
- **Checks:**
  - `pytest tests/db/test_migrations.py::test_initial_migration_creates_schema_and_is_idempotent`
  - `pytest tests/db/test_migrations.py::test_changed_migration_is_rejected`
  - `pytest tests/db/test_migrations.py::test_failed_migration_is_not_recorded`
  - `pytest tests/db/test_migrations.py::test_migration_versions_must_be_contiguous`

### A-12 Rules are validated as sourced data, not trusted metadata

- **Statement:** Registries reject unknown statuses, duplicated YAML keys, float values, incomplete citations for reviewed values, and incomplete rule metadata.
- **Specification:** [`AGENTS.md` §6](AGENTS.md#6-rules-provenance-and-regulatory-updates), [`DOMAIN.md` §9](DOMAIN.md#9-rules-registry-and-unresolved-questions).
- **Code:** `tools.rules_audit.load_registry`, `rules/2026.yaml::schema_version: 1`, `rules/2027.yaml::schema_version: 1`.
- **Checks:**
  - `pytest tests/tools/test_rules_audit.py::test_2026_and_2027_registries_cover_the_domain_placeholders`
  - `pytest tests/tools/test_rules_audit.py::test_registry_validation_rejects_float_values`
  - `pytest tests/tools/test_rules_audit.py::test_registry_validation_requires_complete_source_for_checked_rule`
  - `pytest tests/tools/test_rules_audit.py::test_registry_validation_rejects_duplicate_yaml_keys`
  - `python -m tools.rules_audit --year 2026`

### A-13 Carried-forward rules must point to a real source rule

- **Statement:** A provisional following-year value may only carry forward when it names a source year and existing source rule; no hidden inheritance is allowed.
- **Specification:** [`AGENTS.md` §6](AGENTS.md#6-rules-provenance-and-regulatory-updates), [`DOMAIN.md` §9](DOMAIN.md#9-rules-registry-and-unresolved-questions).
- **Code:** `tools.rules_audit.validate_carried_rules`.
- **Checks:**
  - `pytest tests/tools/test_rules_audit.py::test_carried_value_requires_valid_source_year_and_rule`

### A-14 Category defaults are unresolved suggestions

- **Statement:** The category registry cannot supply unverified deductibility or IVA percentages. It currently contains labels and research questions only.
- **Specification:** [`DOMAIN.md` §4](DOMAIN.md#expense), [`SPEC.md` US-3](SPEC.md#us-3-record-costs-and-tax-payments).
- **Code:** `tools.rules_audit.load_categories`, `rules/categories.yaml::schema_version: 1`.
- **Checks:**
  - `pytest tests/tools/test_rules_audit.py::test_category_registry_is_only_unfilled_suggestions`

### A-15 Every material result must be traceable

- **Statement:** Trace lines carry label, formula, amount, input references, rule references, and warnings.
- **Specification:** [`DOMAIN.md` §6](DOMAIN.md#6-rounding-and-trace).
- **Code:** `engine.trace.TraceLine`, `engine.trace.Trace`.
- **Checks:**
  - `pytest tests/engine/test_models.py::test_trace_preserves_order_and_warnings`

### A-16 The engine remains pure

- **Statement:** `engine/` contains no DB, Streamlit, YAML, network, filesystem, random, or clock access, and no binary float literals. Dates and horizons must be passed in by callers.
- **Specification:** [`AGENTS.md` rule 2](AGENTS.md#4-non-negotiable-implementation-rules), [`DOMAIN.md` §3](DOMAIN.md#3-dates-two-clocks-plus-cash-planning).
- **Code:** every module in [`engine/`](engine/), enforced by an AST scan.
- **Checks:**
  - `pytest tests/engine/test_purity.py::test_engine_has_no_io_clock_or_framework_imports`
  - `pytest tests/engine/test_purity.py::test_engine_does_not_call_the_clock_or_open_files`
  - `pytest tests/engine/test_purity.py::test_engine_has_no_binary_float_literals`

### A-17 Fixed-cost recurrence expansion is deterministic

- **Statement:** `once`, `monthly`, `quarterly`, and `yearly` schedules expand only inside the explicit horizon. Day 31 is clamped in shorter months, quarterly schedules are anchored to the start month, schedule end dates and horizons are inclusive, and occurrences never precede the start date.
- **Specification:** [`DOMAIN.md` §4](DOMAIN.md#fixed-cost-schedule), [`SPEC.md` Checkpoint 1B](SPEC.md#checkpoint-1b-cash-events-and-pre-tax-calendar).
- **Code:** `engine.cashflow.expand_fixed_cost_schedule`, `engine.cashflow.build_cash_events`.
- **Checks:**
  - `pytest tests/engine/test_cashflow.py::test_monthly_day_31_clamps_short_month_and_leap_year`
  - `pytest tests/engine/test_cashflow.py::test_quarterly_expands_from_start_month`
  - `pytest tests/engine/test_cashflow.py::test_yearly_respects_month_day_end_date_and_horizon`
  - `pytest tests/engine/test_cashflow.py::test_once_and_out_of_horizon_schedules`
  - `pytest tests/engine/test_cashflow.py::test_schedule_expansion_is_row_order_invariant`
  - `pytest tests/engine/test_purity.py::test_engine_has_no_io_clock_or_framework_imports`

### A-18 Pre-tax cash calendar preserves provenance and cash timing

- **Statement:** Receipts and payments are placed on cash dates, actual and forecast totals remain separable, partial receipts are respected, issue date is not treated as collection date, owner draws are non-deductible cash outflows, and every opening cash balance must be explicit.
- **Specification:** [`DOMAIN.md` §7](DOMAIN.md#7-cash-model), [`SPEC.md` US-4](SPEC.md#us-4-see-the-monthly-cash-trajectory).
- **Code:** `engine.cashflow.build_cash_events`, `engine.cashflow.build_monthly_cash_calendar`, `engine.cashflow.CashCalendar`, `engine.models.OwnerDraw`.
- **Checks:**
  - `pytest tests/engine/test_cashflow.py::test_calendar_separates_actual_and_forecast_records`
  - `pytest tests/engine/test_cashflow.py::test_partial_receipts_use_collection_dates_not_invoice_issue_date`
  - `pytest tests/engine/test_cashflow.py::test_withheld_tax_is_not_customer_cash`
  - `pytest tests/engine/test_cashflow.py::test_actual_tax_uses_payment_date_and_manual_forecast_uses_due_date`
  - `pytest tests/engine/test_cashflow.py::test_owner_draws_reduce_cash_and_are_not_expense_payments`
  - `pytest tests/engine/test_cashflow.py::test_calendar_includes_empty_months_and_year_boundary`
  - `pytest tests/engine/test_cashflow.py::test_calendar_is_row_order_invariant`
  - `pytest tests/engine/test_cashflow.py::test_calendar_requires_explicit_consistent_opening_cash`
  - `pytest tests/engine/test_cashflow.py::test_calendar_trace_contains_totals_and_pre_tax_warning`
  - `pytest tests/db/test_repository.py::test_owner_draw_round_trip_is_cash_only`

### A-21 CSV export is a thin raw-table serialization

- **Statement:** Ledger export writes stored rows and headers only; it performs no calculations, no tax projection, and no hidden transformation.
- **Specification:** [`DOMAIN.md` §12](DOMAIN.md#12-csv-ledger-export), [`SPEC.md` US-9](SPEC.md#us-9-export-and-back-up).
- **Code:** `db.export.export_ledger_csv`, `db.export.LEDGER_TABLES`.
- **Checks:**
  - `pytest tests/db/test_export.py::test_export_ledger_csv_is_a_thin_table_serialization`

### A-22 Active tax rules must pass a source gate

- **Statement:** Calculations accept only non-provisional, sourced rules with valid internal structure. A null or provisional required rule raises before producing a result.
- **Specification:** [`DOMAIN.md` §9](DOMAIN.md#9-rules-registry-and-unresolved-questions), [`SPEC.md` Checkpoint 2A](SPEC.md#checkpoint-2a-core-direct-tax-rules-and-formulas).
- **Code:** `engine.rules.parse_tax_core_rules`, `rulebook.load_tax_core_rules`.
- **Checks:**
  - `pytest tests/engine/test_rules.py::test_official_2026_core_rules_load_from_registry`
  - `pytest tests/engine/test_rules.py::test_unfilled_2027_rules_cannot_be_activated`
  - `pytest tests/engine/test_rules.py::test_provisional_rules_cannot_be_activated`
  - `pytest tests/engine/test_rules.py::test_unknown_rule_status_cannot_be_activated`
  - `pytest tests/engine/test_rules.py::test_inps_component_rates_must_reconcile`

### A-23 IRPEF core calculation

- **Statement:** 2026 progressive IRPEF uses official brackets, the self-employment detrazione uses sourced band parameters, and calculations round explicitly to integer cents. Income above EUR 200,000 is rejected until the 2026 sterilisation mechanism is reviewed.
- **Specification:** [`DOMAIN.md` §5](DOMAIN.md#irpef-and-addizionali), [`SPEC.md` Checkpoint 2A](SPEC.md#checkpoint-2a-core-direct-tax-rules-and-formulas).
- **Code:** `engine.income_tax.calculate_irpef`, `engine.income_tax.calculate_self_employment_detrazione`.
- **Checks:**
  - `pytest tests/engine/test_income_tax.py::test_irpef_brackets_and_detrazione`
  - `pytest tests/engine/test_income_tax.py::test_self_employment_detrazione_bands`
  - `pytest tests/engine/test_income_tax.py::test_irpef_rejects_high_income_until_sterilisation_is_reviewed`
  - `pytest tests/engine/test_income_tax.py::test_irpef_trace_identifies_brackets_and_detrazione`

### A-24 INPS Gestione Separata core calculation

- **Statement:** The 2026 professional rate applies to professional income capped by the official ceiling. Pending professional confirmation is surfaced as a warning.
- **Specification:** [`DOMAIN.md` §5](DOMAIN.md#inps).
- **Code:** `engine.inps.calculate_inps`.
- **Checks:**
  - `pytest tests/engine/test_inps.py::test_inps_rate_and_ceiling`
  - `pytest tests/engine/test_inps.py::test_inps_rejects_negative_income`
  - `pytest tests/engine/test_inps.py::test_inps_trace_mentions_pension_rights`

### A-25 Core projection ordering and scope

- **Statement:** Core projection calculates INPS before IRPEF, deducts the INPS contribution from the IRPEF base, and explicitly warns that addizionali, ritenute, credits, acconti, and cash reserves are not included.
- **Specification:** [`DOMAIN.md` §5](DOMAIN.md#inps), [`SPEC.md` Checkpoint 2A](SPEC.md#checkpoint-2a-core-direct-tax-rules-and-formulas).
- **Code:** `engine.projection.project_core_taxes`, `engine.projection.CoreTaxProjection`.
- **Checks:**
  - `pytest tests/engine/test_projection.py::test_core_projection_deducts_inps_from_irpef_base`
  - `pytest tests/engine/test_projection.py::test_core_projection_includes_pg_supplied_other_income`
  - `pytest tests/engine/test_projection.py::test_core_projection_surfaces_scope_and_review_warnings`
  - `pytest tests/engine/test_projection.py::test_projection_rejects_high_income_above_reviewed_boundary`

### A-26 IVA period liquidation and credit carry-forward

- **Statement:** Supported IVA movements use invoice issue date for sales and expense document date for purchases; recoverable input IVA is explicit; debits consume prior credits before carry-forward; quarterly interest uses the sourced 1%; deadlines are nominal because holiday extension is unsupported.
- **Specification:** [`DOMAIN.md` §5](DOMAIN.md#iva), [`SPEC.md` Checkpoint 2B](SPEC.md#checkpoint-2b-iva-period-calculations).
- **Code:** `engine.rules.parse_iva_rules`, `engine.iva.build_iva_movements`, `engine.iva.calculate_iva`, `engine.iva.IvaProjection`, `rulebook.load_iva_rules`.
- **Checks:**
  - `pytest tests/engine/test_iva_rules.py::test_official_2026_iva_rules_load`
  - `pytest tests/engine/test_iva_rules.py::test_unfilled_2027_iva_rules_cannot_be_activated`
  - `pytest tests/engine/test_iva.py::test_supported_invoice_and_expense_build_sourced_movements`
  - `pytest tests/engine/test_iva.py::test_build_movements_filters_actual_and_forecast`
  - `pytest tests/engine/test_iva.py::test_eu_b2b_invoice_with_no_iva_creates_no_output_iva`
  - `pytest tests/engine/test_iva.py::test_missing_iva_timing_date_is_rejected`
  - `pytest tests/engine/test_iva.py::test_monthly_liquidation_carries_credit`
  - `pytest tests/engine/test_iva.py::test_quarterly_liquidation_applies_interest_and_deadlines`
  - `pytest tests/engine/test_iva.py::test_opening_credit_reduces_debit_without_refund`
  - `pytest tests/engine/test_iva.py::test_inconsistent_movement_period_is_rejected`
  - `pytest tests/engine/test_iva.py::test_periodicity_eligibility_must_be_explicitly_confirmed`
  - `pytest tests/engine/test_iva.py::test_negative_opening_credit_is_rejected`

### A-27 Cash-basis professional income and deductible expenses

- **Statement:** Revenue is recognized on receipt dates, with invoice components allocated pro-rata across partial receipts and reconciled exactly at full collection. Expenses are recognized on payment dates, include only the caller-approved cost components, and apply the stored deductible percentage. Withheld tax counts as professional income, not cash. Loss treatment is unsupported and taxable income is floored at zero.
- **Specification:** [`DOMAIN.md` §4](DOMAIN.md#cash-basis-professional-income-and-expenses), [`SPEC.md` Checkpoint 2C](SPEC.md#checkpoint-2c-cash-basis-professional-income).
- **Code:** `engine.professional_income.CashBasisIncomePolicy`, `engine.professional_income.calculate_professional_income`, `engine.professional_income.ProfessionalIncomeProjection`.
- **Checks:**
  - `pytest tests/engine/test_professional_income.py::test_income_policy_provenance_is_surfaced`
  - `pytest tests/engine/test_professional_income.py::test_full_receipt_recognizes_fee_and_withheld_tax_as_income`
  - `pytest tests/engine/test_professional_income.py::test_partial_receipts_allocate_fee_pro_rata_and_sum_exactly`
  - `pytest tests/engine/test_professional_income.py::test_income_component_policy_controls_cassa_and_bollo`
  - `pytest tests/engine/test_professional_income.py::test_prior_period_receipt_is_used_for_allocation_but_not_current_income`
  - `pytest tests/engine/test_professional_income.py::test_forecast_records_are_excluded_until_enabled`
  - `pytest tests/engine/test_professional_income.py::test_deductible_expense_handles_nonrecoverable_iva_and_partial_payments`
  - `pytest tests/engine/test_professional_income.py::test_nonrecoverable_iva_policy_changes_deductible_cost`
  - `pytest tests/engine/test_professional_income.py::test_income_and_expense_totals_are_order_independent`
  - `pytest tests/engine/test_professional_income.py::test_loss_is_reported_separately_and_floored_at_zero`
  - `pytest tests/engine/test_professional_income.py::test_asset_treatment_and_draft_invoice_receipts_are_rejected`
  - `pytest tests/engine/test_professional_income.py::test_unknown_invoice_or_expense_is_rejected`

### A-28 Ledger-to-core-tax composition

- **Statement:** Cash-basis taxable income from stored ledger records is passed into the core INPS/IRPEF projection. The composition preserves both the income-policy provenance warning and the tax-rule review warnings.
- **Specification:** [`DOMAIN.md` §4](DOMAIN.md#cash-basis-professional-income-and-expenses), [`SPEC.md` Checkpoint 2C](SPEC.md#checkpoint-2c-cash-basis-professional-income).
- **Code:** `engine.projection.project_ledger_core_taxes`, `engine.projection.LedgerCoreProjection`.
- **Checks:**
  - `pytest tests/engine/test_ledger_projection.py::test_ledger_cash_basis_income_feeds_core_tax_projection`

### A-29 IRPEF credit settlement

- **Statement:** Tax withheld on recognized receipts and explicit PG-supplied IRPEF credits reduce only net IRPEF. They do not reduce INPS. Excess credit is reported separately; refund/offset behaviour is unsupported. Tax burden and cash due before acconti are separate fields.
- **Specification:** [`DOMAIN.md` §5](DOMAIN.md#irpef-and-addizionali), [`SPEC.md` Checkpoint 2C](SPEC.md#checkpoint-2c-cash-basis-professional-income).
- **Code:** `engine.professional_income.ProfessionalIncomeProjection.tax_withheld_credits_cents`, `engine.projection.project_core_taxes`, `engine.projection.CoreTaxProjection.total_cash_due_before_acconti_cents`.
- **Checks:**
  - `pytest tests/engine/test_professional_income.py::test_full_receipt_recognizes_fee_and_withheld_tax_as_income`
  - `pytest tests/engine/test_projection.py::test_withheld_credits_reduce_irpef_balance_but_not_inps`
  - `pytest tests/engine/test_projection.py::test_irpef_credit_excess_is_reported_not_offset_against_inps`
  - `pytest tests/engine/test_ledger_projection.py::test_ledger_cash_basis_income_feeds_core_tax_projection`

### A-30 Settings and unverified-assumption flags

- **Statement:** User choices are not blockers. They are stored as explicit settings with review status; every setting that is not professionally confirmed shows a red-triangle marker. Choosing a value never silently upgrades its verification status.
- **Specification:** [`DOMAIN.md` §11](DOMAIN.md#11-settings-and-confidence-flags), [`SPEC.md` US-1](SPEC.md#us-1-set-up-the-planning-position).
- **Code:** `engine.settings.SETTINGS_CATALOG`, `engine.settings.SettingState.red_flag`, `engine.settings.income_policy_from_settings`, `app/pages/1_Settings.py`, `app/Home.py`.
- **Checks:**
  - `pytest tests/engine/test_settings.py::test_catalog_keys_are_unique_and_every_default_is_unverified`
  - `pytest tests/engine/test_settings.py::test_review_status_and_red_flags`
  - `pytest tests/engine/test_settings.py::test_income_policy_maps_settings_and_preserves_red_status`
  - `pytest tests/tools/test_settings_ui.py::test_settings_page_exposes_flagged_toggles_and_selects`
  - `pytest tests/tools/test_settings_ui.py::test_settings_form_saves_and_clears_a_red_flag`

### A-31 Settings persistence

- **Statement:** Settings persist in the local assumptions table as validated JSON, can be isolated by scenario, and the Streamlit app binds only to localhost with usage telemetry disabled.
- **Specification:** [`DOMAIN.md` §11](DOMAIN.md#11-settings-and-confidence-flags), [`SPEC.md` US-1](SPEC.md#us-1-set-up-the-planning-position).
- **Code:** `db.settings.load_settings`, `db.settings.save_settings`, `db.local.database_path`, `db.local.open_local_database`, `.streamlit/config.toml`.
- **Checks:**
  - `pytest tests/db/test_db_settings.py::test_settings_default_to_unverified_and_round_trip`
  - `pytest tests/db/test_db_settings.py::test_invalid_stored_setting_is_rejected`
  - `pytest tests/db/test_db_settings.py::test_settings_are_isolated_by_scenario`
  - `pytest tests/db/test_db_settings.py::test_database_path_can_be_overridden`
  - `pytest tests/tools/test_settings_ui.py::test_settings_page_exposes_flagged_toggles_and_selects`

### A-32 Bilingual UI shell

- **Statement:** The Streamlit shell defaults to Italian, can switch to English, persists the selection in session/query parameters, and translates navigation, page headings, groups, setting labels/help, options, and review statuses from complete key-identical catalogs.
- **Specification:** [`SPEC.md` US-1](SPEC.md#us-1-set-up-the-planning-position).
- **Code:** `app.i18n.Translator`, `app.i18n.translation_keys`, `app.ui.render_language_selector`, `app/Home.py`, `app/locales/it.yaml`, `app/locales/en.yaml`.
- **Checks:**
  - `pytest tests/app/test_i18n.py::test_language_catalogs_have_identical_keys`
  - `pytest tests/app/test_i18n.py::test_every_setting_and_option_has_translations`
  - `pytest tests/app/test_i18n.py::test_translation_formatting_and_normalization`
  - `pytest tests/tools/test_settings_ui.py::test_language_switch_translates_the_shell`

### A-33 Settings helpers

- **Statement:** Settings provide non-mutating contextual helpers: quarterly IVA turnover comparison using the sourced threshold, current income-component inclusion summary, unsupported INPS-profile warning, unconfirmed-impatriati warning, and planning summary.
- **Specification:** [`SPEC.md` US-1](SPEC.md#us-1-set-up-the-planning-position).
- **Code:** `app.pages.1_Settings.render_group_helper`, `rulebook.load_iva_rules`.
- **Checks:**
  - `pytest tests/tools/test_settings_ui.py::test_iva_turnover_helper_reports_threshold_information`

## 2. Planned delivery assumptions

These assumptions are documented but **not yet enforced**. They must be added to code and executable checks before their checkpoint is considered complete.

### A-19 Required-invoicing solving uses full projections and reports infeasibility

- **Planned statement:** The solver reruns the full tax and cash projection for candidates, respects every-month buffer criteria and collection lag, separates net fees from collections, and never substitutes a flat tax rate or arbitrary large result.
- **Specification:** [`DOMAIN.md` §8](DOMAIN.md#8-required-invoicing-model), [`SPEC.md` US-6](SPEC.md#us-6-calculate-required-invoicing).
- **Planned code:** `engine/target.py`.
- **Checks required before completion:**
  - Returned target independently reruns and satisfies every required month.
  - Early invoice issue with later collection cannot fix an earlier gap.
  - Early collections/later taxes and ordering assumptions.
  - Non-convergence and infeasibility results.
  - Fixed manual forecasts carry `non_reactive_tax_forecast`.
  - Baseline and impatriati targets remain comparable.

### A-20 Impatriati changes only reviewed direct-tax fields

- **Planned statement:** Impatriati is a scenario switch, not an eligibility decision. It changes only reviewed IRPEF/addizionali treatment and never INPS/IVA unless a separate rule explicitly says so.
- **Specification:** [`DOMAIN.md` §5](DOMAIN.md#regime-impatriati-scenario), [`SPEC.md` US-5](SPEC.md#us-5-project-taxes).
- **Planned code:** `engine/income_tax.py`, `engine/projection.py`.
- **Checks required before completion:**
  - Professionally confirmed baseline and impatriati fixtures.
  - Same ledger inputs produce identical INPS and IVA amounts.
  - Only reviewed direct-tax base fields differ.
  - Selecting the scenario does not record eligibility as confirmed.
  - A disabled/unsupported scenario does not silently apply a benefit.

## 3. Rule-registry groups and future checks

Six 2026 rules are now `official_source_checked`: IRPEF brackets, self-employment detrazione, high-income boundary rejection, Gestione Separata, IVA periodicity/deadlines, and IVA credit carry-forward. The IRPEF/INPS rules feed the core direct-tax slice; the IVA rules feed IVA liquidations. They remain pending commercialista confirmation. All other 2026 rules and all 2027 rules remain null/provisional.

Status meanings:

- `planned`: no calculation exists; the placeholder is only validated as data.
- `partial`: structural scope/evidence is enforced or a reviewed subset is active, but the legal calculation remains incomplete.
- `enforced`: the stated assumption/rule is currently enforced by code and tests.

| Group | Rule IDs | Status | Planned implementation | Required before activation |
|---|---|---|---|---|
| `RULE-IRPEF` | `irpef.brackets`, `irpef.detrazioni`, `irpef.deductions_and_limits`, `irpef.high_income_interactions` | partial | `engine/income_tax.py` | Brackets/detrazione active from official sources; PG worked examples, high-income sterilisation or continued rejection, remaining deductions, and `professionally_confirmed` fixtures pending |
| `RULE-ADDIZIONALI` | `addizionali.regional`, `addizionali.municipal` | planned | `engine/income_tax.py` | Official Regione/Comune sources; zero, threshold, and acconto tests |
| `RULE-INPS` | `inps.gestione_separata`, `inps.saldo_and_acconti` | partial | `engine/inps.py` | Professional rate/ceiling active from INPS circ. 8/2026; personal applicability, saldo/acconti, and PG confirmation pending |
| `RULE-IVA` | `iva.periodicity_and_deadlines`, `iva.credit_carry_forward_or_refund`, `iva.december_acconto`, `iva.rounding_and_payment` | partial | `engine/iva.py` | Period, credit, interest, and nominal-deadline tests active; PG timing/eligibility confirmation, December acconto, refunds, payment rounding, and actual F24 reconciliation pending |
| `RULE-INVOICE-COMPONENTS` | `ritenuta.applicability_and_base`, `cassa_rivalsa.applicability_and_base`, `bollo.domestic_applicability` | partial | `engine/projection.py`, `engine/income_tax.py` | Explicit component policy and withholding-credit reconciliation active; official applicability/base review and PG confirmation pending |
| `RULE-EU-B2B` | `eu_b2b_services.treatment`, `eu_b2b_services.bollo`, `eu_b2b_services.reporting` | partial | `engine/iva.py`, `engine/deadlines.py` | Legal place-of-supply, nature/bollo, VIES/Intrastat sources; domestic/EU ledger scope tests already exist |
| `RULE-EXPENSES` | `expenses.category_treatment` | planned | `engine/projection.py`, `engine/depreciation.py` | Sourced per-category treatment; cap/mixed-use/private-use tests; category defaults cannot imply deductibility |
| `RULE-ASSETS` | `assets.immediate_expensing`, `assets.depreciation` | planned | `engine/depreciation.py` | Sourced thresholds/coefficients; first-year, non-recoverable IVA, use-date, and multi-year tests |
| `RULE-ACCONTI` | `acconti.irpef_addizionali` | planned | `engine/income_tax.py`, `engine/projection.py` | Separate IVA/INPS/direct acconto mechanics; first/subsequent-year and June/November cash-date tests |
| `RULE-IRAP` | `irap.applicability` | planned | `engine/income_tax.py` | Professional confirmation and an explicit zero/non-zero applicability test |
| `RULE-IMPATRIATI` | `impatriati.eligibility`, `impatriati.direct_tax_treatment` | planned | `engine/income_tax.py` | PG eligibility confirmation; separate baseline/impatriati scenario tests; proof that INPS/IVA are unchanged absent a separate rule |

### Cross-cutting registry checks

`RULE-REGISTRY` is an enforced process requirement rather than a tax rule. It is implemented by `tools.rules_audit.load_registry` and checked by:

- `pytest tests/tools/test_rules_audit.py::test_2026_and_2027_registries_cover_the_domain_placeholders`
- `python -m tools.traceability_audit`
- `python -m tools.rules_audit --year 2027 --research-brief`

## 4. Non-negotiable change procedure

When code changes an assumption or activates a tax rule:

1. Add/update its ID and statement in this document.
2. Add or update the corresponding entry in `traceability.yaml`.
3. Add a failing test/check before implementation.
4. Reference the exact test in both the document and manifest.
5. For tax rules, populate source metadata, set `to_verify: false`, remove unresolved status, and update the rule-group status.
6. Run `python -m tools.traceability_audit`, `python -m tools.rules_audit --year <year>`, `ruff check .`, and `pytest -q`.

A feature is not complete while its assumption/rule ID has no code link and executable check, or while a `planned` rule group claims to be enforced.
