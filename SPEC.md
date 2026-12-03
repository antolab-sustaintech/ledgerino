# SPEC.md: Ledgerino product specification

## 1. Product goal

For one Italian freelance p.IVA in regime ordinario, answer:

> Given opening cash, existing work, fixed and one-off costs, collection timing, and projected taxes, how much must I invoice and collect to remain cash positive?

The primary screen should make these answers visible without interpretation:

- Am I above my safety buffer in every month?
- If not, which month fails first and by how much?
- What annual/remaining-period **net fees** are required?
- What is the average monthly target and the highest monthly requirement?
- When must those invoices be issued and collected?
- Which assumptions and unconfirmed rules affect the answer?

The product provides estimates and planning support, not official accounting or tax advice.

## 2. Design principles

1. Cash timing is as important as annual tax arithmetic.
2. Net professional fees are the primary target; gross invoice amount is secondary.
3. Actual data and forecasts remain visibly separate.
4. Every material number is source-backed and traceable.
5. Unsupported cases fail clearly rather than receive generic treatment.
6. Manual entry and CSV export come before ingestion and automation.
7. No feature sends user financial data to an external service.
8. Every material assumption and tax-rule group has a stable ID, documented implementation link, and executable check. Prose alone is not verification.

## 3. User stories and acceptance criteria

### US-1: Set up the planning position

As the user, I enter my opening business cash, safety buffer, planning horizon, tax year, personal tax assumptions, and optional owner-draw target.

**Acceptance criteria**

- Opening balances and prior IVA/tax credits or liabilities are dated and distinguish actual from estimated amounts.
- INPS regime and IVA periodicity are not silently selected.
- Personal/owner cash targets are excluded from deductible business costs.
- For calculated years, `other_taxable_income_cents` and `other_credits_cents` are explicit PG-reviewed inputs when needed; zero means confirmed no relevant adjustment, never a silent omission.
- The user can select a manual-PG forecast mode for a multi-source tax year without modelling employment/residence.
- The impatriati scenario is selectable only with sourced parameters; eligibility remains a professional decision.
- A horizon requiring an unavailable tax-year rule pack is rejected clearly. Explicit provisional carry-forward values remain visibly provisional.
- Setup displays material provisional and professionally unconfirmed assumptions.
- Settings are toggles, menus, or explicit text inputs. Any status other than professionally confirmed is marked with a red triangle.
- Unverified settings remain usable for exploratory calculations; they do not block progress and are never silently promoted.
- Settings persist locally and can be overridden per scenario; the app binds to localhost and disables telemetry.
- Settings cover IVA periodicity/eligibility/credit handling, INPS profile/applicability, income component policy, addizionali, acconto methods, impatriati parameters, and planning assumptions.
- The UI defaults to Italian and offers an English switch for navigation, page copy, settings, options, and verification statuses.
- Settings are presented by group with collapsed source notes, an unverified-only filter, summary counts, and contextual guidance.

### US-2: Record invoices and collections

As the user, I enter invoices, their supported VAT lines and components, and one or more receipts per invoice.

**Acceptance criteria**

- Invoice issue and receipt dates are independent.
- Domestic and reviewed EU B2B professional-services invoices are supported. EU records require customer country, business/VAT status, service type, sourced VAT treatment, and any applicable bollo/reporting fields.
- EU cases without required evidence or beyond the reviewed service place-of-supply rule are rejected; non-EU, goods, and foreign-purchase cases are unsupported.
- VIES/Intrastat obligations can be tracked as deadlines but are never submitted automatically.
- Partial receipts are supported and total allocated receipts are shown.
- Ritenuta withheld is shown separately from tax expense and from cash received.
- Required net fees, total invoice amount, amount withheld, and cash received reconcile.
- Actual documents and forecast documents cannot be confused.
- Unsupported VAT natures and invalid/over-allocated receipts are rejected.
- Deleting or editing an actual document requires an explicit UI action; exports preserve the data needed to understand it.

### US-3: Record costs and tax payments

As the user, I enter actual and forecast business costs, recurring fixed-cost schedules, asset information when relevant, actual tax payments, and optional dated manual PG tax forecasts.

**Acceptance criteria**

