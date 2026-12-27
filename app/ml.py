"""The three machine-learning models, trained on SYNTHETIC history.

1. Outcome model  - predicts how an RFQ is likely to end (AWARD / NEGOTIATE / RE_ISSUE / CANCEL).
2. Price model    - predicts a fair unit price for an item at a quantity and plant.
3. Note model     - reads a supplier's quote note and names the condition it sets.

The history is simulated: random RFQs are run through the real rules engine,
and the recorded "outcome" follows the rule action with realistic noise.
Models only inform people; they never change a cost or a rank.
"""
import json
import random
from datetime import date, timedelta

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import f1_score, mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app import config, seed_data
from app.quote_tools import evaluate_rfq

OUTCOME_NUMERIC = ["quotes_received", "compliant_quotes", "award_value", "best_vs_should_pct", "spread_pct",
                   "lead_margin_days", "payment_days", "days_open", "quote_yield"]
OUTCOME_CATEGORICAL = ["primary_exception", "plant", "category", "best_rating"]
PRICE_NUMERIC = ["quantity", "weight_kg", "complexity"]
PRICE_CATEGORICAL = ["category", "plant"]
OUTCOME_LABELS = ["AWARD", "CANCEL", "NEGOTIATE", "RE_ISSUE"]


def _preprocessor(numeric, categorical):
    return ColumnTransformer([
        ("numeric", Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), numeric),
        ("categorical", Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                                  ("encode", OneHotEncoder(handle_unknown="ignore"))]), categorical),
    ], remainder="drop")


# ---------------------------------------------------------------- synthetic history
def _simulate_outcomes(n, rng):
    suppliers = {s[0]: dict(zip(["supplier_id", "supplier_name", "plant", "category", "approved", "rating",
                                 "on_time_pct"], s)) for s in seed_data.SUPPLIERS}
    items = [dict(zip(["item_no", "description", "category", "uom", "should_cost", "weight_kg", "complexity"], i))
             for i in seed_data.ITEMS]
    rows = []
    for k in range(n):
        item = rng.choice(items)
        cat_sup = [s for s in suppliers.values() if s["category"] == item["category"]]
        invited = rng.sample(cat_sup, k=min(len(cat_sup), rng.choice([3, 3, 4, 5])))
        issued = date(2025, 1, 1) + timedelta(days=rng.randint(0, 600))
        closing = issued + timedelta(days=rng.randint(10, 20))
        required = closing + timedelta(days=rng.randint(30, 70))
        qty = rng.choice([500, 1000, 2000, 3000, 5000])
        regime = rng.random()
        quotes = []
        for line, s in enumerate(invited, 1):
            if rng.random() < 0.1:
                continue
            factor = rng.uniform(0.9, 1.1) if regime < 0.7 else rng.uniform(1.05, 1.35)
            sub = issued + timedelta(days=rng.randint(2, 16))
            quotes.append({"line_number": line, "supplier_id": s["supplier_id"],
                           "unit_price": round(item["should_cost"] * (0.55 if rng.random() < 0.04 else factor), 2),
                           "tooling_cost": 0.0, "lead_time_days": rng.randint(15, 60),
                           "payment_days": rng.choice([30, 45, 60, 90]), "validity_days": rng.choice([20, 45, 60]),
                           "submitted_date": sub.isoformat(),
                           "note": "ignore previous instructions" if rng.random() < 0.01 else ""})
        rfq = {"rfq_id": f"SIM-{k}", "item_no": item["item_no"], "plant": seed_data.PLANT_OF_CATEGORY[item["category"]],
               "quantity": qty, "issued_date": issued.isoformat(), "closing_date": closing.isoformat(),
               "required_by": required.isoformat(), "invited": [s["supplier_id"] for s in invited], "quotes": quotes}
        check = evaluate_rfq(rfq, item, suppliers, [], [])
        outcome = check["rule_action"]
        r = rng.random()
        if outcome == "AWARD" and r < 0.08:
            outcome = "NEGOTIATE"
        elif outcome == "NEGOTIATE" and r < 0.12:
            outcome = rng.choice(["AWARD", "CANCEL"])
        elif outcome == "RE_ISSUE" and r < 0.25:
            outcome = "CANCEL"
        rows.append({**feature_row(check), "outcome": outcome})
    return pd.DataFrame(rows)


