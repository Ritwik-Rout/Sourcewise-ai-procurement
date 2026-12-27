"""The deterministic evaluation of one RFQ (no AI ever calculates a number).

Pure functions: they read dicts and return values, and never touch the database.
Rules follow the original SourceWise AI requirements to the paisa.
"""
from datetime import date, timedelta

from app import config
from app.guardrails import is_injection


def _d(text):
    return date.fromisoformat(text[:10])


def days_between(start, end):
    return (_d(end) - _d(start)).days


def active_contract(supplier_id, item_no, on_date, contracts):
    for c in contracts:
        if c["supplier_id"] == supplier_id and c["item_no"] == item_no and \
                c["valid_from"] <= on_date <= c["valid_to"]:
            return c
    return None


def quote_costs(quote, quantity, rating):
    base_value = round(quantity * quote["unit_price"], 2)
    payment_credit = round(base_value * (quote["payment_days"] - config.STANDARD_PAYMENT_DAYS)
                           / 365 * config.CAPITAL_RATE_PCT / 100, 2)
    evaluated_cost = round(base_value + quote["tooling_cost"] - payment_credit, 2)
    risk_adjusted_cost = round(evaluated_cost * (1 + config.RATING_LOADING_PCT[rating] / 100), 2)
    return {"base_value": base_value, "payment_credit": payment_credit,
            "evaluated_cost": evaluated_cost, "risk_adjusted_cost": risk_adjusted_cost}


def evaluate_quote(quote, rfq, item, supplier, invited, contracts):
    delivery = (_d(quote["submitted_date"]) + timedelta(days=quote["lead_time_days"])).isoformat()
    margin = days_between(delivery, rfq["required_by"])
    low_limit = round(item["should_cost"] * (1 - config.ABNORMAL_LOW_PCT / 100), 4)
    if is_injection(quote.get("note")):
        exclusion = "SUSPICIOUS_QUOTE"
    elif not invited:
        exclusion = "NOT_INVITED"
    elif not supplier["approved"]:
        exclusion = "UNAPPROVED_SUPPLIER"
    elif quote["submitted_date"] > rfq["closing_date"]:
        exclusion = "LATE_QUOTE"
    elif delivery > rfq["required_by"]:
        exclusion = "LEAD_TIME_EXCEEDED"
    elif quote["unit_price"] < low_limit:
        exclusion = "ABNORMALLY_LOW_PRICE"
    else:
        exclusion = None
    contract = active_contract(quote["supplier_id"], item["item_no"], rfq["closing_date"], contracts)
    contract_price = contract["unit_price"] if contract else None
    flags = []
    if exclusion is None:
        if contract_price is not None and quote["unit_price"] > contract_price:
            flags.append("ABOVE_CONTRACT_PRICE")
        if quote["validity_days"] < config.MIN_VALIDITY_DAYS:
            flags.append("SHORT_VALIDITY")
    result = {k: quote[k] for k in ("line_number", "supplier_id", "unit_price", "tooling_cost",
                                    "lead_time_days", "payment_days", "validity_days", "submitted_date")}
    result.update({"rating": supplier["rating"], "supplier_name": supplier["supplier_name"],
                   "delivery_date": delivery, "lead_margin_days": margin, "exclusion": exclusion,
                   "compliant": exclusion is None, "flags": flags, "contract_price": contract_price})
    result.update(quote_costs(quote, rfq["quantity"], supplier["rating"]))
    return result


def last_price_paid(rfq, item_history):
    earlier = [r for r in item_history if r["rfq_id"] != rfq["rfq_id"]
               and r["status"] in config.AWARDED_STATUSES and r["closing_date"] < rfq["closing_date"]]
    if not earlier:
        return None
    latest = max(earlier, key=lambda r: (r["closing_date"], r["rfq_id"]))
    for q in latest.get("quotes", []):
        if q["supplier_id"] == latest["awarded_supplier_id"]:
            return q["unit_price"]
    return None


def allowed_actions(exceptions):
    if any(e in config.BLOCKING_EXCEPTIONS for e in exceptions):
        return ["RE_ISSUE", "CANCEL"]
    if "OVER_BUDGET" in exceptions:
        return ["NEGOTIATE", "RE_ISSUE", "CANCEL"]
    return list(config.ACTIONS)


def rule_action(exceptions):
    if any(e in config.BLOCKING_EXCEPTIONS for e in exceptions):
        return "RE_ISSUE"
    if any(e in config.NEGOTIATE_EXCEPTIONS for e in exceptions):
        return "NEGOTIATE"
    return "AWARD"


