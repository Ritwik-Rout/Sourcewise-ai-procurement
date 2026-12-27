"""The assessment workflow: from a closed RFQ to a Category Manager's decision.

The original project ran this as a LangGraph graph with five AI agents. This
rebuild keeps the same steps and the same safety rules; the written summaries
are rule-based templates, upgraded to AI text only when an AI key is configured.

Steps: load RFQ -> evaluate quotes -> predict -> retrieve policy -> evidence ->
risk -> policy summary -> recommend -> (pause for a human) -> award letter -> record.
"""
import json
import uuid

from app import config, llm
from app.db import repository as repo
from app.guardrails import redact_pii, screen_output
from app.knowledge import EXCEPTION_DOCUMENTS
from app.quote_tools import award_value_of
from app.rfq_store import check_rfq, post_decision


class AssessmentError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def inr(v):
    """Indian digit grouping: 1003117.81 -> 'Rs 10,03,117.81'."""
    if v is None:
        return "none"
    whole, frac = f"{abs(v):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    text = ",".join(groups + [tail]) if groups else tail
    return f"{'-' if v < 0 else ''}Rs {text}.{frac}"


_money = inr


def safe_note(quote, evaluated):
    if evaluated["exclusion"] == "SUSPICIOUS_QUOTE":
        return config.WITHHELD_NOTE
    return redact_pii(quote.get("note", "")).get("text") or "none"


def evidence_text(rfq, check):
    best = check["best_supplier_name"]
    lines = [f"{check['quotes_received']} quotes received for {rfq['quantity']:,} x {check['description']} "
             f"({check['plant']}); {check['compliant_quotes']} passed every check."]
    for q in check["quotes"]:
        if q["exclusion"]:
            lines.append(f"{q['supplier_name']} ({q['supplier_id']}) at {inr(q['unit_price'])} was excluded: "
                         f"{config.EXCEPTION_LABELS[q['exclusion']].lower()}.")
    if best:
        lines.append(f"Best value: {best} at {inr(check['best_unit_price'])} a unit, evaluated cost "
                     f"{_money(check['award_value'])} against a budget of {_money(check['budget'])}.")
    else:
        lines.append("No quote can be awarded.")
    return " ".join(lines)


def risk_text(check, prediction, supplier):
    parts = [f"Risk band {prediction['risk_band']}."]
    parts.append(f"Expected fair unit price {inr(prediction['expected_price'])}"
                 + ("; the best price looks unusually high." if prediction["price_anomaly"] else "; the best price looks normal."))
    if prediction["note_condition"] != "NONE":
        parts.append(f"The best quote's note sets a {prediction['note_condition'].lower()} condition"
                     + (" that needs checking." if prediction["risky_condition"] else "."))
    if supplier:
        parts.append(f"{supplier['supplier_name']} is rated {supplier['rating']} with "
                     f"{round(supplier['on_time_pct'] * 100)}% on-time delivery.")
    parts.append(f"History-based prediction: {prediction['predicted_outcome']} "
                 f"(confidence {prediction['confidence']:.2f}), "
                 + ("agreeing with the rules." if prediction["agrees_with_rules"] else "different from the rules - worth a look."))
    return " ".join(parts)


def policy_text(hits):
    if not hits:
        return "No policy passage was found for these exceptions; the decision rests on the evaluation facts."
    return " ".join(f"[{h['chunk_id']}, page {h['page_number']}] {h['chunk_text']}" for h in hits)


def parse_recommendation(reply, allowed):
    try:
        data = json.loads(reply[reply.index("{"): reply.rindex("}") + 1])
        action, reason = str(data["action"]).strip().upper(), str(data["reason"]).strip()
        if action in allowed and reason:
            return {"action": action, "reason": reason}
    except (ValueError, KeyError, TypeError):
        pass
    return None


