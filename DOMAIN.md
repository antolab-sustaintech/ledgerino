# DOMAIN.md: Ledgerino domain model

This document defines the product's vocabulary and calculations. It does not assert current law. Numerical rules belong in sourced, year-specific YAML files.

Implementation links and executable checks are catalogued in [`TRACEABILITY.md`](TRACEABILITY.md) and machine-validated from [`traceability.yaml`](traceability.yaml). An assumption is not considered implemented merely because this document describes it.

## 1. Boundary

Ledgerino models one Italian freelance p.IVA in regime ordinario. It is a shadow ledger, not the official accounting record. Its main purpose is to plan collections and invoicing so that business cash remains sufficient for costs, taxes, and an optional owner-cash target.

There is no foreign-employment or residence model. Commercialista-supplied aggregate inputs and dated tax forecasts may represent multi-source effects without modelling their origin. The supported VAT boundary is domestic transactions plus a specifically reviewed EU B2B professional-services case; all other cross-border cases remain unsupported.

The optional regime impatriati scenario changes only the treatment explicitly stated by its sourced rule pack. Scenario selection is not an eligibility assessment.

## 2. Core terms

| Term | Meaning in Ledgerino |
|---|---|
| Net professional fees | Consideration for professional services excluding IVA, rivalsa, and bollo; the primary invoicing-target unit. |
| Invoice gross | Total charged to the customer according to the document's supported components. |
| Receipt | Money actually collected from a customer, linked to an invoice and dated; an invoice can have several receipts. |
| Ritenuta | Amount withheld by the customer where applicable; a tax credit/receivable concept, not a business expense. |
| Actual | Something recorded as issued, received, paid, or otherwise having happened. |
| Forecast | An explicit planning assumption; never part of actual totals. |
| Fixed cost | A recurring business payment entered as a schedule. Its recurrence says nothing by itself about deductibility or IVA recovery. |
| Owner draw | Optional cash the user wants to take from the business; not a deductible expense. |
| Tax payment | An actual dated payment of IVA, INPS, IRPEF, or addizionali, kept distinct from estimates and withholdings. |
| Tax reserve | A virtual allocation for an estimated **unpaid** liability. It does not move bank money. |
| Safety buffer | Minimum desired spendable-cash balance, supplied by the user. |
| Manual tax forecast | A dated tax-payment estimate supplied by the user/PG; useful before the engine is trusted, but fixed unless manually revised. It contributes to the unpaid-liability reserve until its payment date and is an alternative to, never an addition to, a calculated forecast for the same liability. |
| Other taxable income/credits | Optional aggregate IRPEF inputs supplied by PG, with no attempt to model their source; zero is an explicit reviewed statement, not a default. |
| Cash trajectory | Dated bank-like cash projection before subtracting virtual reserves. |
| Spendable cash | Cash trajectory less unpaid estimated tax/IVA reserves. |
| Required collections | Customer cash needed in a period after existing expected receipts and other cash items. |
| Required invoicing | Net fees that must be issued, translated from required receipts using collection timing and document components. |

`Issued`, `partially paid`, and `paid` are document/payment states. `Actual` and `forecast` are data provenance. One field must not attempt to represent both dimensions.

## 3. Dates: two clocks plus cash planning

Records may need:

- `issue_date`.
- `tax_point_date` or a reviewed IVA recognition period.
- `registration_date` for relevant purchases.
- actual receipt/payment dates and amounts.
- expected issue/receipt/payment dates for forecasts.

The annual professional-income and relevant INPS projections use the legally applicable cash basis under the loaded rules. IVA liquidation uses the transaction-specific IVA timing rules. The cash planner always uses actual or expected **cash dates**.

Do not infer every IVA event from the invoice issue date or every tax event from registration. Unsupported timing cases must be rejected or explicitly reviewed.

## 4. Documents and transactions

### Invoice

An invoice header identifies the counterparty, document type, dates, currency (EUR only), and provenance. Invoice lines hold net fees and the supported VAT treatment. Any rivalsa, bollo, and ritenuta components have explicit amounts or sourced calculation rules and are traceable.

