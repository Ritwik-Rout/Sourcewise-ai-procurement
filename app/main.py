"""SourceWise AI - FastAPI service and web dashboard."""
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import List, Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import assessment as flow
from app import bootstrap, config, llm
from app.assistant import ChatAssistant
from app.db import repository as repo
from app.guardrails import is_injection, redact_pii
from app.rfq_store import (QuoteBlocked, QuoteNotAllowed, QuoteNotFound, RfqRefused, check_rfq, raise_rfq,
                           rfq_queue, submit_quote)
from app.security import has_permission, new_token, verify_password

LOCK = threading.RLock()
STATE = {}


def _load(reset=False):
    connection, models, index, summary = bootstrap.build(reset=reset)
    STATE.update(connection=connection, models=models, index=index, summary=summary,
                 chat=ChatAssistant(connection, index))


@asynccontextmanager
async def lifespan(_app):
    _load()
    yield


app = FastAPI(title="SourceWise AI", version="1.0.0", lifespan=lifespan,
              description="Supplier quotation evaluation platform (portfolio rebuild, synthetic data).")


def db():
    return STATE["connection"]


# ------------------------------------------------------------------ security
def require(permission=None):
    def dependency(authorization: Optional[str] = Header(default=None)):
        token = (authorization or "").removeprefix("Bearer ").strip()
        session = repo.get_active_session(db(), token, repo.now_iso()) if token else None
        if session is None:
            raise HTTPException(401, "Please sign in.")
        if permission and not has_permission(session["role"], permission):
            raise HTTPException(403, "Your role cannot do this.")
        return session
    return dependency


# ------------------------------------------------------------------ schemas
class SignIn(BaseModel):
    username: str
    password: str


class RfqRaise(BaseModel):
    item_no: str
    plant: Literal["Indore", "Vadodara", "Coimbatore"]
    quantity: int
    closing_date: str
    required_by: str
    invited: List[str]


class QuoteIn(BaseModel):
    unit_price: float = Field(gt=0)
    tooling_cost: float = Field(default=0.0, ge=0)
    lead_time_days: int = Field(gt=0)
    payment_days: int = Field(ge=0)
    validity_days: int = Field(gt=0)
    note: str = Field(default="", max_length=1000)


class DecisionIn(BaseModel):
    final_action: Literal["AWARD", "NEGOTIATE", "RE_ISSUE", "CANCEL"]
    comment: str = Field(min_length=config.MIN_COMMENT_CHARACTERS, max_length=500)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=config.CHAT_MAX_CHARACTERS)


class TextIn(BaseModel):
    text: str = Field(max_length=1000)


# ------------------------------------------------------------------ routes
@app.get("/api/health")
def health():
    return {"status": "ok", "indexed_chunks": len(STATE["index"].chunks),
            "models": ["outcome_model", "price_model", "note_model"], "as_of_date": config.AS_OF_DATE,
            "ai_writing": "on" if llm.enabled() else "off", "data": "synthetic"}


@app.post("/api/auth/sign-in")
def sign_in(body: SignIn):
    with LOCK:
        user = repo.get_user_by_username(db(), body.username.strip())
        if not user or not verify_password(body.password, user["password_hash"]):
            raise HTTPException(401, "Wrong username or password.")
        token = new_token()
        now = datetime.now(timezone.utc)
        expires = (now + timedelta(hours=config.SESSION_HOURS)).strftime("%Y-%m-%dT%H:%M:%S")
        repo.create_session(db(), token, user["user_id"], repo.now_iso(), expires)
    return {"token": token, "username": user["username"], "full_name": user["full_name"],
            "role": user["role"], "supplier_id": user["supplier_id"], "expires_at": expires}


@app.post("/api/auth/sign-out")
def sign_out(session=Depends(require())):
    with LOCK:
        repo.end_session(db(), session["token"], repo.now_iso())
    return {"signed_out": True}