- Gross cash payment, recoverable IVA, deductible amount, and asset treatment are distinct.
- Category defaults are editable, sourced suggestions with a review status.
- `once`, `monthly`, `quarterly`, and `yearly` schedules expand deterministically inside the selected horizon.
- Actual tax payments reduce remaining liabilities once and cash once.
- Manual PG forecasts have dates, notes, and review status; they form the unpaid-liability reserve before their due dates and are mutually exclusive with calculated forecasts for the same liability.
- Unsupported capitalization or expense treatments are flagged rather than guessed.

### US-4: See the monthly cash trajectory

As the user, I see monthly opening cash, collections, costs, tax payments, owner draws, tax-reserve movement, closing spendable cash, and safety-buffer status.

**Acceptance criteria**

- Actual-only and actual-plus-forecast views are separately labelled.
- Each row can be expanded to its source transactions and calculation trace.
- Tax reserves reconcile to projected unpaid liabilities and are not double-counted.
- Month-end and known intramonth payment dates are visible.
- The first failing month and maximum shortfall are highlighted.
- Changing row order in imported/entered records does not change results.

### US-5: Project taxes

As the user, I see projected IVA, INPS, IRPEF, and addizionali and when their cash payments fall.

**Acceptance criteria**

- Annual income-tax/INPS calculations use applicable cash receipts/payments; IVA uses supported VAT timing.
- Gross tax, detrazioni, net tax, ritenute/credits, acconti, actual payments, and balances are separate fields.
- IVA, INPS, and direct-tax acconti use separate rule sections.
- Tax-year and payment-year boundaries are handled only when the needed rules are loaded; provisional 2027 values must say exactly which 2026 values they assume unchanged.
- Manual PG tax forecasts can supply dated 2026/2027 cash events before formula validation, and are visibly distinct from calculated liabilities.
- Primary 2027 calculations require explicit confirmation that no material other taxable income/credits are omitted, or PG-supplied aggregate inputs.
- The impatriati scenario affects only the sourced direct-tax base fields; INPS and IVA remain unchanged unless their own reviewed rules say otherwise.
- Each value has a trace and a source/review badge.
- Material provisional rules cause the result to be labelled a rough estimate.

### US-6: Calculate required invoicing

As the user, I choose actual-only or actual-plus-forecast inputs and request the invoicing target needed to keep spendable cash at or above my safety buffer.

**Acceptance criteria**

- The solver reruns the full projection for each candidate target.
- The result separates required net fees, gross invoices, expected ritenuta, and customer collections.
- Existing issued and forecast invoices are included once, at their actual/expected receipt dates.
- The result shows annual/remaining total, average per selected month, peak month, and first binding cash month.
- Collection lag is explicit; the UI warns when additional current-month invoices arrive too late to solve the immediate gap.
- The returned target passes the same cash criteria when independently rerun by a test.
- Search tests challenge monotonicity and uniqueness assumptions, including early collections with later tax payments. A scalar search method is used only where its ordering assumptions are verified; results identify the search tolerance and criterion rather than claiming a universally unique optimum.
- With fixed manual PG forecasts, the result is explicitly labelled non-reactive: additional invoicing does not recalculate those forecasts, and a material target change requires a revised PG estimate or reviewed tax engine.
- Baseline and impatriati targets can be compared without treating eligibility as confirmed.
- Failure to converge or timing infeasibility returns a clear explanation, not an arbitrarily large number.
- The target is not described as guaranteed because tax rules and collections remain estimates.

### US-7: Explain and review the answer

As the user or commercialista, I can inspect the assumptions, official rule sources, formulas, and transactions behind every headline number.

**Acceptance criteria**

- The final solver run exposes a single coherent projection trace.
- Source metadata includes authority, document, URL, validity, retrieval/review status, and relevant section where available.
- Provisional rules and user assumptions are visually distinguishable.
- A commercialista review packet lists every unresolved decision without requiring access to the live UI.

### US-8: Check regulatory provenance

As the user/maintainer, I run a local offline rule audit and generate a research brief for official-source or commercialista review.

**Acceptance criteria**

- Offline mode validates metadata and lists stale, provisional, carried-forward, and unconfirmed rules.
- Research-brief mode provides official source links/search topics and specific questions for missing rules.
- The MVP does not require online retrieval; any future online mode fetches only manually invoked, allowlisted public URLs and never financial data.
- The tool never automatically edits or activates tax rules.
- Proposed changes require a human-reviewed rule diff and test review.

### US-9: Export and back up

As the user, I export annual and planning data for the commercialista and make a local backup.

**Acceptance criteria**

