"""Every read and write the application makes.

Each function takes the connection first, runs parameterised SQL, commits
after any write and returns plain Python values. No business rule lives here.
"""
import json
import re
from datetime import datetime, timezone

TEXT_KEEP_EMPTY = ["note"]
FLOAT_COLUMNS = {"on_time_pct", "should_cost", "weight_kg", "unit_price", "award_value", "tooling_cost"}
INT_COLUMNS = {"approved", "complexity", "quantity", "line_number", "lead_time_days",
               "payment_days", "validity_days"}
JSON_ASSESSMENT = ["exceptions", "ranking", "cited_chunks"]


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _dict(row):
    return dict(row) if row is not None else None


def _dicts(rows):
    return [dict(row) for row in rows]


def _value(column, value):
    if value is None:
        return "" if column in TEXT_KEEP_EMPTY else None
    text = str(value).strip()
    if text == "":
        return "" if column in TEXT_KEEP_EMPTY else None
    if column in FLOAT_COLUMNS:
        return float(text)
    if column in INT_COLUMNS:
        return int(float(text))
    return value


def _insert_rows(connection, table, rows, columns=None):
    inserted = 0
    for row in rows:
        cols = columns or list(row.keys())
        values = [_value(c, row.get(c)) for c in cols]
        sql = (f"INSERT OR IGNORE INTO {table} ({', '.join(cols)}) "
               f"VALUES ({', '.join('?' for _ in cols)})")
        inserted += connection.execute(sql, values).rowcount
    return inserted


# ---------- users and sessions ----------
def insert_user(connection, username, full_name, role, password_hash, supplier_id=None):
    existing = get_user_by_username(connection, username)
    if existing:
        return existing["user_id"]
    cur = connection.execute(
        "INSERT INTO users (username, full_name, password_hash, created_at, role, supplier_id) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (username, full_name, password_hash, now_iso(), role, supplier_id))
    connection.commit()
    return cur.lastrowid


def get_user_by_username(connection, username):
    return _dict(connection.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone())


def get_user(connection, user_id):
    return _dict(connection.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone())


def create_session(connection, token, user_id, created_at, expires_at):
    connection.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user_id, created_at, expires_at))
    connection.commit()


def get_active_session(connection, token, now):
    row = connection.execute(
        "SELECT s.token, s.expires_at, u.user_id, u.username, u.full_name, u.role, u.supplier_id "
        "FROM sessions s JOIN users u ON u.user_id = s.user_id "
        "WHERE s.token = ? AND s.signed_out_at IS NULL AND s.expires_at > ?",
        (token, now)).fetchone()
    return _dict(row)


def end_session(connection, token, now):
    cur = connection.execute(
        "UPDATE sessions SET signed_out_at = ? WHERE token = ? AND signed_out_at IS NULL", (now, token))
    connection.commit()
    return cur.rowcount > 0


# ---------- reference data and RFQs ----------
def load_reference_data(connection, suppliers, items, contracts):
    result = {
        "suppliers_inserted": _insert_rows(connection, "suppliers", suppliers),
        "items_inserted": _insert_rows(connection, "items", items),
        "contracts_inserted": _insert_rows(connection, "rate_contracts", contracts),
    }
    connection.commit()
    return result


def load_rfqs(connection, rfqs, invitations, quotes):
    stamp = now_iso()
    rfq_rows = [dict(row, updated_at=stamp) for row in rfqs]
    result = {
        "rfqs_inserted": _insert_rows(connection, "rfqs", rfq_rows),
        "invitations_inserted": _insert_rows(connection, "invitations", invitations),
        "quotes_inserted": _insert_rows(connection, "quotes", quotes),
    }
    connection.commit()
    return result


def get_supplier(connection, supplier_id):
    return _dict(connection.execute("SELECT * FROM suppliers WHERE supplier_id = ?", (supplier_id,)).fetchone())


def suppliers_catalogue(connection):
    return {row["supplier_id"]: dict(row) for row in connection.execute("SELECT * FROM suppliers")}


def get_item(connection, item_no):
    return _dict(connection.execute("SELECT * FROM items WHERE item_no = ?", (item_no,)).fetchone())


def list_items(connection):
    return _dicts(connection.execute("SELECT * FROM items ORDER BY item_no"))


def list_contracts(connection):
    return _dicts(connection.execute("SELECT * FROM rate_contracts ORDER BY contract_id"))


def _with_children(connection, rfq):
    rfq["quotes"] = _dicts(connection.execute(
        "SELECT * FROM quotes WHERE rfq_id = ? ORDER BY line_number", (rfq["rfq_id"],)))
    rfq["invited"] = [row[0] for row in connection.execute(
        "SELECT supplier_id FROM invitations WHERE rfq_id = ? ORDER BY supplier_id", (rfq["rfq_id"],))]
    return rfq


