# AGENTS.md: Ledgerino

Instructions for coding agents. Read this file, `DOMAIN.md`, and `SPEC.md` before changing anything.

## 1. Product

Ledgerino is a **single-user, local-first shadow ledger and cash planner** for one Italian freelance p.IVA in **regime ordinario**.

Its primary question is:

> **How much do I need to invoice and collect, and when, to remain cash positive after business costs and projected taxes?**

The main result is required **net professional fees**, excluding IVA, rivalsa, and bollo, with the corresponding gross invoice and expected collection month shown separately.

It also provides:

1. A forward cash calendar using actual receipts/payments and explicit forecasts.
2. Projected IVA, INPS, IRPEF, and addizionali, with their cash deadlines.
3. Required annual fees, average monthly fees, and month-by-month shortfalls.
4. A trace for every displayed calculation and an export for the commercialista.

It is **not** an official accounting system, electronic invoicing product, tax-return product, or source of tax advice. A precise result based on provisional rules is still a provisional result.

## 2. Scope

### In scope

- One person, one Italian p.IVA, one business, one currency (EUR).
- Manual entry of invoices, credit-note corrections when supported, partial receipts, expenses, payments, assets, and actual tax payments.
- Recurring and one-off forecast business costs.
- Optional owner-draw/personal-cash targets. These are cash requirements, **never business deductions**.
- Actual and forecast views that can be compared but never silently mixed.
- Gestione Separata only when selected or confirmed as an assumption; no hard-coded entitlement or applicability decision.
- Reviewed domestic invoices and the narrowly defined **EU B2B professional-services** case. Customer country, business/VAT status, service type, VAT treatment, and reporting fields are explicit.
- An optional **regime impatriati scenario** using sourced and professionally reviewed parameters; never an eligibility determination or an automatic INPS reduction.
- Optional PG-supplied aggregate taxable-income/credit inputs and dated manual tax-payment forecasts, without modelling their source.
- Tax-year projections and a cash horizon crossing a year boundary only when every required rule pack is available. A provisional following-year pack may explicitly carry values forward as assumptions.

### Out of scope until explicitly requested

- Automatic modelling of foreign employment, tax residence, foreign tax credits, Quadro RW, personal investments, or other income sources.
- Companies, employees, multiple users, authentication, and cloud services.
- Regime forfettario and automatic switching between tax regimes.
- Automatic impatriati eligibility assessment and unreviewed application of its benefit.
- Non-EU transactions, EU goods, foreign suppliers, reverse-charge purchases, and other cross-border VAT cases not in the reviewed EU B2B services pack.
- Automatic filing, VIES/Intrastat submission, F24 submission, official e-invoicing, and bank connectivity.
- OCR, PDF/XML ingestion, and migration of historical accounting data.
- A purchase optimizer or suggestions to spend money to save tax.

Do not quietly introduce these cases. Add a reviewed rule and tests first, or reject the input clearly.

## 3. Minimal stack and layout

- Python 3.12+.
- Streamlit for the UI; Streamlit native charts before adding a chart dependency.
- SQLite through the standard-library `sqlite3` module.
- Small numbered SQL migrations; no SQLModel, Alembic, or repository framework.
- Dataclasses and `Decimal` for engine types; PyYAML for rules.
- `pytest` and `ruff`; `uv` or a normal virtual environment.
- Standard-library CSV/ZIP export.

