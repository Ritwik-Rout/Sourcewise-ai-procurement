"""Search the procurement manual (TF-IDF cosine similarity with page citations)."""
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from app.db import repository as repo
from app.policy_manual import MANUAL


class PolicyIndex:
    def __init__(self, chunks):
        self.chunks = chunks
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        texts = [f"{c['section_title']}. {c['chunk_text']}" for c in chunks]
        self.matrix = self.vectorizer.fit_transform(texts)

    def search(self, question, top_k, min_score, documents=None):
        if not self.chunks:
            return []
        q = self.vectorizer.transform([question])
        scores = (self.matrix @ q.T).toarray().ravel()
        order = np.argsort(-scores, kind="stable")
        hits = []
        for i in order:
            c = self.chunks[i]
            if documents and c["document_name"] not in documents:
                continue
            score = round(float(scores[i]), 4)
            if score < min_score:
                break
            hits.append({**{k: c[k] for k in ("chunk_id", "document_name", "section_title", "page_number",
                                              "chunk_text")}, "score": score})
            if len(hits) == top_k:
                break
        return hits


def build_chunks():
    chunks, counters = [], {}
    for doc, page, title, text in MANUAL:
        counters[doc] = counters.get(doc, 0) + 1
        chunks.append({"chunk_id": f"{doc}-{counters[doc]:02d}", "document_name": f"{doc}.pdf",
                       "section_title": title, "page_number": page, "chunk_text": text})
    return chunks


def index_manual(connection):
    chunks = build_chunks()
    index = PolicyIndex(chunks)
    dense = index.matrix.toarray()
    repo.replace_knowledge_chunks(connection, [{**c, "vector": [round(float(v), 5) for v in dense[i]]}
                                               for i, c in enumerate(chunks)])
    return index


EXCEPTION_DOCUMENTS = {
    "SUSPICIOUS_QUOTE": "Supplier-Conduct-and-Suspicious-Bids.pdf", "NOT_INVITED": "Supplier-Conduct-and-Suspicious-Bids.pdf",
    "NO_COMPLIANT_QUOTE": "Competitive-Quotes-and-Single-Source.pdf", "TOO_FEW_QUOTES": "Competitive-Quotes-and-Single-Source.pdf",
    "OVER_BUDGET": "Negotiation-Guidelines.pdf", "ABOVE_CONTRACT_PRICE": "Rate-Contracts.pdf",
    "ABOVE_SHOULD_COST": "Should-Cost-and-Price-Benchmarks.pdf", "ABOVE_LAST_PRICE": "Should-Cost-and-Price-Benchmarks.pdf",
    "ABNORMALLY_LOW_PRICE": "Should-Cost-and-Price-Benchmarks.pdf", "UNAPPROVED_SUPPLIER": "Supplier-Approval-and-Rating.pdf",
    "LATE_QUOTE": "Quotation-Evaluation-and-Total-Cost.pdf", "SHORT_VALIDITY": "Quotation-Evaluation-and-Total-Cost.pdf",
    "LEAD_TIME_EXCEEDED": "Lead-Times-and-Delivery.pdf",
}
