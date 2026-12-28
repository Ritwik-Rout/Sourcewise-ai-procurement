# SourceWise AI — Supplier Quotation Evaluation Platform

> **The cheapest quote is not always the cheapest order.** SourceWise AI checks every supplier quote on the same rules, ranks the real cost, warns about risk, answers policy questions with page citations — and leaves the final decision to a manager.

## 🔗 Live demo: https://sourcewise-ai-fran.onrender.com

**Stack:** Python · FastAPI · SQLite · scikit-learn · HTML/CSS/JS · *Hosted on Render's free plan: the server sleeps when idle, so the first visit can take about a minute.*

> ⚠️ All companies, suppliers, prices and policies in this repository are **synthetic demo data**. This is a portfolio rebuild of a team training project.

docs/screenshots/landing.png

## The business problem

A manufacturer buys parts from many suppliers through RFQs (requests for quotation). Comparing quotes by hand is slow and inconsistent: the lowest price may come from an unapproved supplier, arrive late, carry tooling charges or short payment terms. Suppliers phone for updates, the policy manual goes unread, and audits ask "why him?".

## What it does

| For | Feature |
|---|---|
| Buyer | Raise an RFQ in seconds; refused if dates are wrong or fewer than 3 approved suppliers are invited |
| Supplier | Sees only its own invitations; submits one quote; e-mails/phones/PAN are masked; manipulative notes are flagged and excluded |
| Rules engine | 13 checks per quote, costs to the paisa (payment credit, tooling, rating loading), ranking, budget/should-cost/last-price/contract checks |
| Automation | Clean RFQs up to ₹2,00,000 are awarded automatically; the rest go to a review queue |
| ML warnings | Outcome prediction, fair-price estimate and quote-note condition (trained on synthetic history) |
| Category Manager | Decides assessments **someone else** opened; only allowed actions; supplier letter drafted; full audit trail |
| Chatbot | RFQ status and item questions from the database; policy answers from the manual with page citations; refuses off-topic questions |

**Worked example (RFQ-260118):** 2,400 ceiling fan motors, five quotes. The ₹360 and ₹380 quotes are excluded (unapproved supplier, late). Malwa Motors wins at ₹412.50 — award value **₹10,03,117.81** against a ₹10,56,000 budget.

## Try the demo

Open the https://sourcewise-ai-fran.onrender.com and sign in with any of these accounts:

| Role | Username | Password |
|---|---|---|
| Buyer | `buyer.neha` | `Buyer@2026` |
| Category Manager | `catmgr.anita` | `Category@2026` |
| Supplier (Malwa Motors) | `supplier.sup104` | `Supplier@2026` |

Suggested path: sign in as the buyer → open **RFQ-260118** → open an assessment → sign in as the Category Manager → decide → ask the chatbot *"What is the status of RFQ-260118?"*

Online API docs: https://sourcewise-ai-fran.onrender.com/docs

## Architecture

```
Browser (static/ HTML+CSS+JS)
        │  JSON over /api  (token sign-in, role permissions)
FastAPI  app/main.py
 ├─ rules engine     app/quote_tools.py, app/rfq_store.py   (no AI calculates anything)
 ├─ ML models        app/ml.py            (outcome, price, note)
 ├─ assessment flow  app/assessment.py  (evidence → risk → policy → recommend → human decision)
 ├─ chatbot          app/assistant.py + app/knowledge.py (TF-IDF search with citations)
 ├─ guardrails       app/guardrails.py  (PII masking, injection blocking)
 └─ SQLite           app/db/schema.sql (14 tables, 2 views, 1 trigger), connection.py, repository.py
```

## Run locally (optional, for developers)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m app.bootstrap
uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000` on the same computer. This address works only while the app is running locally; everyone else should use the live demo link above.

## Deploy on Render (free plan)

| Setting | Value |
|---|---|
| Language | Python 3 |
| Build command | `pip install -r requirements.txt && python -m app.bootstrap` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |

The build command creates the database and trains the models during the build, so the app starts quickly on the free plan.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

17 tests check the documented results (costs to the paisa, every designed RFQ, roles, segregation of duties, guardrails, chat).

## Honest limitations

- **Synthetic data:** the original datasets and policy PDFs were not kept; this data was written to follow the original rules.
- **AI writing is optional:** summaries are rule-based by default; set `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` (any OpenAI-compatible API) to switch on AI-written text. Bad AI output always falls back to the rules.
- **Policy search** uses TF-IDF keyword search rather than vector embeddings.
- **Demo storage:** on free hosting the database resets when the server restarts; use "Reset demo data" any time.
- **Shared demo:** all visitors share one demo database.
- **Free plan sleep:** the first visit after inactivity can take about a minute.
