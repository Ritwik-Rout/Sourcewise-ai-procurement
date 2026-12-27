# SourceWise AI — Supplier Quotation Evaluation Platform

> **The cheapest quote is not always the cheapest order.**
> SourceWise AI checks every supplier quote on the same rules, ranks the real cost,
> warns about risk, answers policy questions with page citations — and leaves the
> final decision to a manager.

**Live demo:** _add your Render URL here_ · **Stack:** Python · FastAPI · SQLite · scikit-learn · HTML/CSS/JS

> ⚠️ All companies, suppliers, prices and policies in this repository are **synthetic demo data**.
> This is a portfolio rebuild of a team training project (Project Gladiator, LTIM OCI AI track).

![SourceWise AI](docs/screenshots/landing.png)

## The business problem
A manufacturer buys parts from many suppliers through RFQs (requests for quotation).
Comparing quotes by hand is slow and inconsistent: the lowest price may come from an
unapproved supplier, arrive late, carry tooling charges or short payment terms.
Suppliers phone for updates, the policy manual goes unread, and audits ask "why him?".

## What it does
| For | Feature |
|---|---|
| Buyer | Raise an RFQ in seconds; refused if dates are wrong or fewer than 3 approved suppliers are invited |
| Supplier | Sees only its own invitations; submits one quote; e-mails/phones/PAN are masked; manipulative notes are blocked |
| Rules engine | 13 checks per quote, costs to the paisa (payment credit, tooling, rating loading), ranking, budget/should-cost/last-price/contract checks |
| Automation | Clean RFQs up to ₹2,00,000 are awarded automatically; the rest go to a review queue |
| ML warnings | Outcome prediction, fair-price estimate and quote-note condition (trained on synthetic history) |
| Category Manager | Decides assessments **someone else** opened; only allowed actions; award letter drafted; full audit trail |
| Chatbot | RFQ status and item questions from the database; policy answers from the manual with page citations; refuses off-topic questions |

**Worked example (RFQ-260118):** 2,400 ceiling fan motors, five quotes. The ₹360 and ₹380 quotes are excluded
(unapproved supplier, late). Malwa Motors wins at ₹412.50 — award value **₹10,03,117.81**.

## Architecture
```
Browser (static/ HTML+CSS+JS)
        │  JSON over /api  (token sign-in, role permissions)
FastAPI  app/main.py
 ├─ rules engine     app/quote_tools.py, app/rfq_store.py   (no AI calculates anything)
 ├─ ML models        app/ml.py          (outcome, price, note)
 ├─ assessment flow  app/assessment.py  (evidence → risk → policy → recommend → human decision)
 ├─ chatbot          app/assistant.py + app/knowledge.py (TF-IDF search with citations)
 ├─ guardrails       app/guardrails.py  (PII masking, injection blocking)
 └─ SQLite           app/db/schema.sql (14 tables, 2 views, 1 trigger), connection.py, repository.py
```

## Run locally
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000 (first start takes ~15 s while models train). API docs: `/docs`.

Demo accounts: `buyer.neha` / `Buyer@2026`, `catmgr.anita` / `Category@2026`, `supplier.sup104` / `Supplier@2026`.

## Tests
```bash
pip install -r requirements-dev.txt
pytest -q
```
17 tests check the documented results (costs to the paisa, every designed RFQ, roles, segregation of duties, guardrails, chat).

## Honest limitations
- **Synthetic data:** the original lab datasets and policy PDFs were not kept; this data was written to follow the original rules.
- **AI writing is optional:** the original used OCI Generative AI with five LangGraph agents. Here the summaries are rule-based by default;
  set `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` (any OpenAI-compatible API) to switch on AI-written text. Bad AI output always falls back to the rules.
- **Policy search** uses TF-IDF instead of OCI embeddings.
- **Demo storage:** on free hosting the database resets when the server restarts; use "Reset demo data" any time.
- **Shared demo:** all visitors share one demo database.

## My contribution (original team project)
I was the Database Engineer (M1): `schema.sql`, `connection.py`, `repository.py` and the Dockerfile.
Those files are reused here nearly unchanged in `app/db/`.
