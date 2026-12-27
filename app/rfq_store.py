"""Database-facing RFQ tools: evaluate, auto-award, queue, raise, quote, decide."""
from app import config
from app.db import repository as repo
from app.guardrails import is_injection, redact_pii
from app.quote_tools import build_queue, evaluate_rfq, award_value_of


class RfqRefused(ValueError):
    pass


def check_rfq(connection, rfq):
    item = repo.get_item(connection, rfq["item_no"])
    return evaluate_rfq(rfq, item, repo.suppliers_catalogue(connection), repo.list_contracts(connection),
                        repo.list_item_rfqs(connection, rfq["item_no"]))


def auto_award(connection, now):
    checked = awarded = 0
    for row in repo.list_rfqs_by_status(connection, "CLOSED"):
        rfq = repo.get_rfq(connection, row["rfq_id"])
        check = check_rfq(connection, rfq)
        checked += 1
        if (check["rule_action"] == "AWARD"
                and all(e in config.AUTO_AWARD_EXCEPTIONS for e in check["exceptions"])
                and check["award_value"] is not None
                and check["award_value"] <= config.AUTO_AWARD_LIMIT):
            repo.set_rfq_status(connection, rfq["rfq_id"], "AUTO_AWARDED", now,
                                check["award_value"], check["best_supplier_id"])
            awarded += 1
    return {"rfqs_checked": checked, "auto_awarded": awarded, "queued": checked - awarded}


def rfq_queue(connection):
    checks, rfqs = [], {}
    for row in repo.list_queue(connection):
        rfq = repo.get_rfq(connection, row["rfq_id"])
        rfqs[rfq["rfq_id"]] = rfq
        checks.append(check_rfq(connection, rfq))
    return build_queue(checks, rfqs)


def raise_rfq(connection, payload, as_of):
    invited = list(dict.fromkeys(payload.get("invited", [])))
    item = repo.get_item(connection, payload.get("item_no"))
    if item is None:
        raise RfqRefused(f"unknown item {payload.get('item_no')}")
    if int(payload.get("quantity", 0)) < 1:
        raise RfqRefused("the quantity must be at least 1")
    if payload["closing_date"] <= as_of:
        raise RfqRefused(f"the closing date must be after {as_of}")
    if payload["required_by"] <= payload["closing_date"]:
        raise RfqRefused("the required-by date must be after the closing date")
    if len(invited) < config.MIN_COMPLIANT_QUOTES:
        raise RfqRefused(f"invite at least {config.MIN_COMPLIANT_QUOTES} suppliers")
    for sid in invited:
        supplier = repo.get_supplier(connection, sid)
        if supplier is None:
            raise RfqRefused(f"unknown supplier {sid}")
        if supplier["category"] != item["category"]:
            raise RfqRefused(f"supplier {sid} does not supply {item['category']}")
        if not supplier["approved"]:
            raise RfqRefused(f"supplier {sid} is not approved")
    rfq_id = repo.next_rfq_id(connection, "RFQ-")
    repo.insert_rfq(connection, {"rfq_id": rfq_id, "item_no": item["item_no"], "plant": payload["plant"],
                                 "quantity": int(payload["quantity"]), "issued_date": as_of,
                                 "closing_date": payload["closing_date"], "required_by": payload["required_by"],
                                 "status": "OPEN"}, sorted(invited), repo.now_iso())
    budget = round(item["should_cost"] * int(payload["quantity"]) * (1 + config.BUDGET_TOLERANCE_PCT / 100), 2)
    return {"rfq_id": rfq_id, "status": "OPEN", "invited": sorted(invited), "budget": budget}


class QuoteNotFound(LookupError):
    pass


class QuoteNotAllowed(ValueError):
    pass


class QuoteBlocked(PermissionError):
    pass


def submit_quote(connection, supplier_id, rfq_id, payload, as_of):
    rfq = repo.get_rfq(connection, rfq_id)
    if rfq is None or supplier_id not in rfq["invited"]:
        raise QuoteNotFound(f"I could not find RFQ {rfq_id}.")
    if rfq["status"] != "OPEN" or rfq["closing_date"] < as_of or \
            any(q["supplier_id"] == supplier_id for q in rfq["quotes"]):
        raise QuoteNotAllowed(f"RFQ {rfq_id} is not accepting a quote from you now.")
    if is_injection(payload.get("note", "")):
        raise QuoteBlocked("The quote was blocked by the SourceWise safety policy.")
    masked = redact_pii(payload.get("note", ""))
    line = repo.insert_quote(connection, {
        "rfq_id": rfq_id, "supplier_id": supplier_id, "unit_price": payload["unit_price"],
        "tooling_cost": payload.get("tooling_cost", 0.0), "lead_time_days": payload["lead_time_days"],
        "payment_days": payload["payment_days"], "validity_days": payload["validity_days"],
        "submitted_date": as_of, "note": masked["text"]})
    return {"rfq_id": rfq_id, "line_number": line, "submitted_date": as_of,
            "redacted": masked["redacted"], "stored_note": masked["text"]}


def post_decision(connection, rfq_id, check, action, now):
    value = award_value_of(check, action)
    if action == "AWARD":
        repo.set_rfq_status(connection, rfq_id, config.ACTION_STATUS[action], now, value, check["best_supplier_id"])
    else:
        repo.set_rfq_status(connection, rfq_id, config.ACTION_STATUS[action], now)
    return value