- CSV export covers invoices, receipts, expenses/payments, assets, actual tax payments, and assumptions.
- Projection export includes rule IDs/statuses, assumptions, horizon, input basis, traces, and headline cash/target results.
- No external service is required.
- Attachments, when supported, have local paths and SHA-256 hashes in the export index.

## 4. MVP boundary

### Required for v0.1

- Manual data entry and editing.
- SQLite persistence with backups and migrations.
- Actual/forecast transactions and recurring fixed costs.
- Partial receipts.
- Supported domestic and narrowly defined EU B2B professional-services IVA cases, with validation and explicit rejection of all others.
- IVA, INPS, IRPEF/addizionali estimates using sourced rule packs.
- Optional PG-supplied aggregate other-income/credit inputs; explicit zero confirmation where calculated results assume none.
- A baseline versus impatriati scenario using reviewed parameters and separate INPS treatment.
- Provisional 2027 parameters where official values are not yet reviewed, individually marked `carried_forward_assumed_unchanged`.
- Manual PG tax-payment forecasts as a non-reactive bridge before complete formula validation.
- Tax/acconti payment calendar needed by the selected 2026-2027 horizon.
- Monthly spendable-cash view and the required-invoicing solver.
- Traces, rule audit, and CSV export.
- One thin Streamlit UI with native tables/charts.

### Deliberately deferred

- Automatic foreign-employment/residence modelling and all foreign-specific logic.
- Non-EU transactions and cross-border cases beyond the reviewed EU B2B services pack.
- Automatic VIES/Intrastat submission and online VAT-ID verification.
- XML/PDF/OCR import and bank feeds.
- Online regulatory-source monitoring.
- Scenario-management sophistication beyond saving a small named set of assumptions.
- Purchase optimizer, heatmaps, and marginal-spending curves.
- Multiple businesses/users, official filings, and e-invoicing.

## 5. Implementation checkpoints

Stop for user review after each checkpoint.

Current status:

- **Checkpoint 0:** complete.
- **Checkpoint 1A:** complete.
- **Checkpoint 1B:** complete.
- **Checkpoint 2A:** complete.
- **Checkpoint 2B:** complete.
- **Checkpoint 2C:** implemented; Settings page and bilingual app shell landed early to expose configurable assumptions.
- **Checkpoint 2D onward:** not started.

### Checkpoint 0: Foundation

- Validate this domain/specification and record open questions.
- Minimal Python scaffold, lint/test configuration, and stdlib SQLite migration runner.
- 2026/2027 rule registries, `TO_VERIFY` and explicit carry-forward placeholders, and offline/research-brief audit tooling.
- Traceability manifest and audit, covering the rule registry plus current and planned delivery assumptions.
- No tax arithmetic or Streamlit screens.
- **Gate:** `python -m tools.traceability_audit`, rule audits, lint, and tests pass; `A-11` through `A-16` and `RULE-REGISTRY` checks are runnable.

### Checkpoint 1A: Ledger schema and repository

- Money/date/trace primitives.
- Schema and repository for invoices/lines/receipts, EU customer/treatment evidence, expenses/payments, stored fixed-cost schedules, opening cash, actual/manual-forecast tax payments, assumptions, and aggregate PG inputs.
- Validation, round-trip repository tests, and migrations only; no schedule expansion or cash aggregation.
- **Gate:** enforced assumptions `A-01` through `A-10` and `A-15` link to passing exact test nodes; `A-16` confirms engine purity; traceability and rule audits pass.

### Checkpoint 1B: Cash events and pre-tax calendar

- Deterministic fixed-cost expansion and actual/forecast cash-event construction.
- Pre-tax monthly cash calendar using opening cash, receipts, costs, owner draws, actual tax payments, and fixed manual tax forecasts.
- Validation, hand-derived calendar tests, and thin CSV ledger export.
- No calculated tax liabilities or revenue-reactive solver yet.
- **Gate:** assumptions `A-17` and `A-18` are `enforced`; every boundary and provenance check is implemented and linked by an exact test node. The thin CSV export (`A-21`) is tested against all persisted ledger tables.

### Checkpoint 2A: Core direct-tax rules and formulas

- Typed rule gate that rejects missing/provisional parameters before calculation.
- Official-source 2026 IRPEF progressive brackets and self-employment detrazione, with explicit cents rounding.
- Explicit rejection above EUR 200,000 until the 2026 high-income sterilisation mechanism is reviewed.
- Official-source 2026 Gestione Separata professional rate and ceiling.
- Core projection ordering: INPS contribution calculated first, then deducted from the IRPEF base.
- Explicit warnings that addizionali, ritenute, credits, acconti/saldi, and cash reserves are excluded.
- No commercialista-worked fixture is yet present; all active rules remain `official_source_checked`, not `professionally_confirmed`.