@app.get("/api/auth/me")
def me(session=Depends(require())):
    return {k: session[k] for k in ("username", "full_name", "role", "supplier_id")}


@app.get("/api/dashboard")
def dashboard(session=Depends(require("queue"))):
    with LOCK:
        counts = repo.status_counts(db())
        queue = rfq_queue(db())
        exc = {}
        for row in queue:
            exc[row["primary_exception"]] = exc.get(row["primary_exception"], 0) + 1
        actions = {}
        for row in queue:
            actions[row["rule_action"]] = actions.get(row["rule_action"], 0) + 1
        awarded = sum(r["award_value_total"] for r in repo.list_supplier_summaries(db()))
        return {"status_counts": counts, "queue_size": len(queue), "awarded_value_total": round(awarded, 2),
                "awaiting_decision": len(repo.list_assessments(db(), "AWAITING_DECISION")),
                "queue_by_exception": exc, "queue_by_action": actions,
                "top_suppliers": repo.list_supplier_summaries(db())[:6],
                "model_metrics": STATE["models"].metrics, "as_of_date": config.AS_OF_DATE}


@app.get("/api/rfqs/queue")
def queue(session=Depends(require("queue"))):
    with LOCK:
        return rfq_queue(db())


@app.get("/api/rfqs/{rfq_id}")
def rfq_detail(rfq_id: str, session=Depends(require("rfq"))):
    with LOCK:
        rfq = repo.get_rfq(db(), rfq_id.upper())
        if rfq is None:
            raise HTTPException(404, f"I could not find RFQ {rfq_id}.")
        check = check_rfq(db(), rfq)
        item = repo.get_item(db(), rfq["item_no"])
        prediction = STATE["models"].predict(rfq, check, item) if check["quotes_received"] else None
        for q, e in zip(sorted(rfq["quotes"], key=lambda q: q["line_number"]), check["quotes"]):
            e["note"] = flow.safe_note(q, e)
        assessments = [a for a in repo.list_assessments(db()) if a["rfq_id"] == rfq["rfq_id"]]
        return {"rfq": {k: v for k, v in rfq.items() if k != "quotes"}, "item": item, "check": check,
                "prediction": prediction, "status_history": repo.get_status_history(db(), rfq["rfq_id"]),
                "assessments": assessments}


@app.get("/api/items")
def items(session=Depends(require())):
    with LOCK:
        return repo.list_items(db())


@app.get("/api/items/{item_no}/history")
def item_history(item_no: str, session=Depends(require("item"))):
    with LOCK:
        item = repo.get_item(db(), item_no.upper())
        if item is None:
            raise HTTPException(404, f"I could not find item {item_no}.")
        rfqs = [{k: r[k] for k in ("rfq_id", "closing_date", "status", "quantity", "award_value",
                                   "awarded_supplier_id")} for r in repo.list_item_rfqs(db(), item["item_no"])]
        return {"item": item, "rfqs": rfqs}


@app.get("/api/suppliers")
def suppliers(session=Depends(require("raise"))):
    with LOCK:
        return list(repo.suppliers_catalogue(db()).values())


@app.post("/api/rfqs", status_code=201)
def create_rfq(body: RfqRaise, session=Depends(require("raise"))):
    with LOCK:
        try:
            return raise_rfq(db(), body.model_dump(), config.AS_OF_DATE)
        except RfqRefused as error:
            raise HTTPException(422, f"The RFQ cannot be raised: {error}.")


@app.get("/api/supplier/rfqs")
def own_rfqs(session=Depends(require("own_rfqs"))):
    with LOCK:
        rows = repo.list_supplier_rfqs(db(), session["supplier_id"])
        for r in rows:
            r["quoted"], r["won"] = bool(r["quoted"]), bool(r["won"])
            rfq = repo.get_rfq(db(), r["rfq_id"])
            item = repo.get_item(db(), rfq["item_no"])
            r.update(description=item["description"], quantity=rfq["quantity"], plant=rfq["plant"],
                     required_by=rfq["required_by"], status_label=config.STATUS_LABELS[rfq["status"]],
                     can_quote=rfq["status"] == "OPEN" and rfq["closing_date"] >= config.AS_OF_DATE and not r["quoted"],
                     award_value=rfq["award_value"] if r["won"] else None)
        return rows