```text
ledgerino/
  AGENTS.md
  README.md                 # setup and current usable commands
  CHANGELOG.md              # SemVer release history
  requirements-dev.txt      # pinned verified development tool versions
  .streamlit/config.toml    # localhost binding and telemetry disabled
  DOMAIN.md                 # meaning of calculations and unresolved domain questions
  SPEC.md                   # scope, user stories, and acceptance criteria
  TRACEABILITY.md           # assumption/rule -> code -> test links
  traceability.yaml         # machine-checked traceability manifest
  rulebook.py               # I/O loader: YAML registry -> typed engine rules
  pyproject.toml
  rules/
    2026.yaml               # sourced parameters for one tax year
    2027.yaml               # sourced or explicitly provisional carried-forward parameters
    categories.yaml         # editable input suggestions, not legal conclusions
  engine/                   # pure Python: no I/O, clock, DB, or Streamlit
    money.py
    models.py
    rules.py                # typed/validated active rule parameters
    settings.py             # UI settings catalog, validation, confidence flags
    cashflow.py
    iva.py
    income_tax.py
    inps.py
    depreciation.py
    professional_income.py  # cash-basis income/expense recognition
    projection.py
    target.py               # solves required receipts/fees using full projections
    trace.py
  db/
    connection.py
    local.py                # local database path and initialization
    migrations.py
    repo.py                 # rows <-> engine inputs; no tax calculations
    settings.py             # settings persistence adapter
    export.py               # thin raw-table CSV export
    migrations/
      001_initial.sql
      002_owner_draws.sql
  app/
    Home.py                 # localized navigation shell
    i18n.py                 # translation catalogs and localized formatting
    ui.py                   # shared Streamlit language state/selector
    locales/
      it.yaml
      en.yaml
    pages/
      home.py               # localized overview
      1_Settings.py         # grouped toggles/menus with red-triangle flags
  tools/
    rules_audit.py          # offline validation and optional public-source checks
    traceability_audit.py   # validates doc/code/test/rule links
  tests/
    engine/
    db/
    golden/
```

Do not add dependencies or directories for possible future features.

## 4. Non-negotiable implementation rules

1. **No tax logic outside `engine/`.** UI, DB, export, and regulatory tools only collect, persist, or present data.
2. **Engine functions are pure and deterministic.** Prefer `(inputs, rules, assumptions) -> result`. Pass `as_of` and the planning horizon explicitly; never read the clock, randomness, files, network, or DB.
3. **Money is integer cents (`int`).** Rates and ratios are `Decimal`, parsed from quoted YAML strings. Never use binary floats for money or rates.
4. **Rounding is contextual.** Internal amounts retain cents. Filing/payment rounding is a named rule with its own policy and tests. Do not globally round every intermediate result to whole euros or pretend one rounding rule fits every output.
5. **Rules are versioned data.** Tax values, thresholds, rates, deadlines, eligibility conditions, coefficients, and filing-rounding policies belong in `rules/<year>.yaml`, not Python literals. Ordinary algorithm parameters are not tax rules.
6. **Every material result has a `Trace`.** A trace line identifies the formula, input references, rule IDs, and intermediate/final amounts. The target solver only needs to expose the final accepted projection, not every solver iteration.
7. **Actual and forecast are separate data.** Issued is not collected. A forecast invoice is not an issued invoice. Dashboard labels must make the selected basis obvious.
8. **No fake precision or silent defaults.** Missing material data produces a warning or an unsupported-case error, not a confident zero.
9. **No invented tax rules.** Unknown rules are placeholders tagged `TO_VERIFY` and excluded from claims of compliance. A calculation may load only rules whose status is at least `official_source_checked` and whose value/status structure passes the typed rule gate. `official_source_checked` still requires PG application review; provisional/null rules must raise before calculation.
10. **No silent legal choices.** IVA periodicity, EU place-of-supply treatment, impatriati eligibility/treatment, INPS regime, asset treatment, and similar choices are explicit assumptions with provenance. Impatriati never changes INPS or IVA without a separate reviewed rule. Zero other taxable income/credits requires explicit confirmation; missing is not zero.
11. **Unverified settings do not block planning.** They are selectable and persisted, but every value not marked `professional_confirmed` must carry a red-triangle indicator. Saving, selecting, or defaulting a value must never silently mark it verified.
12. **UI copy is bilingual.** Italian is the default and English is switchable. UI labels, descriptions, options, statuses, navigation, warnings, and errors must use the locale catalogs, not hardcoded page strings. Both catalogs must have identical keys.
13. **Privacy is the default.** Financial records and attachments never leave the machine. Optional regulatory checks request only public documents and are manually invoked. The Streamlit UI binds to localhost and disables usage telemetry.
14. **Keep the code boring.** Small modules, direct SQL, explicit conversions, and no speculative abstraction.
15. **Do not perform git mutations unless the user explicitly asks.**

