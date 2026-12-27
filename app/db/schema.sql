-- SourceWise AI: the system of record.
-- 14 tables, 2 views and 1 trigger. Every statement uses IF NOT EXISTS,
-- so running this file twice changes nothing.

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id TEXT PRIMARY KEY,
    supplier_name TEXT NOT NULL,
    plant TEXT NOT NULL CHECK (plant IN ('Indore', 'Vadodara', 'Coimbatore')),
    category TEXT NOT NULL CHECK (category IN ('MOTOR', 'PCB', 'PLASTIC', 'CASTING', 'CABLE', 'PACKAGING')),
    approved INTEGER NOT NULL CHECK (approved IN (0, 1)),
    rating TEXT NOT NULL CHECK (rating IN ('A', 'B', 'C')),
    on_time_pct REAL NOT NULL CHECK (on_time_pct BETWEEN 0 AND 1)
);

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('BUYER', 'CATEGORY_MANAGER', 'SUPPLIER')),
    supplier_id TEXT REFERENCES suppliers(supplier_id),
    CHECK ((role = 'SUPPLIER') = (supplier_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    signed_out_at TEXT
);

CREATE TABLE IF NOT EXISTS items (
    item_no TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('MOTOR', 'PCB', 'PLASTIC', 'CASTING', 'CABLE', 'PACKAGING')),
    uom TEXT NOT NULL,
    should_cost REAL NOT NULL CHECK (should_cost > 0),
    weight_kg REAL NOT NULL CHECK (weight_kg > 0),
    complexity INTEGER NOT NULL CHECK (complexity BETWEEN 1 AND 5)
);

CREATE TABLE IF NOT EXISTS rate_contracts (
    contract_id TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id),
    item_no TEXT NOT NULL REFERENCES items(item_no),
    unit_price REAL NOT NULL CHECK (unit_price > 0),
    valid_from TEXT NOT NULL,
    valid_to TEXT NOT NULL,
    CHECK (valid_from <= valid_to)
);

CREATE TABLE IF NOT EXISTS rfqs (
    rfq_id TEXT PRIMARY KEY,
    item_no TEXT NOT NULL REFERENCES items(item_no),
    plant TEXT NOT NULL CHECK (plant IN ('Indore', 'Vadodara', 'Coimbatore')),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    issued_date TEXT NOT NULL,
    closing_date TEXT NOT NULL,
    required_by TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'CLOSED', 'UNDER_REVIEW',
        'AUTO_AWARDED', 'AWARDED', 'NEGOTIATING', 'RE_ISSUED', 'CANCELLED')),
    award_value REAL CHECK (award_value IS NULL OR award_value >= 0),
    awarded_supplier_id TEXT REFERENCES suppliers(supplier_id),
    updated_at TEXT NOT NULL,
    CHECK (issued_date <= closing_date AND closing_date < required_by),
    CHECK ((awarded_supplier_id IS NULL) = (award_value IS NULL))
);

CREATE TABLE IF NOT EXISTS invitations (
    rfq_id TEXT NOT NULL REFERENCES rfqs(rfq_id),
    supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id),
    PRIMARY KEY (rfq_id, supplier_id)
);

CREATE TABLE IF NOT EXISTS quotes (
    rfq_id TEXT NOT NULL REFERENCES rfqs(rfq_id),
    line_number INTEGER NOT NULL,
    supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id),
    unit_price REAL NOT NULL CHECK (unit_price > 0),
    tooling_cost REAL NOT NULL CHECK (tooling_cost >= 0),
    lead_time_days INTEGER NOT NULL CHECK (lead_time_days > 0),
    payment_days INTEGER NOT NULL CHECK (payment_days >= 0),
    validity_days INTEGER NOT NULL CHECK (validity_days > 0),
    submitted_date TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (rfq_id, line_number),
    UNIQUE (rfq_id, supplier_id)
);