A receipt links to an invoice and stores date and amount. Partial receipts are normal. Overpayment, duplicate payment, unsupported credit-note treatment, or receipts without an allocation produce validation errors rather than arbitrary allocation.

### EU B2B professional services

This is a deliberately narrow supported case, not a generic “foreign invoice” flag. The record includes customer EU country, VAT/business-status evidence, service type, and the source/review status supporting the place-of-supply and invoice treatment.

The rule pack specifies IVA treatment, nature code, bollo treatment, required invoice wording/data, and VIES/Intrastat obligations. Ledgerino can calculate the supported ledger effect and show reporting deadlines; it does not validate VAT IDs online or submit declarations.

The absence of output IVA can produce an IVA credit when there is recoverable input IVA. Credit carry-forward, use, or refund still follows separate sourced rules; the app must not assume an immediate refund. Any different service, goods transaction, consumer customer, non-EU customer, or foreign purchase is unsupported.

### Expense

An expense records supplier/document data, actual or expected payments, category, and independently reviewable:

- `iva_detraibile_pct`.
- `deducibile_pct` or asset treatment.
- capitalization/depreciation data when applicable.

Category entries are only suggested input defaults. They do not prove that an expense is deductible. Personal expenses and owner draws are separate from business expenses.

### Cash-basis professional income and expenses

Checkpoint 2C adds a pure recognition engine over stored invoices, receipts, expenses, and expense payments. It is deliberately separate from tax-rate calculations.

- Professional income is recognized on **receipt dates**, not invoice issue dates.
- A receipt's allocated amount is cash received plus tax withheld. Withheld tax is therefore part of professional income even though it is not a customer cash inflow.
- For partial receipts, each invoice component is allocated pro-rata by cumulative allocated receipts over invoice total; cumulative rounding reconciles exactly when the invoice is fully collected.
- Net fees, cassa/rivalsa, and bollo are separate components. The caller must supply an explicit `CashBasisIncomePolicy` deciding which components are taxable, plus its policy ID and review status. There is no hidden default.
- Deductible expenses are recognized on **payment dates**. Partial payments allocate the total deductible cost pro-rata with cumulative rounding.
- Expense cost can include non-recoverable IVA only when the explicit policy says so; the stored deductible percentage is then applied.
- Asset depreciation, credit notes, category caps, mixed-use re-evaluation, and loss carry-forward/offset are unsupported. They raise or warn rather than being guessed.
- If deductible expenses exceed recognized income, the loss is reported separately and taxable income is floored at zero until loss treatment is reviewed.

The policy is not stored as a rule-pack value yet. Its identity and review status travel with the calculation result and must be visible to the user.

### Asset

An asset needs its cost base, relevant non-recoverable IVA treatment, payment/use dates, coefficient, first-year rule, and business-use assumption. Capitalization is not a user-selectable tax optimization switch.

### Fixed-cost schedule

Use only `once`, `monthly`, `quarterly`, and `yearly` initially. Each schedule has a start, optional end, amount, cash day/date rule, and a link to its tax treatment if it is a business cost. The engine expands the schedule within explicit bounds; UI and DB code do not calculate its tax effect.

Recurrence semantics:

- Schedule start date and end date are inclusive; an occurrence never precedes the start date.
- The cash horizon is inclusive at both ends.
- Monthly and quarterly schedules use `day_of_month`; day 31 is clamped to the last valid day of a shorter month, including February in leap years.
- Quarterly schedules are anchored to the start month and then repeat every three months. If the anchored day in the start month precedes the start date, the first included occurrence is the next quarter.
- Yearly schedules use `month_of_year` and `day_of_month`, with day clamping.
- A one-off schedule occurs only on its start date.
- `amount_cents` is the expected gross cash outflow; category/tax treatment does not alter its cash amount in the pre-tax calendar.
- Expansion ordering is deterministic and independent of input-row order.

## 5. IVA, INPS, and direct taxes

These are separate models joined only by the projection orchestrator.

### IVA

The IVA result distinguishes output IVA, recoverable input IVA, prior credit, acconto, payments, and amount carried forward or due by period. Unsupported natures, reverse charge, imports/exports, and mixed cross-border cases are rejected.