Evidence lives in `rules/2026.yaml`: Agenzia delle Entrate “Aliquote e calcolo dell'Irpef” updated 13 January 2026; Redditi PF 2026 Fascicolo 1 RN7 instructions; INPS circular 8 of 3 February 2026.

- **Gate:** `A-22` through `A-25` enforced; `RULE-IRPEF` and `RULE-INPS` partial; official-source tests pass; no provisional rule can activate; outputs remain visibly pending PG review.

### Checkpoint 2B: IVA period calculations

- Source-gated monthly and quarterly IVA liquidations.
- Output IVA from supported domestic and EU B2B invoice lines; recoverable input IVA from explicit expense percentages.
- Credit carry-forward between periods and from an explicit opening credit.
- Quarterly 1% interest from the sourced rule.
- Nominal payment deadlines for monthly and quarterly periods.
- Explicit unsupported warnings: advances, registration-date timing, reverse-charge purchases, credit notes, December acconto, annual return, refunds, weekend/holiday deadline extension, and actual F24 reconciliation.
- No ledger-to-engine orchestration or cash integration yet; callers pass domain records directly.

Evidence lives in `rules/2026.yaml`: Agenzia delle Entrate “F24 IVA periodica — Come e quando si versa”.

- **Gate:** `A-26` enforced and `RULE-IVA` partial; all rule-gate, movement, credit, interest, deadline, and unsupported-case tests pass. PG confirmation remains outstanding.

### Checkpoint 2C: Cash-basis professional income

- Source-independent recognition engine over ledger records, with a mandatory caller-supplied component policy and review status.
- Professional income recognized on receipt dates; withheld tax counts as income, not customer cash.
- Partial collections allocated pro-rata across invoice fee/rivalsa/bollo components, reconciling exactly on full collection.
- Deductible expenses recognized on payment dates; partial payments allocated pro-rata; non-recoverable IVA inclusion and deductible percentage are explicit inputs.
- Actual/forecast selection remains separate.
- Losses are reported but offset/carry-forward is unsupported; taxable income is floored at zero.
- Assets, credit notes, category caps, mixed-use re-evaluation, and prior-period loss treatment remain unsupported with warnings.
- Withholding credits are recognized from receipts and applied only against net IRPEF; excess credit is reported without refund or INPS offset.
- Tax burden and cash due before acconti are distinct outputs.
- Composed backend function passes derived taxable income and withholding credits into the core INPS/IRPEF projection while preserving policy and rule warnings.

- **Gate:** `A-27`, `A-28`, and `A-29` enforced; component-policy provenance is visible; allocation, withheld-income, expense, forecast, ordering, loss, credit-settlement, unsupported-case, and ledger-to-core-tax tests pass. PG confirmation of the policy is still outstanding.

### Checkpoint 2D: Remaining tax projection and ledger integration

Before completing this checkpoint, request two or three commercialista-worked 2026-2027 examples covering representative cases, including EU B2B services and the impatriati scenario. Preserve them as professionally confirmed fixtures only after review.

Implement and review in this order, with independent tests at each step:

1. Full INPS applicability assumptions and saldo/acconti without automatically applying the impatriati direct-tax benefit.
2. Addizionali, aggregate PG inputs/credits, ritenute, and baseline versus reviewed impatriati treatment.
3. IVA December acconto, annual return, refunds or explicit rejection, and F24 briefing.
4. Separate saldo/acconti for IVA, INPS, and direct taxes, integrated into the dated 2026-2027 cash calendar.
5. Complete end-to-end projection from stored ledger records, including acconti/addizionali/ritenute/impatriati and the cash calendar.

No revenue-reactive invoicing solver until the relevant projection fixtures have been reviewed. Fixed-manual-forecast planning may proceed only with its non-reactive warning.

- **Gate:** each implemented `RULE-*` group moves from `planned`/`partial` toward `enforced` only after its official sources, reviewed parameters, implementation symbols, and exact tests pass. `A-20` changes to `enforced` with proof that impatriati leaves INPS and IVA unchanged. No rule may remain `to_verify` while its result is presented as dependable.

### Checkpoint 3: Required-invoicing solver