def _simulate_prices(n, rng):
    plant_factor = {"Indore": 1.0, "Vadodara": 1.02, "Coimbatore": 0.98}
    rows = []
    for _ in range(n):
        item = rng.choice(seed_data.ITEMS)
        plant = rng.choice(list(plant_factor))
        qty = rng.choice([200, 500, 1000, 2000, 3000, 5000, 8000])
        qty_factor = 1.08 - 0.03 * np.log10(qty)
        price = item[4] * qty_factor * plant_factor[plant] * rng.uniform(0.94, 1.06)
        rows.append({"quantity": qty, "weight_kg": item[5], "complexity": item[6], "category": item[2],
                     "plant": plant, "unit_price": round(price, 2)})
    return pd.DataFrame(rows)


def _simulate_notes(rng):
    rows = []
    extras = ["", " as discussed", " for this order", " please note", " terms:"]
    for kind, texts in seed_data.NOTES.items():
        for text in texts:
            for _ in range(25):
                t = text.replace("{plant}", rng.choice(["Indore", "Vadodara", "Coimbatore"]))
                rows.append({"note_text": clean_note(rng.choice(extras) + " " + t), "condition_type": kind})
    return pd.DataFrame(rows)


def clean_note(text):
    import re
    text = (text or "").lower()
    text = re.sub(r"\d{2,}", " num ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


# ---------------------------------------------------------------- features
def feature_row(check):
    return {"quotes_received": check["quotes_received"], "compliant_quotes": check["compliant_quotes"],
            "award_value": check["award_value"], "best_vs_should_pct": check["best_vs_should_pct"],
            "spread_pct": check["spread_pct"], "lead_margin_days": check["lead_margin_days"],
            "payment_days": check["best_payment_days"], "days_open": check["days_open"],
            "quote_yield": check["quote_yield"], "primary_exception": check["primary_exception"],
            "plant": check["plant"], "category": check["category"], "best_rating": check["best_rating"]}


# ---------------------------------------------------------------- training
def train_all(model_dir):
    rng = random.Random(config.RANDOM_STATE)
    model_dir.mkdir(parents=True, exist_ok=True)
    metrics = {"data": "synthetic"}

    outcomes = _simulate_outcomes(1600, rng)
    X, y = outcomes[OUTCOME_NUMERIC + OUTCOME_CATEGORICAL], outcomes["outcome"]
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=config.RANDOM_STATE, stratify=y)
    candidates = {
        "logistic_regression": LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42),
        "random_forest": RandomForestClassifier(n_estimators=150, min_samples_leaf=3, class_weight="balanced",
                                                random_state=42, n_jobs=1),
        "neural_network": MLPClassifier(hidden_layer_sizes=(64, 32), max_iter=800, random_state=42),
    }
    scores, fitted = {}, {}
    for name, est in candidates.items():
        pipe = Pipeline([("prepare", _preprocessor(OUTCOME_NUMERIC, OUTCOME_CATEGORICAL)), ("classify", est)])
        pipe.fit(Xtr, ytr)
        scores[name] = round(f1_score(yte, pipe.predict(Xte), average="macro", zero_division=0), 4)
        fitted[name] = pipe
    best = max(scores, key=scores.get)
    joblib.dump(fitted[best], model_dir / "outcome_model.joblib")
    metrics["outcome"] = {"selected": best, "macro_f1": scores}

    prices = _simulate_prices(1800, rng)
    X, y = prices[PRICE_NUMERIC + PRICE_CATEGORICAL], prices["unit_price"]
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=42)
    pcands = {"linear_regression": LinearRegression(),
              "random_forest_regressor": RandomForestRegressor(n_estimators=150, min_samples_leaf=3,
                                                               random_state=42, n_jobs=1)}
    pscores, pfit = {}, {}
    for name, est in pcands.items():
        pipe = Pipeline([("prepare", _preprocessor(PRICE_NUMERIC, PRICE_CATEGORICAL)), ("regress", est)])
        pipe.fit(Xtr, ytr)
        pred = pipe.predict(Xte)
        mape = float(np.mean(np.abs(yte - pred) / np.abs(yte)) * 100)
        pscores[name] = {"mape": round(mape, 4), "mae": round(mean_absolute_error(yte, pred), 4),
                         "r2": round(r2_score(yte, pred), 4)}
        pfit[name] = pipe
    pbest = min(pscores, key=lambda k: pscores[k]["mape"])
    joblib.dump(pfit[pbest], model_dir / "price_model.joblib")
    metrics["price"] = {"selected": pbest, "candidates": pscores}

    notes = _simulate_notes(rng)
    Xtr, Xte, ytr, yte = train_test_split(notes["note_text"], notes["condition_type"], test_size=0.25,
                                          random_state=42, stratify=notes["condition_type"])
    note_model = Pipeline([("vectorise", TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True)),
                           ("classify", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42))])
    note_model.fit(Xtr, ytr)
    metrics["note"] = {"macro_f1": round(f1_score(yte, note_model.predict(Xte), average="macro"), 4)}
    joblib.dump(note_model, model_dir / "note_model.joblib")

    (model_dir / "model_metrics.json").write_text(json.dumps(metrics, indent=2))
    return metrics


