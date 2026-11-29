# Ledgerino bootstrap prompt: Checkpoint 0 and Checkpoint 1A

> **Status:** this is the historical bootstrap prompt for Checkpoints 0 and 1A. Checkpoints 0, 1A, 1B, 2A, and 2B are complete; Checkpoint 2C is implemented pending review. Do not rerun this prompt against the current repository. Use `SPEC.md` for checkpoint status and requirements.

You are building **Ledgerino**, a local-first shadow ledger and cash planner for one Italian freelance p.IVA in regime ordinario.

The primary product question is: **how much does the user need to invoice and collect, and when, to remain cash positive after costs and projected taxes?**

Read `AGENTS.md`, `DOMAIN.md`, `SPEC.md`, `TRACEABILITY.md`, and `traceability.yaml` fully before doing anything. Follow them exactly. Do not reintroduce foreign employment or residence, a purchase optimizer, foreign tax credits, or other removed scope.

## Constraints

- Implement **Checkpoint 0 and Checkpoint 1A only**, then stop for review.
- Use Python 3.12+, stdlib `sqlite3` with numbered SQL migrations, dataclasses, `Decimal`, and PyYAML.
- Development tools: pytest and ruff. Do not add SQLModel, Alembic, Plotly, OCR, ingestion, or UI packages yet.
- Money is integer cents and rates are `Decimal`; never use floats for either.
- `engine/` is pure and deterministic: no DB, files, network, clock, randomness, or Streamlit.
- Do not implement tax calculations in these checkpoints. Do not fill numerical tax rules by guessing.
- Write tests before implementations for money, schema/repository behavior, and validation implemented in this checkpoint.
- No Streamlit UI, cash-event calendar, fixed-cost expansion, or required-invoicing solver yet.
- Do not commit or otherwise mutate git history.

## Checkpoint 0: foundation

1. Create the minimal directory/package layout and `pyproject.toml` from the project documents.
2. Add a small migration runner that applies numbered SQL files in order and records their application. Test fresh-database and restart behavior.
3. Define registry schemas in `rules/2026.yaml` and `rules/2027.yaml`. Each entry must support a stable ID, validity, quoted-string value or placeholder, review status, official-source metadata, and `TO_VERIFY` notes. Explicit 2027 carry-forward assumptions need a source-year rule ID and `provisional_reason: carried_forward_assumed_unchanged`; do not use hidden inheritance. Do not represent unverified placeholders as usable zeroes.
4. Create `rules/categories.yaml` only as an input-suggestion registry with explicit provisional statuses; do not invent category percentages.
5. Implement `tools/rules_audit.py` with:
   - Offline metadata/completeness validation.
   - A report of provisional, carried-forward, and professionally unconfirmed rules.
   - `--research-brief`, producing official research targets and questions from unresolved metadata.
   - Do not implement online retrieval in this checkpoint.
6. Ensure every material `TO_VERIFY` currently listed in `DOMAIN.md` has a corresponding registry entry or explicit unresolved placeholder.

## Checkpoint 1A: ledger schema and repository

1. Implement `engine/money.py`, shared input/result dataclasses, and trace primitives. Rounding must be explicit about context; do not assume all outputs round to cents.
2. Design and test the initial SQL schema for:
   - Customers/counterparties, including EU country and VAT/business-status evidence.
   - Actual and forecast invoices, invoice lines, supported components, and explicit domestic/EU B2B treatment references.
   - Multiple dated receipts per invoice.
   - Actual and forecast expenses with multiple dated payments.
   - Stored fixed-cost schedules (`once`, `monthly`, `quarterly`, `yearly`), without expanding them yet.
   - Opening cash and dated actual or manual-PG-forecast tax payments.
   - Stored assumptions with review status/source note, including the impatriati scenario and explicit following-year carry-forward status.
   - Optional PG-supplied `other_taxable_income_cents` and `other_credits_cents`, preserving null versus explicit reviewed zero.
   Keep VAT/tax percentages as raw inputs only; do not calculate their legal effect yet.
3. Add repository conversion between DB rows and engine dataclasses. Keep all calculations out of SQL/repository code.
4. Validate negative/over-allocated receipts and payments, unsupported recurrence, actual/forecast mixing, missing EU evidence/treatment references, and null versus explicit-zero PG inputs. Test round trips rather than calendar arithmetic.
5. Add focused schema/repository fixtures with `status: agent_estimate` where appropriate. These test data handling, not legal compliance.

## Verification

For every assumption, behavior, schema constraint, error path, and rule-group change made in this checkpoint:

1. Update `TRACEABILITY.md` with the assumption ID, statement, enforcement location, and exact test command.
2. Update `traceability.yaml` with stable IDs, exact importable code symbols/paths, pytest node IDs, and rule-group status.
3. Add the failing test before or alongside the implementation.
4. Do not mark anything `enforced` unless its exact test exists and passes.
5. Keep planned delivery assumptions/rules `planned`; do not claim future functionality.

Run:

```text
python -m tools.traceability_audit
python -m tools.rules_audit --year 2026
ruff check . && pytest -q
```

Keep iterating until all pass. The traceability audit must reject stale symbols, test nodes, documentation IDs, or unmapped rule IDs.

## Required checkpoint report

Report:

- Files created and design decisions requiring review.
- Tests run and results.
- Every `TO_VERIFY` item and every rule left unimplemented.
- Exactly which transaction/VAT cases are unsupported.
- Traceability IDs added/changed, with their exact code and test links.
- Any assumption or rule that remains planned, and the checks required before it can become enforced.
- Questions for the user and commercialista.
- Any proposed change to `AGENTS.md`, `DOMAIN.md`, `SPEC.md`, `TRACEABILITY.md`, or `traceability.yaml`.

Then **STOP**. Do not begin Checkpoint 1B, fixed-cost expansion, cash aggregation, IVA/INPS/IRPEF calculations, estimated reserves, the required-invoicing solver, or Streamlit until the user approves the next checkpoint.