## 5. Required accounting distinctions

Read `DOMAIN.md` for the exact definitions. In particular:

- **IVA timing and income-tax/INPS cash timing are different clocks.** Store document, registration, receipt, and payment dates where relevant; do not use one universal date.
- **Receipts may be partial.** Tax and cash models must use allocated receipt amounts and dates, not only an invoice `paid` flag.
- **Invoice issue month and collection month are different outputs.** An invoice expected to be paid next month cannot fix this month's cash shortfall.
- **Ritenuta is a tax credit, not an expense.** Customer cash withheld and tax burden must be shown separately.
- **Recoverable IVA is not income or an income-tax cost.** It is still a cash movement until settled. Non-recoverable IVA treatment requires a sourced rule.
- **Tax reserves are virtual allocations, not extra tax payments.** Never double-count a liability already paid or an amount already deducted from the cash balance.
- **Personal spending/owner drawings are not deductible business costs.**
- **Taxes paid, tax accrued, tax withheld, and cash available are different measures.** Name them precisely in code and UI.

## 6. Rules provenance and regulatory updates

Every material rule entry must contain:

- A stable rule ID and tax year/validity period.
- A value or an explicit placeholder.
- `status: provisional | official_source_checked | professional_confirmed`.
- Authority, document title/date, URL, section/page where possible, retrieval date, and notes.
- `TO_VERIFY` whenever the value or its application has not been checked.
- For an unverified following-year value, `provisional_reason: carried_forward_assumed_unchanged` plus the source-year rule ID. Copy values explicitly; do not use hidden YAML inheritance. Replace them when official following-year sources are reviewed.

The commercialista's confirmation concerns application to this user; it does not replace the official legal source.

The maintenance command is:

```text
python -m tools.rules_audit --year 2026
python -m tools.rules_audit --year 2026 --research-brief
```

It must be able to:

- Validate rule metadata and report provisional/stale/unreviewed items, including carried-forward values.
- Produce a research brief containing official authorities, source links, and questions for unresolved rules.
- Never infer a new legal value or automatically apply a rule change.

Keep it offline initially. Online retrieval/source-change detection is optional later work, not an MVP dependency; if added, it may retrieve only allowlisted public URLs after manual invocation.

Discovery should prioritize Normattiva, Gazzetta Ufficiale, Agenzia delle Entrate, INPS, and official Regione/Comune publications. Professional commentary may aid discovery but is not the final authority. Rule changes require a human-reviewed YAML diff and tests. For the first tax-engine review, obtain two or three commercialista-worked 2026-2027 examples and encode them as professionally confirmed fixtures without changing their expected values later.

## 7. Traceability contract

`TRACEABILITY.md` is the human-readable map from assumptions to code and executable checks. `traceability.yaml` is the machine-checked source for exact links. `python -m tools.traceability_audit` must pass.

1. Every material design assumption or enforced behavior gets a stable `A-NN` ID in both documents.
2. Every assumption is linked to exact documented symbols/paths and at least one executable check. A prose-only check is insufficient for an `enforced` assumption.
3. Every rule ID in every `rules/<year>.yaml` must belong to exactly one `RULE-*` group in `traceability.yaml`.
4. Rule groups start as `planned`, become `partial` only when structural scope is enforced, and become `enforced` only when the complete implementation and checks exist.
5. A `planned` group must not claim active code or tests. It must name the planned engine module and the checks required before activation.
6. Planned delivery assumptions (`A-NN`, status `planned`) likewise list planned modules and required tests; their status changes in the same change that adds those tests and implementation.
7. Tests are referenced by exact pytest node ID. Code references are importable symbols or documented file/marker references.
8. Documentation anchors and links must continue to contain the referenced ID; stale paths, symbols, test names, and unmapped rules fail the traceability command.