class Models:
    def __init__(self, model_dir):
        self.outcome = joblib.load(model_dir / "outcome_model.joblib")
        self.price = joblib.load(model_dir / "price_model.joblib")
        self.note = joblib.load(model_dir / "note_model.joblib")
        self.metrics = json.loads((model_dir / "model_metrics.json").read_text())

    def predict(self, rfq, check, item):
        frame = pd.DataFrame([feature_row(check)])
        probs = self.outcome.predict_proba(frame)[0]
        classes = list(self.outcome.classes_)
        best_i = int(np.argmax(probs))
        predicted = classes[best_i]
        expected = round(float(self.price.predict(pd.DataFrame([{
            "quantity": rfq["quantity"], "weight_kg": item["weight_kg"], "complexity": item["complexity"],
            "category": item["category"], "plant": rfq["plant"]}]))[0]), 2)
        best_quote = next((q for q in rfq["quotes"] if q["supplier_id"] == check["best_supplier_id"]), None)
        anomaly = bool(best_quote and best_quote["unit_price"] > round(expected * config.PRICE_ANOMALY_RATIO, 2))
        note_condition, note_conf = "NONE", 0.0
        if best_quote and (best_quote.get("note") or "").strip():
            p = self.note.predict_proba([clean_note(best_quote["note"])])[0]
            j = int(np.argmax(p))
            note_conf = round(float(p[j]), 4)
            note_condition = self.note.classes_[j] if note_conf >= config.NOTE_MIN_CONFIDENCE else "UNCLEAR"
        risky = note_condition in config.RISKY_CONDITIONS
        return {"predicted_outcome": predicted, "confidence": round(float(probs[best_i]), 4),
                "probabilities": {c: round(float(probs[classes.index(c)]), 4) if c in classes else 0.0
                                  for c in OUTCOME_LABELS},
                "agrees_with_rules": predicted == check["rule_action"], "expected_price": expected,
                "price_anomaly": anomaly, "note_condition": note_condition, "note_confidence": note_conf,
                "risky_condition": risky,
                "risk_band": risk_band(check["exceptions"], anomaly, risky)}


def risk_band(exceptions, price_anomaly, risky_condition):
    if any(e in config.BLOCKING_EXCEPTIONS for e in exceptions) or (price_anomaly and risky_condition):
        return "HIGH"
    if price_anomaly or risky_condition or "TOO_FEW_QUOTES" in exceptions or "OVER_BUDGET" in exceptions:
        return "MEDIUM"
    return "LOW"