Checkpoint 2B implements monthly and quarterly liquidation for the supported invoice cases. It uses the invoice issue date for sales and the expense document date for purchases, sums output IVA from invoice lines, applies each expense's explicitly stored recoverable-IVA percentage, consumes prior credits, carries excess credit, and applies the sourced quarterly 1% interest to a debit.

Monthly/quarterly selection is an explicit input, and periodicity eligibility must be explicitly confirmed by the caller; prior-year turnover thresholds are recorded but not automatically evaluated. Opening IVA credit must also be supplied explicitly, including zero.

The 2026 deadlines are nominal (monthly 16th; quarterly 16 May, 20 August, 16 November, and 16 March following year). Weekend/holiday extension is explicitly unsupported. December acconto, annual return, refund requests, credit notes, advances, registration-date timing, reverse-charge purchases, and F24 payment reconciliation remain unsupported and are surfaced as warnings.

IVA collected/paid affects cash even when it is not income or deductible cost. Recoverability affects the economic-cost analysis; it does not erase the bank movement.

### INPS

The selected regime, contribution base, rates, ceiling, deductibility, saldo/acconti, and payment dates all come from rules plus explicit personal assumptions. Do not infer Gestione Separata applicability merely because the user has a p.IVA.

The 2026 core rule set now records the professional rate, rate components, professional-income base, ceiling, and IRPEF-deductible flag from INPS circular 8/2026. The engine applies the rate to remaining professional income up to the ceiling. Saldo/acconti and the explicit personal applicability decision remain unresolved; no minimum contribution or integration is assumed.

Where contribution savings are ever shown, note that contributions also finance pension rights.

### IRPEF and addizionali

The projection distinguishes gross tax, detrazioni, net tax, ritenute/credits, acconti, actual payments, and balance due/refundable. Withholding reduces the balance to settle; it is not a reduction in the underlying tax burden.

The 2026 core rule set now records the progressive brackets from the Agenzia delle Entrate page updated 13 January 2026 and the self-employment detrazione bands from the Redditi PF 2026 instructions. Gross IRPEF, only the self-employment detrazione, and net IRPEF are implemented. Other detrazioni, addizionali, ritenute, credits, and acconti/saldi remain excluded with explicit warnings.

The 2026 high-income sterilisation mechanism above EUR 200,000 is not implemented; the rule gate records this as `reject_until_reviewed`, so the projection must raise rather than produce an unsupported amount.

Active values are `official_source_checked`, not `professionally_confirmed`. The core projection must display that distinction until the commercialista reviews worked examples.

`other_taxable_income_cents` and `other_credits_cents` may be supplied as aggregate PG-reviewed inputs for a calculated year. They have no source-specific logic; the rule pack must explicitly support where each aggregate enters the computation. Leaving them empty is different from professionally confirming zero. For the 2026 tax year, the user may instead rely on dated manual PG forecasts.

Receipt withholding is tracked separately from the recognized income amount. It is a credit against net IRPEF, never an expense and never a reduction of INPS. Explicit PG-supplied IRPEF credits are combined with withholding for settlement only. The result distinguishes:

- tax burden (`INPS + net IRPEF before credits`);
- IRPEF credits available/applied;
- IRPEF balance due after credits;
- excess credits (refund/offset unsupported);
- cash due before acconti (`INPS + IRPEF balance`).

Withholding cannot reduce INPS or create a cash inflow in this model. Excess IRPEF credit remains visible and requires PG/accounting treatment.

Rates applied to regional/municipal addizionali are explicit sourced inputs. IRAP must not be assumed either due or not due without an assumption and review status.

### Regime impatriati scenario

The baseline and impatriati scenarios use the same ledger data and differ only in a named direct-tax treatment rule. The scenario needs professional confirmation of eligibility, start/duration, qualifying income, inclusion percentage, caps, and other interactions. No numerical benefit is assumed in this document.

