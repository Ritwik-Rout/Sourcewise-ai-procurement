"""The sourcing chatbot.

RFQ status and item questions are answered from the database (no AI needed).
Policy questions are answered from the manual with citations; when an AI key
is configured the answer is written by the model from the same passages.
"""
import re

from app import config, llm
from app.db import repository as repo
from app.guardrails import screen_input, screen_output
from app.assessment import inr

RFQ_PATTERN = re.compile(r"\bRFQ-\d{6}\b", re.I)
ITEM_PATTERN = re.compile(r"\bITM-\d{4}\b", re.I)


def status_line(rfq_id, rfq, supplier_id=None):
    if rfq is None or (supplier_id and supplier_id not in rfq["invited"]):
        return f"I could not find RFQ {rfq_id}."
    text = f"RFQ {rfq_id} is {config.STATUS_LABELS[rfq['status']]} (last updated {rfq['updated_at'][:10]})."
    if rfq["status"] in config.AWARDED_STATUSES and rfq["award_value"] is not None and \
            (supplier_id is None or rfq["awarded_supplier_id"] == supplier_id):
        text += f" Award value: {inr(rfq['award_value'])}."
    return text


class ChatAssistant:
    def __init__(self, connection, index):
        self.connection = connection
        self.index = index
        self.memory = {}

    def handle(self, user, message):
        screened = screen_input(message)
        question = screened["text"]
        cited, calls = [], []
        if not screened["allowed"]:
            answer, kind = config.BLOCKED_MESSAGE, "blocked"
        elif RFQ_PATTERN.search(question):
            ids = list(dict.fromkeys(m.upper() for m in RFQ_PATTERN.findall(question)))
            supplier = user["supplier_id"] if user["role"] == "SUPPLIER" else None
            answer = " ".join(status_line(i, repo.get_rfq(self.connection, i), supplier) for i in ids)
            kind = "status"
        elif ITEM_PATTERN.search(question):
            parts = []
            for i in dict.fromkeys(m.upper() for m in ITEM_PATTERN.findall(question)):
                item = repo.get_item(self.connection, i)
                if item is None:
                    parts.append(f"I could not find item {i}.")
                else:
                    count = len(repo.list_item_rfqs(self.connection, i))
                    parts.append(f"Item {i}: {item['description']} ({item['category']}), bought per {item['uom']}; "
                                 f"{count} RFQs on record.")
            answer, kind = " ".join(parts), "item"
        else:
            hits = self.index.search(question, config.TOP_K, config.MIN_SCORE)
            if not hits:
                answer, kind = config.CHAT_REFUSAL, "refused"
            else:
                kind, cited = "policy", [h["chunk_id"] for h in hits]
                answer = None
                if llm.enabled():
                    context = "\n".join(f"[{h['chunk_id']}] (page {h['page_number']}) {h['chunk_text']}" for h in hits)
                    history = "\n".join(self.memory.get(user["user_id"], [])[-6:]) or "(none)"
                    prompt = ("Answer the purchasing question ONLY from the passages below, in two or three sentences, "
                              "and cite passage ids in square brackets. If they do not answer it, say so.\n"
                              f"Passages:\n{context}\nConversation so far:\n{history}\nQuestion: {question}")
                    reply = llm.call_model(prompt, "chat_policy", calls)
                    answer = screen_output(reply) if reply else None
                if answer is None:
                    top = hits[0]
                    answer = (f"{top['chunk_text']} (Source: {top['document_name']}, page {top['page_number']}, "
                              f"section \"{top['section_title']}\".)")
        turn_id = repo.insert_chat_turn(self.connection, user["user_id"], question, answer, kind, cited)
        if calls:
            repo.insert_llm_calls(self.connection, "chat", str(turn_id), calls)
        if kind != "blocked":
            self.memory.setdefault(user["user_id"], []).extend([f"user: {question}", f"assistant: {answer}"])
        hits_out = []
        if kind == "policy":
            hits_out = [h for h in self.index.search(question, config.TOP_K, config.MIN_SCORE)]
        return {"turn_id": turn_id, "answer": answer, "answer_type": kind, "cited_chunks": cited,
                "sources": hits_out, "redacted": screened["redacted"],
                "written_by": "ai" if calls else "rules"}
