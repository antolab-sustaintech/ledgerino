-- Ledgerino initial shadow-ledger schema.
-- Structural validation only: no tax calculations and no legal conclusions.

CREATE TABLE scenarios (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1))
) STRICT;

CREATE UNIQUE INDEX ux_scenarios_single_default
    ON scenarios (is_default) WHERE is_default = 1;

CREATE TABLE assumptions (
    id INTEGER PRIMARY KEY,
    scenario_id INTEGER REFERENCES scenarios (id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('unknown', 'my_assumption', 'professional_confirmed')),
    source_note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE UNIQUE INDEX ux_assumptions_default_key
    ON assumptions (key) WHERE scenario_id IS NULL;
CREATE UNIQUE INDEX ux_assumptions_scenario_key
    ON assumptions (scenario_id, key) WHERE scenario_id IS NOT NULL;

CREATE TABLE counterparties (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    country_code TEXT NOT NULL CHECK (
        length(country_code) = 2 AND country_code GLOB '[A-Z][A-Z]'
    ),
    is_business INTEGER NOT NULL CHECK (is_business IN (0, 1)),
    vat_id TEXT,
    vat_status TEXT NOT NULL CHECK (vat_status IN ('not_required', 'provided', 'verified')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (vat_status = 'not_required' AND vat_id IS NULL)
        OR (vat_status IN ('provided', 'verified') AND vat_id IS NOT NULL)
    )
) STRICT;

CREATE TABLE invoices (
    id INTEGER PRIMARY KEY,
    counterparty_id INTEGER NOT NULL REFERENCES counterparties (id) ON DELETE RESTRICT,
    record_type TEXT NOT NULL CHECK (record_type IN ('actual', 'forecast')),
    document_kind TEXT NOT NULL CHECK (document_kind IN ('invoice', 'credit_note')),
    document_number TEXT,
    issue_date TEXT,
    currency TEXT NOT NULL DEFAULT 'EUR' CHECK (currency = 'EUR'),
    treatment TEXT NOT NULL CHECK (treatment IN ('domestic', 'eu_b2b_services')),
    treatment_rule_id TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('draft', 'issued', 'cancelled', 'planned', 'confirmed')
    ),
    cassa_rivalsa_cents INTEGER NOT NULL DEFAULT 0 CHECK (cassa_rivalsa_cents >= 0),
    bollo_cents INTEGER NOT NULL DEFAULT 0 CHECK (bollo_cents >= 0),
    ritenuta_cents INTEGER NOT NULL DEFAULT 0 CHECK (ritenuta_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (ritenuta_cents <= total_cents),
    CHECK (
        (record_type = 'actual' AND status IN ('draft', 'issued', 'cancelled'))
        OR (record_type = 'forecast' AND status IN ('planned', 'confirmed'))
    ),
    CHECK (status NOT IN ('issued', 'confirmed') OR issue_date IS NOT NULL)
) STRICT;

CREATE INDEX ix_invoices_counterparty ON invoices (counterparty_id);
CREATE INDEX ix_invoices_issue_date ON invoices (issue_date);
CREATE INDEX ix_invoices_record_status ON invoices (record_type, status);

CREATE TABLE invoice_lines (
    id INTEGER PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    line_number INTEGER NOT NULL CHECK (line_number > 0),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    net_cents INTEGER NOT NULL CHECK (net_cents >= 0),
    iva_rate_pct TEXT NOT NULL,
    iva_cents INTEGER NOT NULL CHECK (iva_cents >= 0),
    iva_nature_code TEXT,
    UNIQUE (invoice_id, line_number)
) STRICT;

CREATE TABLE receipts (
    id INTEGER PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices (id) ON DELETE RESTRICT,
    receipt_date TEXT NOT NULL,
    cash_received_cents INTEGER NOT NULL CHECK (cash_received_cents >= 0),
    tax_withheld_cents INTEGER NOT NULL CHECK (tax_withheld_cents >= 0),
    record_type TEXT NOT NULL CHECK (record_type IN ('actual', 'forecast')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (cash_received_cents + tax_withheld_cents > 0)
) STRICT;

CREATE INDEX ix_receipts_invoice ON receipts (invoice_id);
CREATE INDEX ix_receipts_date ON receipts (receipt_date);

CREATE TABLE expenses (
    id INTEGER PRIMARY KEY,
    supplier_name TEXT NOT NULL CHECK (length(trim(supplier_name)) > 0),
    category_key TEXT NOT NULL CHECK (length(trim(category_key)) > 0),
    record_type TEXT NOT NULL CHECK (record_type IN ('actual', 'forecast')),
    document_number TEXT,
    document_date TEXT,
    taxable_amount_cents INTEGER NOT NULL CHECK (taxable_amount_cents >= 0),
    iva_cents INTEGER NOT NULL CHECK (iva_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    iva_detraibile_bp INTEGER NOT NULL CHECK (iva_detraibile_bp BETWEEN 0 AND 10000),
    deducibile_bp INTEGER NOT NULL CHECK (deducibile_bp BETWEEN 0 AND 10000),
    asset_treatment TEXT NOT NULL CHECK (
        asset_treatment IN ('expense', 'capitalize', 'unsupported')
    ),
    treatment_rule_id TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (taxable_amount_cents + iva_cents = total_cents)
) STRICT;

CREATE INDEX ix_expenses_category ON expenses (category_key);
CREATE INDEX ix_expenses_record_type ON expenses (record_type);

CREATE TABLE expense_payments (
    id INTEGER PRIMARY KEY,
    expense_id INTEGER NOT NULL REFERENCES expenses (id) ON DELETE RESTRICT,
    payment_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    record_type TEXT NOT NULL CHECK (record_type IN ('actual', 'forecast')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE INDEX ix_expense_payments_expense ON expense_payments (expense_id);
CREATE INDEX ix_expense_payments_date ON expense_payments (payment_date);

CREATE TABLE fixed_cost_schedules (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL CHECK (length(trim(label)) > 0),
    category_key TEXT NOT NULL CHECK (length(trim(category_key)) > 0),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    recurrence TEXT NOT NULL CHECK (recurrence IN ('once', 'monthly', 'quarterly', 'yearly')),
    start_date TEXT NOT NULL,
    end_date TEXT,
    day_of_month INTEGER CHECK (day_of_month BETWEEN 1 AND 31),
    month_of_year INTEGER CHECK (month_of_year BETWEEN 1 AND 12),
    record_type TEXT NOT NULL CHECK (record_type IN ('actual', 'forecast')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (end_date IS NULL OR end_date >= start_date),
    CHECK (recurrence != 'once' OR end_date IS NULL),
    CHECK (recurrence NOT IN ('monthly', 'quarterly') OR day_of_month IS NOT NULL),
    CHECK (
        recurrence != 'yearly'
        OR (day_of_month IS NOT NULL AND month_of_year IS NOT NULL)
    )
) STRICT;

CREATE TABLE opening_cash (
    id INTEGER PRIMARY KEY,
    as_of_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    record_type TEXT NOT NULL CHECK (record_type IN ('actual', 'forecast')),
    account_label TEXT NOT NULL DEFAULT 'Business account',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE tax_payments (
    id INTEGER PRIMARY KEY,
    tax_kind TEXT NOT NULL CHECK (tax_kind IN ('iva', 'inps', 'irpef', 'addizionali', 'other')),
    liability_key TEXT,
    due_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    record_type TEXT NOT NULL CHECK (record_type IN ('actual', 'manual_forecast')),
    payment_date TEXT,
    source_note TEXT NOT NULL DEFAULT '',
    review_status TEXT NOT NULL CHECK (
        review_status IN ('unknown', 'my_assumption', 'professional_confirmed')
    ),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (record_type = 'actual' AND payment_date IS NOT NULL)
        OR (record_type = 'manual_forecast' AND payment_date IS NULL)
    )
) STRICT;

CREATE INDEX ix_tax_payments_due_date ON tax_payments (due_date);
CREATE INDEX ix_tax_payments_liability ON tax_payments (liability_key);

CREATE TABLE year_tax_inputs (
    tax_year INTEGER PRIMARY KEY CHECK (tax_year BETWEEN 2000 AND 2100),
    other_taxable_income_cents INTEGER CHECK (other_taxable_income_cents >= 0),
    other_credits_cents INTEGER CHECK (other_credits_cents >= 0),
    status TEXT NOT NULL CHECK (status IN ('missing', 'my_assumption', 'professional_confirmed')),
    source_note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        status = 'missing'
        OR (other_taxable_income_cents IS NOT NULL AND other_credits_cents IS NOT NULL)
    ),
    CHECK (
        status != 'missing'
        OR (other_taxable_income_cents IS NULL AND other_credits_cents IS NULL)
    )
) STRICT;