- Deterministic bounded search over full projections, with explicit ordering/monotonicity checks rather than an assumed unique optimum.
- Annual/remaining, average monthly, peak monthly, issue-month, and collection-month outputs.
- Baseline versus impatriati comparison and separate reporting of INPS effects.
- Fixed-manual-forecast mode only when clearly labelled non-reactive.
- Infeasibility, timing-lag, early-revenue/later-tax, convergence, and independent rerun tests.
- **Gate:** `A-19` and the relevant rule groups are `enforced` with runnable tests, including solver rerun acceptance and infeasibility behavior.

### Checkpoint 4: Streamlit UI

- Setup/assumptions, domestic/EU B2B data entry and review, monthly cash dashboard, tax projection, target result, baseline/impatriati comparison, traces, and export.
- Regulatory, carry-forward, and non-reactive-forecast statuses are visible wherever they affect results.
- UI contains no tax formulas.
- **Gate:** automated tests confirm UI calculations delegate to engine symbols and provisional/non-reactive statuses cannot be hidden. Any new UI-only assumption gets its own `A-NN` entry and check.

### Checkpoint 5: Optional ingestion

Only after separate user approval: FatturaPA XML first, then PDF/OCR. Every import goes through review before persistence and never bypasses domestic/EU validation. Ingestion-specific assumptions require new traceability entries before implementation.

## 6. Verification and traceability contract

The detailed matrix is maintained in [`TRACEABILITY.md`](TRACEABILITY.md) and machine-checked through [`traceability.yaml`](traceability.yaml).

### 6.1 Current enforced assumptions

`A-01` through `A-18`, `A-21`, and `A-22` through `A-33` are enforced. Their manifest entries name exact code symbols/paths and executable pytest node IDs. Representative checks:

```text
pytest tests/engine/test_money.py
pytest tests/engine/test_models.py
pytest tests/engine/test_purity.py
pytest tests/engine/test_cashflow.py
pytest tests/engine/test_rules.py
pytest tests/engine/test_income_tax.py
pytest tests/engine/test_inps.py
pytest tests/engine/test_projection.py
pytest tests/engine/test_iva_rules.py
pytest tests/engine/test_iva.py
pytest tests/engine/test_professional_income.py
pytest tests/engine/test_ledger_projection.py
pytest tests/app/test_i18n.py
pytest tests/db/test_migrations.py
pytest tests/db/test_repository.py
pytest tests/db/test_export.py
pytest tests/tools/test_rules_audit.py
```

### 6.2 Planned delivery assumptions

`A-19` (solver) and `A-20` (impatriati scope) are not yet implemented. Their required tests are specified in `TRACEABILITY.md`; they must become runnable pytest node IDs before the relevant checkpoint closes.

### 6.3 Rule-registry checks

Every ID in `rules/2026.yaml` and `rules/2027.yaml` belongs to exactly one `RULE-*` group. Each group records implementation status, planned engine module, exact current checks, and required checks before activation. Until then:

```text
python -m tools.rules_audit --year 2026
python -m tools.rules_audit --year 2027 --research-brief
```

Rule groups are `planned` or `partial`. `RULE-IRPEF`, `RULE-INPS`, `RULE-IVA`, and `RULE-INVOICE-COMPONENTS` calculate source-checked or explicitly classified 2026 amounts but remain `partial` because PG confirmation, addizionali, acconti, refunds, and the high-income mechanism are incomplete. No group is fully `enforced` as a complete tax model.

### 6.4 Standard completion check

```text
python -m tools.traceability_audit
python -m tools.rules_audit --year 2026
ruff check .
pytest -q
```

The traceability audit fails on stale documentation anchors, nonexistent code symbols, missing tests, duplicate/unassigned rule IDs, or a planned item claiming active code.

## 7. Done criteria for v0.1

- `python -m tools.traceability_audit && python -m tools.rules_audit --year 2026 && ruff check . && pytest -q` passes.
- The primary question is answered from a clean database using manually entered example data.
- A reviewer can reconcile the example result to source transactions, assumptions, and rules without reading implementation code.
- A solver result is independently rerun and satisfies every stated cash criterion.
- Actual versus forecast, issue versus collection, and tax versus tax credit are never conflated.
- All unsupported cases used in the example fail clearly.
- Every material numerical rule has an official source or keeps the output visibly provisional.
- All planned delivery assumptions and rule groups have been concluded, or remain visibly `planned` with their required checks documented and blocked from activation.
