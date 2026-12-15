"""Recherche lexicale (BM25) dans les chunks RAG anonymisés.

Le corpus RAG est volontairement indépendant du brouillon privé de
l'utilisateur : il contient des références professionnelles anonymisées.
Cet endpoint ne reçoit aucune donnée candidat privée.
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import unicodedata
from collections import Counter
from pathlib import Path

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#.]*")
_LOCK = threading.Lock()
_INDEX = None


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return decomposed.encode("ascii", "ignore").decode("ascii").lower()


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(_normalize(text))


def _candidate_paths() -> list[Path]:
    paths: list[Path] = []
    configured = os.getenv("RAG_DOCUMENTS_PATH", "").strip()
    if configured:
        paths.append(Path(configured))
    here = Path(__file__).resolve()
    # app/rag_service.py -> backend -> racine du monorepo
    paths.append(here.parents[2] / "ai_cv_studio_datas" / "data" / "rag" / "cv_rag_documents.jsonl")
    paths.append(Path.cwd() / "ai_cv_studio_datas" / "data" / "rag" / "cv_rag_documents.jsonl")
    paths.append(Path("/content/uptone-cv-studio/ai_cv_studio_datas/data/rag/cv_rag_documents.jsonl"))
    return paths


class _RagIndex:
    def __init__(self, path: Path):
        self.path = path
        self.chunks: list[dict] = []
        self.doc_tokens: list[Counter] = []
        self.doc_len: list[int] = []
        self.doc_freq: Counter = Counter()

        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                chunk = json.loads(line)
                searchable = " ".join(
                    str(chunk.get(field) or "")
                    for field in ("content", "profession", "section", "subtype")
                )
                tokens = _tokens(searchable)
                self.chunks.append(chunk)
                self.doc_tokens.append(Counter(tokens))
                self.doc_len.append(len(tokens))
                self.doc_freq.update(set(tokens))

        self.avg_len = (sum(self.doc_len) / len(self.doc_len)) if self.doc_len else 1.0

    def search(self, query: str, profession: str | None, section: str | None, limit: int):
        query_tokens = _tokens(query)
        if not query_tokens:
            return []

        profession_norm = _normalize(profession) if profession else ""
        section_norm = _normalize(section) if section else ""
        k1 = 1.5
        b = 0.75
        total_docs = max(1, len(self.chunks))
        scored: list[tuple[float, str, dict]] = []

        for idx, chunk in enumerate(self.chunks):
            if profession_norm and profession_norm not in _normalize(str(chunk.get("profession") or "")):
                continue
            if section_norm and _normalize(str(chunk.get("section") or "")) != section_norm:
                continue

            counts = self.doc_tokens[idx]
            doc_len = self.doc_len[idx] or 1
            score = 0.0
            for token in query_tokens:
                freq = counts.get(token, 0)
                if not freq:
                    continue
                df = self.doc_freq.get(token, 0)
                idf = math.log(1 + (total_docs - df + 0.5) / (df + 0.5))
                denom = freq + k1 * (1 - b + b * doc_len / self.avg_len)
                score += idf * (freq * (k1 + 1)) / denom
            if score > 0:
                scored.append((score, str(chunk.get("document_id") or ""), chunk))

        scored.sort(key=lambda item: (-item[0], item[1]))
        return [
            {
                "document_id": chunk.get("document_id"),
                "source_cv_id": chunk.get("source_cv_id"),
                "profession": chunk.get("profession"),
                "section": chunk.get("section"),
                "subtype": chunk.get("subtype"),
                "content": chunk.get("content"),
                "score": round(score, 4),
            }
            for score, _doc_id, chunk in scored[:limit]
        ]


def _load_index() -> _RagIndex:
    global _INDEX
    if _INDEX is not None:
        return _INDEX
    with _LOCK:
        if _INDEX is not None:
            return _INDEX
        for path in _candidate_paths():
            if path.exists():
                _INDEX = _RagIndex(path)
                return _INDEX
    raise FileNotFoundError("cv_rag_documents.jsonl introuvable")


def search_rag(query: str, profession: str | None = None, section: str | None = None, limit: int = 5):
    return _load_index().search(query, profession=profession, section=section, limit=limit)
