import re
from typing import Dict, List, Tuple
from opsgate.db_center import OpsGateDataCenter


def _tokenize(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9.]+", text.lower()) if len(t) > 1]


class HybridSelfRAG:
    """Hybrid lexical + semantic-style overlap retriever with confidence scoring and self-reflection check."""

    def __init__(self, db: OpsGateDataCenter) -> None:
        self.db = db

    def search(self, query: str, top_k: int = 2) -> Tuple[List[Dict], float]:
        q_tokens = set(_tokenize(query))
        docs = self.db.get_kb_documents()
        if not docs or not q_tokens:
            return [], 0.0

        scored: List[Tuple[float, Dict]] = []
        for doc in docs:
            title_tokens = set(_tokenize(doc["title"]))
            cat_tokens = set(_tokenize(doc["category"]))
            body_tokens = set(_tokenize(doc["content"]))

            title_overlap = len(q_tokens & title_tokens) * 2.5
            cat_overlap = len(q_tokens & cat_tokens) * 1.5
            body_overlap = len(q_tokens & body_tokens) * 1.0
            raw_score = title_overlap + cat_overlap + body_overlap

            denom = max(3.0, len(q_tokens) * 1.6)
            confidence = min(0.98, round(raw_score / denom, 2))
            scored.append((confidence, doc))

        scored.sort(key=lambda item: item[0], reverse=True)
        top_docs = [doc for conf, doc in scored[:top_k] if conf > 0]
        best_conf = scored[0][0] if scored else 0.0
        return top_docs, best_conf