def get_rfq(connection, rfq_id):
    row = connection.execute("SELECT * FROM rfqs WHERE rfq_id = ?", (rfq_id,)).fetchone()
    return _with_children(connection, dict(row)) if row else None


def list_item_rfqs(connection, item_no):
    rows = connection.execute(
        "SELECT * FROM rfqs WHERE item_no = ? ORDER BY closing_date, rfq_id", (item_no,))
    return [_with_children(connection, dict(row)) for row in rows]


def list_rfqs_by_status(connection, status):
    return _dicts(connection.execute("SELECT * FROM rfqs WHERE status = ? ORDER BY rfq_id", (status,)))


def status_counts(connection):
    return {row[0]: row[1] for row in connection.execute(
        "SELECT status, COUNT(*) FROM rfqs GROUP BY status")}


def list_supplier_rfqs(connection, supplier_id):
    return _dicts(connection.execute(
        "SELECT r.rfq_id, r.item_no, r.closing_date, r.status, "
        "CASE WHEN EXISTS (SELECT 1 FROM quotes q WHERE q.rfq_id = r.rfq_id AND q.supplier_id = ?) "
        "THEN 1 ELSE 0 END AS quoted, "
        "CASE WHEN r.awarded_supplier_id = ? THEN 1 ELSE 0 END AS won "
        "FROM rfqs r JOIN invitations v ON v.rfq_id = r.rfq_id "
        "WHERE v.supplier_id = ? ORDER BY r.rfq_id",
        (supplier_id, supplier_id, supplier_id)))


def is_invited(connection, rfq_id, supplier_id):
    return connection.execute(
        "SELECT 1 FROM invitations WHERE rfq_id = ? AND supplier_id = ?", (rfq_id, supplier_id)
    ).fetchone() is not None


def list_queue(connection):
    return _dicts(connection.execute("SELECT * FROM v_rfq_queue ORDER BY rfq_id"))


def get_supplier_summary(connection, supplier_id):
    return _dict(connection.execute(
        "SELECT * FROM v_supplier_summary WHERE supplier_id = ?", (supplier_id,)).fetchone())


def list_supplier_summaries(connection):
    return _dicts(connection.execute(
        "SELECT * FROM v_supplier_summary ORDER BY award_value_total DESC, supplier_id"))


def set_rfq_status(connection, rfq_id, status, now, award_value=None, supplier_id=None):
    cur = connection.execute(
        "UPDATE rfqs SET status = ?, updated_at = ?, "
        "award_value = COALESCE(?, award_value), "
        "awarded_supplier_id = COALESCE(?, awarded_supplier_id) WHERE rfq_id = ?",
        (status, now, award_value, supplier_id, rfq_id))
    connection.commit()
    if cur.rowcount == 0:
        raise ValueError(f"Unknown RFQ: {rfq_id}")


def get_status_history(connection, rfq_id):
    return _dicts(connection.execute(
        "SELECT * FROM rfq_status_history WHERE rfq_id = ? ORDER BY history_id", (rfq_id,)))


def recent_status_history(connection, limit=25):
    return _dicts(connection.execute(
        "SELECT * FROM rfq_status_history ORDER BY history_id DESC LIMIT ?", (limit,)))


def next_rfq_id(connection, prefix):
    largest = 0
    for (rfq_id,) in connection.execute("SELECT rfq_id FROM rfqs"):
        digits = re.sub(r"\D", "", rfq_id)
        if digits:
            largest = max(largest, int(digits))
    return f"{prefix}{largest + 1:06d}"


def insert_rfq(connection, rfq, invited, now):
    cols = ["rfq_id", "item_no", "plant", "quantity", "issued_date", "closing_date",
            "required_by", "status", "award_value", "awarded_supplier_id"]
    connection.execute(
        f"INSERT INTO rfqs ({', '.join(cols)}, updated_at) VALUES ({', '.join('?' for _ in cols)}, ?)",
        [rfq.get(c) for c in cols] + [now])
    for supplier_id in invited:
        connection.execute("INSERT INTO invitations (rfq_id, supplier_id) VALUES (?, ?)",
                           (rfq["rfq_id"], supplier_id))
    connection.commit()