The impatriati direct-tax treatment does **not** automatically reduce INPS contributions, the INPS base, or IVA. Any interaction requires a separate official rule. Both baseline and impatriati required-invoicing targets should remain comparable; the impatriati result is provisional until professionally confirmed.

### Acconti

IVA, INPS, and IRPEF/addizionali acconti are independent computations. Their method, base, rate, dates, first-year behavior, and eligibility cannot be shared under a single generic `acconti.method` setting.

## 6. Rounding and trace

Internal monetary values are integer cents. Rates are exact `Decimal` values from quoted strings.

A rounding policy identifies its quantum, mode, and output context. Internal ledger, periodic liquidation, annual-return, and payment amounts can have different policies. Traces show when rounding occurs.

A trace is a tree or ordered list of lines containing at least label, amount, formula/explanation, input references, and rule references. Each headline number links to its component lines. Warnings identify provisional rules materially affecting the result.

## 7. Cash model

For each dated period:

```text
cash_before_reserve
  = opening_cash
  + actual/expected customer receipts
  + other explicitly supported business cash inflows
  - business expense/asset payments
  - actual/forecast tax payments
  - selected owner draws
```

Separately:

```text
spendable_cash
  = cash_before_reserve
  - remaining unpaid IVA/INPS/IRPEF/addizionali reserves
```

The reserve must reconcile to projected liabilities less amounts already settled, withheld where legally applicable, or otherwise accounted for. It must not double-count an actual payment already subtracted from cash.

Checkpoint 1B implements the **pre-reserve** cash calendar: opening cash, dated receipts, expense payments, fixed costs, actual/manual tax payments, and owner draws. It deliberately does not calculate estimated tax reserves or required invoicing yet. An actual-only view excludes forecast records; an actual-plus-forecast view includes both without relabelling forecast as actual.

Opening cash must be explicit for the selected view. A missing opening balance is not assumed to be zero. One balance per account label may be selected, and its date cannot be after the calendar horizon starts. Multiple account labels are summed.

Receipts contribute only their `cash_received_cents` on receipt dates; withheld tax is not customer cash. Actual tax payments use `payment_date`; manual PG forecasts use `due_date`. Owner draws reduce cash and never appear as expense payments.

Two views are mandatory:

1. **Monthly:** each period's low point/closing balance and the first month below the safety buffer.
2. **Whole horizon:** whether every selected month meets the criterion, not merely the final month.

Cash positive means the user-selected criterion is met. The default proposed criterion is `spendable_cash >= safety_buffer` at every month end; an intramonth tax deadline must also be visible and must not be hidden by a positive month-end balance.

## 8. Required-invoicing model

There are three related outputs:

1. **Required collections by month:** cash needed after already expected customer receipts.
2. **Required net fees by issue month:** additional invoices needed to produce those collections under explicit expected-lag and document assumptions.
3. **Sustainable average:** annual/remaining-horizon net fees divided across the selected planning months, shown alongside the peak month rather than replacing it.

The solver varies net professional collections or a constant additional monthly-fee target and reruns the full tax/cash projection. It must not multiply spending by one flat tax rate.

The solver must include starting cash, existing pipeline, fixed and one-off costs, actual tax payments, projected liabilities, payment dates, owner draws, and the safety buffer. It returns the final successful projection and explains binding months.

Manual PG tax forecasts can be included before formula validation, but they are fixed cash assumptions rather than revenue-reactive calculations. A plan produced this way must carry a `non_reactive_tax_forecast` warning, and a material revenue-target change requires a revised forecast or reviewed engine. Manual forecasts must not be presented as a validated annual tax calculation.

A scalar target search may rely on bisection only after verifying the required ordering for the selected target distribution and projection. Early fees followed by later tax payments must be included in solver tests; the tool reports the tolerance and criterion satisfied rather than asserting a universally unique optimum.

If the requested target is incompatible with collection lag or a near-term deadline, the result is **infeasible under the stated timing**, accompanied by the earliest shortfall and options to change timing, buffer, costs, or owner draws. The solver must not pretend that issuing an invoice today creates cash today.

## 9. Rules registry and unresolved questions

Every unresolved legal question is tagged `TO_VERIFY` here and in the relevant YAML. At project start, the following require sources/review before presenting amounts as dependable:

- `TO_VERIFY`: PG confirmation of the self-employment detrazione formula/application and of all other 2026 detrazioni or deductions affecting the user. The brackets themselves are official-source checked.
- `TO_VERIFY`: the 2026 high-income sterilisation mechanism above EUR 200,000, currently rejected rather than calculated.
- `TO_VERIFY`: which 2026 values may provisionally be carried into 2027, each explicitly marked `carried_forward_assumed_unchanged`, and which 2027 official values/deadlines are already available.
- `TO_VERIFY`: personal Gestione Separata applicability, saldo/acconti mechanics, minimum-contribution/integration treatment, and non-interaction or interaction with impatriati. The 2026 professional rate, components, base, ceiling, and IRPEF deduction flag are official-source checked.
- `TO_VERIFY`: personal IVA periodicity eligibility, weekend/holiday deadline extension, December acconto, annual-return/payment rounding, actual F24 reconciliation, and when a credit should be refunded rather than carried. Nominal monthly/quarterly deadlines, leading 1% interest, and credit carry-forward are official-source checked.
- `TO_VERIFY`: the exact supported EU B2B professional-services place-of-supply case, invoice nature/wording/data, bollo treatment, VIES/Intrastat reporting, and recoverable-input-IVA credit treatment.
- `TO_VERIFY`: impatriati eligibility, start/duration, qualifying professional income, taxable inclusion percentage, cap, interactions with detrazioni/other income, and the explicit confirmation that no corresponding INPS or IVA reduction is applied without a separate rule.
- `TO_VERIFY`: regional and municipal addizionali rates, bases, thresholds, and acconti for the user's Regione/Comune.
- `TO_VERIFY`: ritenuta and cassa/rivalsa applicability and base for each supported invoice case.
- `TO_VERIFY`: bollo applicability and threshold for each supported invoice case; no universal foreign-invoice rule.
- `TO_VERIFY`: supported expense-category deductibility and IVA-recovery treatments, including mixed/private use and caps.
- `TO_VERIFY`: immediate-expensing eligibility, asset coefficients, first-year reduction, payment/use timing, and non-recoverable IVA included in cost.
- `TO_VERIFY`: first-year and subsequent-year saldo/acconti mechanics for each tax, including year-boundary cash deadlines.
- `TO_VERIFY`: whether IRAP applies to the user's specific activity.

This list is maintained as questions are resolved; removing an item requires a source reference and, where user-specific, professional review status.

Every rule ID above is assigned to exactly one `RULE-*` traceability group. A rule is not “implemented” until its group has official-source-reviewed parameters, engine code, and runnable tests; until then, placeholders must not feed a dependable result.

## 10. Traceability contract

Traceability has two layers:

- [`TRACEABILITY.md`](TRACEABILITY.md) explains each assumption, how it is enforced, and which test proves it.
- [`traceability.yaml`](traceability.yaml) holds stable IDs, exact code symbols, pytest node IDs, rule-group coverage, and future required checks. It is validated by `python -m tools.traceability_audit`.

### 10.1 Current enforced assumptions

| Domain area | Assumption IDs |
|---|---|
| Exact money, rates, rounding, trace | `A-01`, `A-02`, `A-15` |
| Actual/forecast provenance and receipts | `A-03`, `A-04` |
| EU B2B scope, domestic scope, unsupported credit notes | `A-05`, `A-06` |
| Expenses, manual forecasts, PG null versus zero, scenario values | `A-07`, `A-08`, `A-09`, `A-10` |
| Migration integrity and rule/category validation | `A-11`, `A-12`, `A-13`, `A-14` |
| Engine purity | `A-16` |
| Fixed-cost recurrence and boundaries | `A-17` |
| Pre-tax cash calendar provenance, timing, and owner draws | `A-18` |
| Thin CSV ledger export | `A-21` |
| Source gate for active tax rules | `A-22` |
| IRPEF brackets and self-employment detrazione | `A-23` |
| Gestione Separata core contribution | `A-24` |
| Core projection ordering and scope warnings | `A-25` |
| IVA period liquidation, credits, interest, and nominal deadlines | `A-26` |
| Cash-basis income and deductible-expense recognition | `A-27` |
| Ledger income composed into the core tax projection | `A-28` |
| IRPEF withholding/credit settlement | `A-29` |
| Selectable settings with red-triangle confidence flags | `A-30` |
| Local settings persistence and localhost-only UI | `A-31` |
| Italian/English UI translation and navigation | `A-32` |
| Contextual settings helpers | `A-33` |

