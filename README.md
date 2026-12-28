<img width="1366" height="1054" alt="landing" src="https://github.com/user-attachments/assets/424cb6ae-d801-4ed4-858b-01502e872847" />
<img width="1366" height="1054" alt="landing" src="https://github.com/user-attachments/assets/22d8fd48-b9b5-4bc4-a985-713b4e3aca3c" />
# SourceWise AI — Supplier Quotation Evaluation Platform

> **The cheapest quote is not always the cheapest order.**
> SourceWise AI checks every supplier quote on the same rules, calculates the real cost, warns about risk, answers policy questions with page citations — and leaves the final decision to a manager.

**Live demo:** https://sourcewise-ai-fran.onrender.com · **API docs:** https://sourcewise-ai-fran.onrender.com/docs · **Stack:** Python · FastAPI · SQLite · scikit-learn · HTML/CSS/JS

> ⚠️ All companies, suppliers, prices and policies are **synthetic demo data**. This is a portfolio rebuild of a team training project. Hosted on a free plan, so the first visit after inactivity can take about a minute.

docs/screenshots/landing.png

---

## The business problem

A manufacturer buys parts from many suppliers through **RFQs (Requests for Quotation)**. Comparing quotes by hand is slow and inconsistent:

- The **lowest price** may come from an **unapproved supplier** or arrive **after the deadline**.
- Tooling charges, payment terms and supplier ratings change the **real cost**, but are easy to miss.
- Suppliers phone the buying team for status updates.
- The procurement policy manual is long and rarely read.
- Auditors later ask, *"Why was this supplier chosen?"* and the reasoning is not recorded.

## The solution

SourceWise AI turns quote comparison into a consistent, explainable and auditable workflow:

1. **Rules decide what is valid.** Every quote passes the same checks and its real cost is calculated to the paisa.
2. **Low-risk work is automated.** Clean RFQs up to ₹2,00,000 are awarded automatically.
3. **People decide the rest.** Larger or unusual RFQs go to a Category Manager with evidence, risks and policy citations.
4. **Everything is recorded.** Every status change and decision is stored for audit.

## Who uses it

| User | What they do |
|---|---|
| **Buyer** | Raises RFQs, reviews evaluated quotes, opens assessments |
| **Supplier** | Sees only its own invitations, submits one private quote per RFQ, checks results |
| **Category Manager** | Makes the final decision on assessments opened by someone else |

## Key features

| Area | What it does |
|---|---|
| RFQ creation | Rejects wrong dates or fewer than 3 approved suppliers |
| Quote evaluation | 13 checks per quote; payment credit, tooling and rating loading included in the evaluated cost |
| Ranking and checks | Budget, should-cost, last-price and rate-contract comparisons |
| Automation | Clean RFQs up to ₹2,00,000 awarded automatically; the rest go to a review queue |
| ML warnings | Outcome prediction, fair-price estimate and quote-note classification (advisory only) |
| Segregation of duties | The person who opens an assessment cannot approve it |
| Supplier letters | Award or negotiation letter drafted from the decision |
| Policy chatbot | RFQ status and item answers from the database; policy answers from the manual with page citations; off-topic questions refused |
| Privacy and safety | E-mails, phone numbers and PAN masked; manipulative quote notes flagged and excluded |
| Audit trail | Status history, decisions and whether the manager agreed with the recommendation |

## Worked example — RFQ-260118

**2,400 ceiling fan motors for Indore, five quotes received.**

| Supplier | Unit price | Result |
|---|---|---|
| Chambal Motors | ₹360.00 | Excluded — supplier not approved |
| Rewa Motors | ₹380.00 | Excluded — arrived after closing date |
| **Malwa Motors** | **₹412.50** | **Best value — evaluated cost ₹10,03,117.81** |

The two cheapest quotes cannot win. The award stays within the **₹10,56,000** budget, and the final decision still goes to a Category Manager.

## Try the demo

Open the https://sourcewise-ai-fran.onrender.com and sign in:

| Role | Username | Password |
|---|---|---|
| Buyer | `buyer.neha` | `Buyer@2026` |
| Category Manager | `catmgr.anita` | `Category@2026` |
| Supplier (Malwa Motors) | `supplier.sup104` | `Supplier@2026` |

**Suggested walkthrough**

1. Sign in as the **Buyer** and open **RFQ-260118**.
2. See why the two cheapest quotes are excluded, then open an assessment.
3. Sign in as the **Category Manager**, open **Decisions** and choose Award or Negotiate.
4. Ask the chatbot: *"What is the status of RFQ-260118?"* and *"How many compliant quotations are needed?"*
5. Sign in as the **Supplier** to see the restricted supplier view.

Use **Reset demo data** in the sidebar to restore the original data at any time.

## Architecture

```
Browser (static/ HTML + CSS + JavaScript)
        │  JSON over /api  (token sign-in, role permissions)
FastAPI  app/main.py
 ├─ rules engine     app/quote_tools.py, app/rfq_store.py   (all calculations are rule-based)
 ├─ ML models        app/ml.py            (outcome, price, note)
 ├─ assessment flow  app/assessment.py    (evidence → risk → policy → recommendation → human decision)
 ├─ chatbot          app/assistant.py + app/knowledge.py   (TF-IDF policy search with citations)
 ├─ guardrails       app/guardrails.py    (PII masking, injection detection)
 └─ SQLite           app/db/  schema.sql (14 tables, 2 views, 1 trigger), connection.py, repository.py
```

| Technology | Why it was chosen |
|---|---|
| FastAPI | Fast Python API with automatic validation and interactive docs |
| SQLite | Simple file-based database, enough for a single-server demo |
| scikit-learn | Lightweight models for advisory warnings |
| HTML/CSS/JavaScript | Responsive dashboard served by the same app, with no separate frontend build |
| Render | Free hosting connected directly to GitHub |

## Project structure

```
app/            FastAPI app, rules engine, ML, assessment flow, chatbot, guardrails
app/db/         SQLite schema, connection and repository
static/         Dashboard (HTML, CSS, JavaScript)
tests/          Automated tests
docs/           Screenshots
render.yaml     Render deployment configuration
```

## Run locally (optional, for developers)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m app.bootstrap
uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000` on the same computer. This local address works only while the app runs on your machine; everyone else should use the live demo link.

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

17 automated tests check costs to the paisa, every designed RFQ, role permissions, segregation of duties, guardrails and chatbot answers.

## Honest limitations

- **Synthetic data:** the original datasets and policy documents were not kept; this data was written to follow the original business rules.
- **AI writing is optional:** summaries are rule-based by default. Set `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` (any OpenAI-compatible API) to switch on AI-written text; bad AI output falls back to the rules.
- **Policy search** uses TF-IDF keyword search rather than vector embeddings.
- **Demo storage:** on free hosting the database resets when the server restarts.
- **Shared demo:** all visitors use the same demo database.

## Future improvements

- PostgreSQL for permanent storage and multiple users
- E-mail notifications to suppliers and managers
- Vector search for better policy answers
- Supplier performance dashboard based on delivery and quality history
