-- Owner draws are cash movements only. They are never business expenses,
-- deductible costs, or part of a tax calculation.

CREATE TABLE owner_draws (
    id INTEGER PRIMARY KEY,
    draw_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    record_type TEXT NOT NULL CHECK (record_type IN ('actual', 'forecast')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE INDEX ix_owner_draws_date ON owner_draws (draw_date);