When adding a rule implementation, update its YAML metadata, group status/links, `TRACEABILITY.md`, `traceability.yaml`, the engine test, and any golden fixture in the same change. Do not weaken or delete a check merely to make the audit pass.

## 8. Calculation and target-solver requirements

The cash planner must expose both:

- **Cash trajectory:** opening cash plus dated inflows minus dated outflows.
- **Spendable cash:** cash trajectory minus unpaid projected tax/IVA reserves, with the configured safety buffer.

The required-invoicing calculation must:

1. Solve using repeated full projections, not a flat assumed tax rate or closed-form marginal shortcut.
2. Return required net professional fees and separately required customer collections.
3. Account for already issued/forecast work and its expected collection dates without double-counting it.
4. Use explicit collection-lag assumptions and show when issuing more now cannot fix an earlier cash gap.
5. Distinguish an average annual/monthly sustainable target from the month-by-month peak requirement.
6. Respect the configured horizon and require `spendable_cash >= safety_buffer` for the selected criterion; a positive December alone is insufficient if earlier months fail.
7. Increase its search bound deterministically, detect non-convergence, and report **no feasible solution found** rather than extrapolating indefinitely.
8. Use scalar bisection only after validating ordering assumptions for the chosen distribution; test early collections with later taxes and do not claim a universally unique optimum.
9. Support fixed manual PG tax forecasts only with a visible `non_reactive_tax_forecast` warning: additional invoicing cannot recalculate those fixed payments.
10. Explain whether a shortfall is caused by operating costs, taxes, owner draws, opening cash, or timing.

## 9. Tests

- Write engine tests before calculation implementations.
- Unit-test formulas independently from legal fixture review.
- Golden YAML cases contain inputs, explicit rule/assumption references, expected outputs, derivation notes, and a review status.
- `agent_estimate` fixtures are illustrative only. Never relabel them as professionally confirmed.
- Never change an existing professionally confirmed expected value merely to make code pass; stop and ask.
- Every official-source tax formula test must reference its rule ID and cite the source registry; generic arithmetic tests do not substitute for source-gated integration tests.
- Cover partial receipts, domestic versus supported EU B2B invoices, VIES/Intrastat deadlines, zero/negative positions, threshold boundaries, 2026-2027 carry-forward, month/year boundaries, rounding, separate acconti, unsupported cases, and missing assumptions.
- Test that baseline/impatriati scenarios differ only in reviewed direct-tax fields, and that manual versus calculated forecasts for the same liability cannot be combined.
- Useful invariants include row-order independence and, for a precisely defined tax measure, non-increasing tax when a deductible cost increases.
- Test the target solver against small hand-derived cases and verify that the returned target actually satisfies every required month when rerun through the full projection.
- Every enforced assumption/rule check referenced by `traceability.yaml` must run in the normal suite; planned checks must be converted to runnable pytest node IDs before their checkpoint is complete.
- The completion check is `python -m tools.traceability_audit && python -m tools.rules_audit --year 2026 && ruff check . && pytest -q`.

## 10. Workflow and definition of done

Work in the checkpoints in `SPEC.md`; stop for review at each checkpoint. Keep changes minimal and do not refactor unrelated code.

A task is done only when:

- Lint and relevant tests pass.
- Scope and unsupported cases match the documents.
- No tax logic exists outside `engine/`; no floats represent money/rates.
- New legal values have sources and review statuses.
- Every new displayed result is traceable and labelled with rule/assumption confidence.
- Every material assumption or rule group has an up-to-date record in `TRACEABILITY.md` and `traceability.yaml`, and the traceability audit passes.
- `DOMAIN.md` and `SPEC.md` are updated when behavior or scope changes.

The final report lists changes, tests/results, new `TO_VERIFY` items, assumptions made, unsupported cases, and questions for the user/commercialista.