def insert_quote(connection, quote):
    line = connection.execute(
        "SELECT COALESCE(MAX(line_number), 0) + 1 FROM quotes WHERE rfq_id = ?",
        (quote["rfq_id"],)).fetchone()[0]
    cols = ["rfq_id", "supplier_id", "unit_price", "tooling_cost", "lead_time_days",
            "payment_days", "validity_days", "submitted_date", "note"]
    connection.execute(
        f"INSERT INTO quotes (line_number, {', '.join(cols)}) VALUES (?, {', '.join('?' for _ in cols)})",
        [line] + [quote.get(c) for c in cols])
    connection.commit()
    return line


# ---------- assessments and decisions ----------
def _decode_assessment(connection, row):
    record = dict(row)
    for key in JSON_ASSESSMENT:
        record[key] = json.loads(record[key])
    record["decision"] = _dict(connection.execute(
        "SELECT * FROM decisions WHERE assessment_id = ?", (record["assessment_id"],)).fetchone())
    return record


def insert_assessment(connection, record):
    data = dict(record)
    for key in JSON_ASSESSMENT:
        data[key] = json.dumps(data.get(key, []))
    cols = list(data.keys())
    connection.execute(
        f"INSERT INTO assessments ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
        [data[c] for c in cols])
    connection.commit()


def get_assessment(connection, assessment_id):
    row = connection.execute("SELECT * FROM assessments WHERE assessment_id = ?", (assessment_id,)).fetchone()
    return _decode_assessment(connection, row) if row else None


def list_assessments(connection, status=None):
    if status:
        rows = connection.execute(
            "SELECT * FROM assessments WHERE status = ? ORDER BY opened_at, assessment_id", (status,))
    else:
        rows = connection.execute("SELECT * FROM assessments ORDER BY opened_at, assessment_id")
    return [_decode_assessment(connection, row) for row in rows.fetchall()]


def set_assessment_status(connection, assessment_id, status):
    connection.execute("UPDATE assessments SET status = ? WHERE assessment_id = ?", (status, assessment_id))
    connection.commit()


def insert_decision(connection, record):
    cols = ["assessment_id", "decided_by", "decided_at", "final_action",
            "agreed_with_recommendation", "comment", "award_value", "award_letter"]
    cur = connection.execute(
        f"INSERT INTO decisions ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
        [record[c] for c in cols])
    connection.commit()
    return cur.lastrowid


# ---------- model calls, chat, knowledge ----------
def insert_llm_calls(connection, context_type, context_id, calls):
    for call in calls:
        connection.execute(
            "INSERT INTO llm_calls (context_type, context_id, purpose, prompt_characters, "
            "reply_characters, estimated_tokens, seconds, called_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (context_type, context_id, call["purpose"], call["prompt_characters"],
             call["reply_characters"], call["estimated_tokens"], call["seconds"], call["called_at"]))
    connection.commit()
    return len(calls)


def list_llm_calls(connection, context_type=None, context_id=None):
    sql, params = "SELECT * FROM llm_calls WHERE 1 = 1", []
    if context_type is not None:
        sql += " AND context_type = ?"
        params.append(context_type)
    if context_id is not None:
        sql += " AND context_id = ?"
        params.append(context_id)
    return _dicts(connection.execute(sql + " ORDER BY call_id", params))


def insert_chat_turn(connection, user_id, question, answer, answer_type, cited_chunks):
    cur = connection.execute(
        "INSERT INTO chat_turns (user_id, asked_at, question, answer, answer_type, cited_chunks) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, now_iso(), question, answer, answer_type, json.dumps(cited_chunks)))
    connection.commit()
    return cur.lastrowid


def list_chat_turns(connection, user_id=None, limit=None):
    sql, params = "SELECT * FROM chat_turns", []
    if user_id is not None:
        sql += " WHERE user_id = ?"
        params.append(user_id)
    sql += " ORDER BY turn_id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    rows = _dicts(connection.execute(sql, params))
    for row in rows:
        row["cited_chunks"] = json.loads(row["cited_chunks"])
    return rows


def replace_knowledge_chunks(connection, records):
    with connection:
        connection.execute("DELETE FROM knowledge_chunks")
        for r in records:
            connection.execute(
                "INSERT INTO knowledge_chunks (chunk_id, document_name, section_title, page_number, "
                "chunk_text, embedding) VALUES (?, ?, ?, ?, ?, ?)",
                (r["chunk_id"], r["document_name"], r["section_title"], r["page_number"],
                 r["chunk_text"], json.dumps(r["vector"])))
    return len(records)


def load_knowledge_chunks(connection):
    rows = connection.execute(
        "SELECT chunk_id, document_name, section_title, page_number, chunk_text, embedding "
        "FROM knowledge_chunks ORDER BY chunk_id")
    result = []
    for row in rows:
        record = dict(row)
        record["vector"] = json.loads(record.pop("embedding"))
        result.append(record)
    return result