A status of `enforced` requires all of the following: this domain description, a human traceability entry, at least one code reference, and at least one exact executable test. The traceability audit rejects a missing or stale link.

### 10.2 Planned delivery assumptions

| Future behavior | Assumption ID | Required proof before completion |
|---|---|---|
| Required-invoicing solver | `A-19` | Independent rerun, every-month criterion, collection lag, ordering/non-convergence, infeasibility, fixed-forecast warning tests |
| Impatriati direct-tax-only treatment | `A-20` | PG-confirmed baseline/impatriati fixtures, unchanged INPS/IVA proof, scenario eligibility separation tests |

These are documented checks, not implemented claims. Their status and required tests are machine-readable; a planned item cannot reference active code or tests until the implementation change updates both traceability files.

### 10.3 Rule implementation contract

A rule may be inactive, source-checked, or fully reviewed. Active calculation requires the full chain:

```text
DOMAIN.md rule question
  -> rules/<year>.yaml sourced value and review status
  -> typed rule gate (provisional/null rejected)
  -> RULE-* group in traceability.yaml
  -> engine module and trace lines
  -> exact pytest/golden check
```

As of Checkpoint 2B, six 2026 rules pass this chain at `official_source_checked`: IRPEF brackets, self-employment detrazione, high-income boundary rejection, Gestione Separata, IVA periodicity/deadlines, and IVA credit carry-forward. The other 2026 rules and every 2027 rule remain placeholders.

The rule audit proves metadata completeness; the typed gate proves only structurally valid non-provisional values reach calculations; the traceability audit proves every registry rule has an implementation/check mapping; pytest proves the implemented formula. None of these alone is legal validation. The commercialista’s reviewed examples remain the final check for application to this user’s position.

## 11. Settings and confidence flags

The Settings page exposes policy choices that would otherwise be hidden assumptions:

- IVA periodicity, confirmed eligibility, credit handling, and December acconto method.
- INPS profile, applicability confirmation, and acconto method.
- Whether net fees, cassa/rivalsa, bollo, and non-recoverable IVA enter income/cost.
- Regione, Comune, provisional addizionale rates, and exemption thresholds.
- IRPEF acconto method.
- Impatriati eligibility confirmation, scenario toggle, taxable inclusion percentage, and cap.
- Planning horizon, collection lag, safety buffer, and owner-draw target.

Every setting has one review status:

- `unknown`: red triangle.
- `my_assumption`: red triangle.
- `professional_confirmed`: verified marker.

Selecting a value does **not** verify it. A red triangle means the value is usable for exploratory planning but must not be represented as confirmed. Settings are persisted in the local `assumptions` table and may be overridden per scenario.

Settings do not block calculation. They make the uncertainty explicit and selectable. The page groups settings, collapses source notes, offers an “unverified only” review filter, and includes contextual helpers for IVA turnover eligibility, selected income components, unsupported INPS profiles, unconfirmed impatriati, and planning assumptions.

The Streamlit shell defaults to Italian and can switch to English. Navigation, page copy, group headings, setting labels, options, statuses, warnings, and helpers come from key-identical locale catalogs. The app binds to `127.0.0.1` and disables usage telemetry by default.

## 12. CSV ledger export

`A-21` defines export as a thin serialization of stored tables: current headers and rows are written with stable ordering, without calculation, aggregation, projection, or implicit conversion. It is a backup/review convenience, not an official accounting export or a substitute for source documents.

The exported tables are enumerated in `db.export.LEDGER_TABLES`. Schema-migration metadata is not part of the ledger export. Owner draws are exported as cash transactions and remain non-deductible.