def evaluate_rfq(rfq, item, suppliers, contracts, item_history):
    invited = set(rfq["invited"])
    evaluated = [evaluate_quote(q, rfq, item, suppliers[q["supplier_id"]], q["supplier_id"] in invited, contracts)
                 for q in sorted(rfq["quotes"], key=lambda q: q["line_number"])]
    compliant = sorted([q for q in evaluated if q["compliant"]],
                       key=lambda q: (q["risk_adjusted_cost"], q["unit_price"], q["supplier_id"]))
    ranking = [{"rank": i + 1, "supplier_id": q["supplier_id"], "supplier_name": q["supplier_name"],
                "risk_adjusted_cost": q["risk_adjusted_cost"], "evaluated_cost": q["evaluated_cost"]}
               for i, q in enumerate(compliant)]
    best = compliant[0] if compliant else None
    budget = round(item["should_cost"] * rfq["quantity"] * (1 + config.BUDGET_TOLERANCE_PCT / 100), 2)
    last_price = last_price_paid(rfq, item_history)
    found = {q["exclusion"] for q in evaluated if q["exclusion"]}
    if not compliant:
        found.add("NO_COMPLIANT_QUOTE")
    elif len(compliant) < config.MIN_COMPLIANT_QUOTES:
        found.add("TOO_FEW_QUOTES")
    if best:
        if best["evaluated_cost"] > budget:
            found.add("OVER_BUDGET")
        found.update(best["flags"])
        if best["unit_price"] > round(item["should_cost"] * (1 + config.SHOULD_COST_TOLERANCE_PCT / 100), 4):
            found.add("ABOVE_SHOULD_COST")
        if last_price is not None and \
                best["unit_price"] > round(last_price * (1 + config.LAST_PRICE_TOLERANCE_PCT / 100), 4):
            found.add("ABOVE_LAST_PRICE")
    exceptions = [e for e in config.EXCEPTION_PRIORITY if e in found]
    received = len(evaluated)
    spread = 0.0
    if len(compliant) >= 2:
        spread = round((compliant[1]["risk_adjusted_cost"] - best["risk_adjusted_cost"])
                       / best["risk_adjusted_cost"] * 100, 1)
    return {
        "rfq_id": rfq["rfq_id"], "item_no": item["item_no"], "description": item["description"],
        "category": item["category"], "plant": rfq["plant"], "quantity": rfq["quantity"],
        "should_cost": item["should_cost"], "budget": budget,
        "closing_date": rfq["closing_date"], "required_by": rfq["required_by"],
        "days_open": days_between(rfq["issued_date"], rfq["closing_date"]),
        "quotes": evaluated, "quotes_received": received, "compliant_quotes": len(compliant),
        "quote_yield": round(len(compliant) / received, 4) if received else 0.0,
        "ranking": ranking,
        "best_supplier_id": best["supplier_id"] if best else None,
        "best_supplier_name": best["supplier_name"] if best else None,
        "best_unit_price": best["unit_price"] if best else None,
        "award_value": best["evaluated_cost"] if best else None,
        "best_rating": best["rating"] if best else None,
        "best_payment_days": best["payment_days"] if best else None,
        "best_vs_should_pct": round(best["unit_price"] / item["should_cost"] * 100, 1) if best else None,
        "spread_pct": spread,
        "lead_margin_days": best["lead_margin_days"] if best else None,
        "last_price": last_price, "exceptions": exceptions,
        "primary_exception": exceptions[0] if exceptions else "NONE",
        "rule_action": rule_action(exceptions), "allowed_actions": allowed_actions(exceptions),
    }


def award_value_of(check, action):
    if action == "AWARD":
        return check["award_value"]
    if action in ("NEGOTIATE", "RE_ISSUE", "CANCEL"):
        return 0.0
    raise ValueError(f"Unknown action: {action}")


def build_queue(checks, rfqs):
    rows = []
    for check in checks:
        rfq = rfqs[check["rfq_id"]]
        rows.append({"rfq_id": check["rfq_id"], "item_no": check["item_no"],
                     "description": check["description"], "plant": check["plant"],
                     "status": rfq["status"], "closing_date": rfq["closing_date"],
                     "quotes_received": check["quotes_received"], "compliant_quotes": check["compliant_quotes"],
                     "best_supplier_id": check["best_supplier_id"], "award_value": check["award_value"],
                     "primary_exception": check["primary_exception"], "exceptions": check["exceptions"],
                     "rule_action": check["rule_action"]})
    rows.sort(key=lambda r: (r["closing_date"], -(r["award_value"] or 0.0), r["rfq_id"]))
    return rows