CREATE TABLE IF NOT EXISTS rfq_status_history (
    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
    rfq_id TEXT NOT NULL REFERENCES rfqs(rfq_id),
    old_status TEXT NOT NULL,
    new_status TEXT NOT NULL,
    changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assessments (
    assessment_id TEXT PRIMARY KEY,
    rfq_id TEXT NOT NULL REFERENCES rfqs(rfq_id),
    opened_by INTEGER NOT NULL REFERENCES users(user_id),
    opened_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('AWAITING_DECISION', 'DECIDED')),
    exceptions TEXT NOT NULL,
    rule_action TEXT NOT NULL,
    best_supplier_id TEXT,
    award_value REAL,
    ranking TEXT NOT NULL,
    risk_band TEXT NOT NULL CHECK (risk_band IN ('LOW', 'MEDIUM', 'HIGH')),
    expected_price REAL NOT NULL,
    note_condition TEXT NOT NULL,
    model_outcome TEXT NOT NULL,
    model_confidence REAL NOT NULL,
    recommended_action TEXT NOT NULL CHECK (recommended_action IN ('AWARD', 'NEGOTIATE', 'RE_ISSUE', 'CANCEL')),
    recommendation_source TEXT NOT NULL CHECK (recommendation_source IN ('llm', 'rules')),
    recommendation_reason TEXT NOT NULL,
    evidence_summary TEXT NOT NULL,
    risk_summary TEXT NOT NULL,
    policy_summary TEXT NOT NULL,
    cited_chunks TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decisions (
    decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id TEXT NOT NULL UNIQUE REFERENCES assessments(assessment_id),
    decided_by INTEGER NOT NULL REFERENCES users(user_id),
    decided_at TEXT NOT NULL,
    final_action TEXT NOT NULL CHECK (final_action IN ('AWARD', 'NEGOTIATE', 'RE_ISSUE', 'CANCEL')),
    agreed_with_recommendation INTEGER NOT NULL CHECK (agreed_with_recommendation IN (0, 1)),
    comment TEXT NOT NULL,
    award_value REAL NOT NULL CHECK (award_value >= 0),
    award_letter TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_calls (
    call_id INTEGER PRIMARY KEY AUTOINCREMENT,
    context_type TEXT NOT NULL CHECK (context_type IN ('assessment', 'chat')),
    context_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    prompt_characters INTEGER NOT NULL,
    reply_characters INTEGER NOT NULL,
    estimated_tokens INTEGER NOT NULL,
    seconds REAL NOT NULL,
    called_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_turns (
    turn_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    asked_at TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    answer_type TEXT NOT NULL CHECK (answer_type IN ('policy', 'status', 'item', 'refused', 'blocked')),
    cited_chunks TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    chunk_id TEXT PRIMARY KEY,
    document_name TEXT NOT NULL,
    section_title TEXT NOT NULL,
    page_number INTEGER NOT NULL CHECK (page_number >= 1),
    chunk_text TEXT NOT NULL,
    embedding TEXT NOT NULL
);

CREATE VIEW IF NOT EXISTS v_rfq_queue AS
SELECT r.rfq_id, r.item_no, i.description, i.category, r.plant, r.quantity,
       ROUND(r.quantity * i.should_cost, 2) AS should_cost_value,
       r.closing_date, r.status,
       (SELECT COUNT(*) FROM invitations v WHERE v.rfq_id = r.rfq_id) AS invited,
       COUNT(q.line_number) AS quotes_received,
       MIN(q.unit_price) AS lowest_unit_price
FROM rfqs r
JOIN items i ON i.item_no = r.item_no
LEFT JOIN quotes q ON q.rfq_id = r.rfq_id
WHERE r.status IN ('CLOSED', 'UNDER_REVIEW')
GROUP BY r.rfq_id, r.item_no, i.description, i.category, r.plant, r.quantity,
         i.should_cost, r.closing_date, r.status;

CREATE VIEW IF NOT EXISTS v_supplier_summary AS
SELECT s.supplier_id, s.supplier_name, s.category,
       (SELECT COUNT(*) FROM invitations v WHERE v.supplier_id = s.supplier_id) AS invitations,
       (SELECT COUNT(*) FROM quotes q WHERE q.supplier_id = s.supplier_id) AS quotes,
       (SELECT COUNT(*) FROM rfqs r WHERE r.awarded_supplier_id = s.supplier_id
            AND r.status IN ('AUTO_AWARDED', 'AWARDED')) AS awards,
       ROUND((SELECT COALESCE(SUM(r.award_value), 0) FROM rfqs r
            WHERE r.awarded_supplier_id = s.supplier_id
            AND r.status IN ('AUTO_AWARDED', 'AWARDED')), 2) AS award_value_total
FROM suppliers s;

CREATE TRIGGER IF NOT EXISTS trg_rfq_status_history
AFTER UPDATE OF status ON rfqs
WHEN OLD.status IS NOT NEW.status
BEGIN
    INSERT INTO rfq_status_history (rfq_id, old_status, new_status, changed_at)
    VALUES (NEW.rfq_id, OLD.status, NEW.status, NEW.updated_at);
END;