@app.post("/api/supplier/rfqs/{rfq_id}/quotes", status_code=201)
def quote(rfq_id: str, body: QuoteIn, session=Depends(require("quote"))):
    with LOCK:
        try:
            return submit_quote(db(), session["supplier_id"], rfq_id.upper(), body.model_dump(), config.AS_OF_DATE)
        except QuoteNotFound as e:
            raise HTTPException(404, str(e))
        except QuoteNotAllowed as e:
            raise HTTPException(409, str(e))
        except QuoteBlocked as e:
            raise HTTPException(422, str(e))


@app.post("/api/rfqs/{rfq_id}/assessments", status_code=201)
def open_assessment(rfq_id: str, session=Depends(require("assess"))):
    with LOCK:
        try:
            return flow.start(db(), STATE, rfq_id.upper(), session)
        except flow.AssessmentError as e:
            raise HTTPException(e.status, str(e))
        except Exception:
            raise HTTPException(502, "The assessment could not be completed. The RFQ is back in the queue; please try again.")


@app.get("/api/assessments")
def assessments(status: Optional[str] = None, session=Depends(require("decide"))):
    with LOCK:
        rows = repo.list_assessments(db(), status)
        for r in rows:
            opener = repo.get_user(db(), r["opened_by"])
            r["opened_by_name"] = opener["full_name"] if opener else None
        return rows


@app.get("/api/assessments/{assessment_id}")
def get_assessment(assessment_id: str, session=Depends(require("rfq"))):
    with LOCK:
        a = repo.get_assessment(db(), assessment_id)
        if a is None:
            raise HTTPException(404, f"Assessment {assessment_id} was not found.")
        rfq = repo.get_rfq(db(), a["rfq_id"])
        a["allowed_actions"] = check_rfq(db(), rfq)["allowed_actions"]
        opener = repo.get_user(db(), a["opened_by"])
        a["opened_by_name"] = opener["full_name"] if opener else None
        return a


@app.post("/api/assessments/{assessment_id}/decision")
def decision(assessment_id: str, body: DecisionIn, session=Depends(require("decide"))):
    with LOCK:
        try:
            return flow.decide(db(), assessment_id, session, body.final_action, body.comment)
        except flow.AssessmentError as e:
            raise HTTPException(e.status, str(e))


@app.post("/api/chat")
def chat(body: ChatIn, session=Depends(require("chat"))):
    with LOCK:
        return STATE["chat"].handle(session, body.message)


@app.post("/api/guardrails/preview")
def guardrail_preview(body: TextIn, session=Depends(require())):
    masked = redact_pii(body.text)
    return {"masked": masked["text"], "redacted": masked["redacted"], "blocked": is_injection(body.text)}


@app.get("/api/audit")
def audit(session=Depends(require("audit"))):
    with LOCK:
        calls = repo.list_llm_calls(db())
        decided = repo.list_assessments(db(), "DECIDED")
        return {"status_changes": repo.recent_status_history(db(), 40), "llm_calls": calls,
                "total_llm_calls": len(calls),
                "decisions": [{"assessment_id": a["assessment_id"], "rfq_id": a["rfq_id"],
                               **{k: a["decision"][k] for k in ("final_action", "decided_at", "comment",
                                                                "award_value", "agreed_with_recommendation")}}
                              for a in decided]}


@app.post("/api/demo/reset")
def demo_reset(session=Depends(require())):
    with LOCK:
        STATE["connection"].close()
        _load(reset=True)
    return {"reset": True, "summary": {k: v for k, v in STATE["summary"].items() if k != "tables"}}


app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(config.STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(config.STATIC_DIR / "index.html")
