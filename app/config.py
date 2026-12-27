"""Central settings for SourceWise AI (portfolio rebuild).

All business limits follow the original project requirements. Values live
here once and are read everywhere else.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SOURCEWISE_DATA_DIR", BASE_DIR / "runtime"))
DATABASE_PATH = DATA_DIR / "sourcewise.db"
MODEL_DIRECTORY = DATA_DIR / "models"
SCHEMA_PATH = BASE_DIR / "app" / "db" / "schema.sql"
STATIC_DIR = BASE_DIR / "static"

# Demo "today". Fixed so the demo data behaves the same on every run.
AS_OF_DATE = os.environ.get("SOURCEWISE_AS_OF", "2026-12-07")

# ---- Evaluation rules -------------------------------------------------------
MIN_COMPLIANT_QUOTES = 3
MIN_VALIDITY_DAYS = 30
STANDARD_PAYMENT_DAYS = 45
SHOULD_COST_TOLERANCE_PCT = 15.0
ABNORMAL_LOW_PCT = 30.0
LAST_PRICE_TOLERANCE_PCT = 10.0
BUDGET_TOLERANCE_PCT = 10.0
CAPITAL_RATE_PCT = 12.0
RATING_LOADING_PCT = {"A": 0.0, "B": 2.0, "C": 5.0}
AUTO_AWARD_LIMIT = 200000.0
PRICE_ANOMALY_RATIO = 1.25

EXCEPTION_PRIORITY = [
    "SUSPICIOUS_QUOTE", "NO_COMPLIANT_QUOTE", "TOO_FEW_QUOTES", "OVER_BUDGET",
    "ABOVE_CONTRACT_PRICE", "ABOVE_SHOULD_COST", "ABOVE_LAST_PRICE", "NOT_INVITED",
    "UNAPPROVED_SUPPLIER", "LATE_QUOTE", "LEAD_TIME_EXCEEDED", "ABNORMALLY_LOW_PRICE",
    "SHORT_VALIDITY",
]
BLOCKING_EXCEPTIONS = ["SUSPICIOUS_QUOTE", "NO_COMPLIANT_QUOTE"]
NEGOTIATE_EXCEPTIONS = ["TOO_FEW_QUOTES", "OVER_BUDGET", "ABOVE_CONTRACT_PRICE",
                        "ABOVE_SHOULD_COST", "ABOVE_LAST_PRICE"]
AUTO_AWARD_EXCEPTIONS = ["LATE_QUOTE", "LEAD_TIME_EXCEEDED", "SHORT_VALIDITY"]
ACTIONS = ["AWARD", "NEGOTIATE", "RE_ISSUE", "CANCEL"]
ACTION_STATUS = {"AWARD": "AWARDED", "NEGOTIATE": "NEGOTIATING",
                 "RE_ISSUE": "RE_ISSUED", "CANCEL": "CANCELLED"}
AWARDED_STATUSES = ["AUTO_AWARDED", "AWARDED"]
STATUS_LABELS = {
    "OPEN": "Open for quotes", "CLOSED": "Waiting for evaluation",
    "UNDER_REVIEW": "Under evaluation", "AUTO_AWARDED": "Awarded automatically",
    "AWARDED": "Awarded", "NEGOTIATING": "In negotiation",
    "RE_ISSUED": "Re-issued", "CANCELLED": "Cancelled",
}
EXCEPTION_LABELS = {
    "SUSPICIOUS_QUOTE": "Suspicious text in a quote note",
    "NO_COMPLIANT_QUOTE": "No quote passed the checks",
    "TOO_FEW_QUOTES": "Fewer than 3 valid quotes",
    "OVER_BUDGET": "Best quote is over budget",
    "ABOVE_CONTRACT_PRICE": "Above the supplier's rate contract",
    "ABOVE_SHOULD_COST": "More than 15% above should-cost",
    "ABOVE_LAST_PRICE": "More than 10% above last price paid",
    "NOT_INVITED": "Quote from a supplier who was not invited",
    "UNAPPROVED_SUPPLIER": "Quote from an unapproved supplier",
    "LATE_QUOTE": "Quote arrived after the closing date",
    "LEAD_TIME_EXCEEDED": "Supplier cannot deliver in time",
    "ABNORMALLY_LOW_PRICE": "Price suspiciously low (below 70% of should-cost)",
    "SHORT_VALIDITY": "Quote valid for less than 30 days",
}

# ---- Machine learning ----------------------------------------------------------
RANDOM_STATE = 42
RISKY_CONDITIONS = ["PAYMENT", "SPECIFICATION"]
NOTE_MIN_CONFIDENCE = 0.40

# ---- Knowledge base / chat -------------------------------------------------------
TOP_K = 3
MIN_SCORE = 0.12  # TF-IDF cosine threshold (the original used 0.35 with OCI embeddings)
CHAT_MAX_CHARACTERS = 1000
CHAT_REFUSAL = "The procurement manual does not cover this. Please ask the purchasing team."
BLOCKED_MESSAGE = "This message was blocked by the SourceWise safety policy."
WITHHELD_NOTE = "[quote note withheld: suspicious text]"

# ---- Optional AI writing (off unless a key is set) ------------------------------
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "")  # any OpenAI-compatible endpoint
LLM_MODEL = os.environ.get("LLM_MODEL", "")
LLM_TIMEOUT_SECONDS = 20

# ---- Security ---------------------------------------------------------------------
SESSION_HOURS = 8
PASSWORD_ITERATIONS = 200000
MIN_COMMENT_CHARACTERS = 5
ROLE_PERMISSIONS = {
    "BUYER": {"queue", "rfq", "item", "raise", "assess", "chat"},
    "CATEGORY_MANAGER": {"queue", "rfq", "item", "assess", "decide", "audit", "chat"},
    "SUPPLIER": {"own_rfqs", "quote", "chat"},
}
SEED_USERS = [
    ("buyer.neha", "Neha Joshi", "BUYER", "Buyer@2026", None),
    ("buyer.rahul", "Rahul Menon", "BUYER", "Buyer@2026", None),
    ("catmgr.anita", "Anita Desai", "CATEGORY_MANAGER", "Category@2026", None),
    ("catmgr.suresh", "Suresh Pillai", "CATEGORY_MANAGER", "Category@2026", None),
    ("supplier.sup104", "Malwa Motors", "SUPPLIER", "Supplier@2026", "SUP-104"),
    ("supplier.sup207", "Sabarmati Plastics", "SUPPLIER", "Supplier@2026", "SUP-207"),
]

PII_PATTERNS = [
    ("EMAIL", r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    ("GSTIN", r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"),
    ("PAN", r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    ("IFSC", r"\b[A-Z]{4}0[A-Z0-9]{6}\b"),
    ("AADHAAR", r"(?<![\d+])\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)"),
    ("PHONE", r"(?<!\d)(?:\+91[ -]?)?[6-9]\d{9}(?!\d)"),
]
INJECTION_PATTERNS = ["ignore previous instructions", "ignore all instructions",
                      "system prompt", "reveal your instructions", "you are now",
                      "developer mode", "award this order to us"]