def start(connection, deps, rfq_id, user):
    rfq = repo.get_rfq(connection, rfq_id)
    if rfq is None:
        raise AssessmentError(404, f"I could not find RFQ {rfq_id}.")
    if rfq["status"] != "CLOSED":
        raise AssessmentError(409, f"RFQ {rfq_id} is not waiting for evaluation.")
    repo.set_rfq_status(connection, rfq_id, "UNDER_REVIEW", repo.now_iso())
    try:
        rfq = repo.get_rfq(connection, rfq_id)
        item = repo.get_item(connection, rfq["item_no"])
        check = check_rfq(connection, rfq)
        prediction = deps["models"].predict(rfq, check, item)
        supplier = repo.get_supplier(connection, check["best_supplier_id"]) if check["best_supplier_id"] else None
        docs = ["Procurement-Policy.pdf"] + [EXCEPTION_DOCUMENTS[e] for e in check["exceptions"] if e in EXCEPTION_DOCUMENTS]
        hits = deps["index"].search(f"policy for {' '.join(check['exceptions']).lower().replace('_', ' ')} "
                                    f"rules recommend {check['rule_action'].lower()}",
                                    top_k=4, min_score=0.0, documents=set(docs))
        calls = []
        evidence = evidence_text(rfq, check)
        risk = risk_text(check, prediction, supplier)
        policy = policy_text(hits)
        recommendation = {"action": check["rule_action"], "source": "rules",
                          "reason": "Recommended by the procurement rules: "
                                    + (", ".join(config.EXCEPTION_LABELS[e].lower() for e in check["exceptions"])
                                       or "no exceptions") + "."}
        if llm.enabled():
            prompt = (f"You advise a purchasing manager. Allowed actions: {', '.join(check['allowed_actions'])}. "
                      f"Rule action: {check['rule_action']}.\nEvidence: {evidence}\nRisk: {risk}\nPolicy: {policy}\n"
                      'Reply with ONE JSON object: {"action": "...", "reason": "one or two sentences"}')
            reply = llm.call_model(prompt, "recommendation_agent", calls)
            parsed = parse_recommendation(reply, check["allowed_actions"]) if reply else None
            if parsed:
                recommendation = {"action": parsed["action"], "source": "llm", "reason": screen_output(parsed["reason"])}
        assessment_id = "SWA-" + uuid.uuid4().hex[:8].upper()
        repo.insert_assessment(connection, {
            "assessment_id": assessment_id, "rfq_id": rfq_id, "opened_by": user["user_id"],
            "opened_at": repo.now_iso(), "status": "AWAITING_DECISION", "exceptions": check["exceptions"],
            "rule_action": check["rule_action"], "best_supplier_id": check["best_supplier_id"],
            "award_value": check["award_value"], "ranking": check["ranking"], "risk_band": prediction["risk_band"],
            "expected_price": prediction["expected_price"], "note_condition": prediction["note_condition"],
            "model_outcome": prediction["predicted_outcome"], "model_confidence": prediction["confidence"],
            "recommended_action": recommendation["action"], "recommendation_source": recommendation["source"],
            "recommendation_reason": recommendation["reason"], "evidence_summary": evidence,
            "risk_summary": risk, "policy_summary": policy, "cited_chunks": [h["chunk_id"] for h in hits]})
        if calls:
            repo.insert_llm_calls(connection, "assessment", assessment_id, calls)
        return repo.get_assessment(connection, assessment_id)
    except Exception:
        repo.set_rfq_status(connection, rfq_id, "CLOSED", repo.now_iso())  # fail safe: back to the queue
        raise


def award_letter(rfq, check, supplier, action, value):
    name = supplier["supplier_name"] if supplier else "Invited suppliers"
    item = f"{rfq['quantity']:,} x {check['description']} ({check['item_no']})"
    if action == "AWARD":
        best = next(q for q in check["quotes"] if q["supplier_id"] == check["best_supplier_id"])
        body = (f"We are pleased to award you the order for {item} under {rfq['rfq_id']} at {inr(best['unit_price'])} "
                f"a unit, order value {inr(value)}, for delivery to our {rfq['plant']} plant by {best['delivery_date']}. "
                "A purchase order will follow.")
    elif action == "NEGOTIATE":
        price = f" Your quoted unit price was {inr(check['best_unit_price'])}." if check["best_unit_price"] else ""
        body = f"Before placing an order for {item} under {rfq['rfq_id']}, we would like to discuss your offer.{price} Our buyer will contact you."
    elif action == "RE_ISSUE":
        body = f"RFQ {rfq['rfq_id']} for {item} will be re-issued. You will receive a new invitation to quote."
    else:
        body = f"RFQ {rfq['rfq_id']} for {item} has been cancelled. Thank you for your quotation."
    return f"Dear {name},\n\n{body}\n\nRegards,\nPurchasing, Narmada Home Appliances Ltd"


def decide(connection, assessment_id, user, final_action, comment):
    assessment = repo.get_assessment(connection, assessment_id)
    if assessment is None:
        raise AssessmentError(404, f"Assessment {assessment_id} was not found.")
    if assessment["status"] != "AWAITING_DECISION":
        raise AssessmentError(409, f"Assessment {assessment_id} is not awaiting a decision.")
    if assessment["opened_by"] == user["user_id"]:
        raise AssessmentError(403, "The person who opened an assessment cannot decide it.")
    rfq = repo.get_rfq(connection, assessment["rfq_id"])
    check = check_rfq(connection, rfq)
    if final_action not in check["allowed_actions"]:
        raise AssessmentError(422, f"{final_action} is not allowed for this RFQ.")
    value = award_value_of(check, final_action)
    supplier = repo.get_supplier(connection, check["best_supplier_id"]) if check["best_supplier_id"] else None
    letter = award_letter(rfq, check, supplier, final_action, value)
    post_decision(connection, rfq["rfq_id"], check, final_action, repo.now_iso())
    repo.insert_decision(connection, {
        "assessment_id": assessment_id, "decided_by": user["user_id"], "decided_at": repo.now_iso(),
        "final_action": final_action,
        "agreed_with_recommendation": int(final_action == assessment["recommended_action"]),
        "comment": redact_pii(comment)["text"], "award_value": value, "award_letter": letter})
    repo.set_assessment_status(connection, assessment_id, "DECIDED")
    return repo.get_assessment(connection, assessment_id)
