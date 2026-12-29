"""External AI API clients (Gemini & Cohere) with tenacity retries and deterministic fallbacks."""

import base64
import hashlib
import math
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.config import get_settings


class RetryableAPIError(Exception):
    """Raised on HTTP 429, 5xx, or transient upstream errors."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(f"HTTP {status_code}: {message}")


def deterministic_embedding(text: str, dim: int = 768) -> List[float]:
    """
    Deterministic feature-hashing + n-gram embedding for DEMO_MODE=true.
    Maps unigrams and bigrams onto a normalized dense vector so semantic/lexical
    similarity works reliably with zero API keys.
    """
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if not tokens:
        vec[0] = 1.0
        return vec

    features = list(tokens) + [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        weight = 1.5 if "_" in feat else 1.0
        vec[idx] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _check_response_status(resp: httpx.Response) -> None:
    if resp.status_code == 429 or resp.status_code >= 500:
        raise RetryableAPIError(resp.status_code, resp.text[:300])
    resp.raise_for_status()


class GeminiClient:
    """Gemini API wrapper for embeddings, multimodal vision OCR, and cited generation."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        self.settings = get_settings()
        self._http_client = http_client

    @retry(
        retry=retry_if_exception_type((RetryableAPIError, httpx.TimeoutException, httpx.ConnectError)),
        wait=wait_exponential_jitter(multiplier=0.4, max=6.0),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _post_gemini(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.BASE_URL}/{path}?key={self.settings.gemini_api_key}"
        if self._http_client is not None:
            resp = await self._http_client.post(url, json=payload, timeout=30.0)
            _check_response_status(resp)
            return resp.json()
        async with httpx.AsyncClient() as client:
            resp = await client.post(url, json=payload, timeout=30.0)
            _check_response_status(resp)
            return resp.json()

    async def embed_text(self, text: str) -> List[float]:
        """Generate embedding via Gemini or deterministic fallback in DEMO_MODE."""
        if not self.settings.has_live_gemini:
            return deterministic_embedding(text, self.settings.embedding_dim)
        try:
            model = self.settings.gemini_embed_model
            data = await self._post_gemini(
                f"models/{model}:embedContent",
                {
                    "model": f"models/{model}",
                    "content": {"parts": [{"text": text}]},
                    "outputDimensionality": self.settings.embedding_dim,
                },
            )
            return data["embedding"]["values"]
        except Exception:
            return deterministic_embedding(text, self.settings.embedding_dim)

    async def extract_page_with_vision(
        self, image_bytes: bytes, mime_type: str, page_number: int
    ) -> Optional[str]:
        """Use Gemini Multimodal Vision to extract clean Markdown & HTML/Markdown tables."""
        if not self.settings.has_live_gemini:
            return None
        b64 = base64.b64encode(image_bytes).decode("ascii")
        prompt = (
            f"You are a document layout parser. Extract all text, headings, and tables from page {page_number}. "
            "Preserve tables as clean GitHub-flavored Markdown tables. "
            "Prefix each logical section with '## <Section Title>'."
        )
        data = await self._post_gemini(
            f"models/{self.settings.gemini_vision_model}:generateContent",
            {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": mime_type, "data": b64}},
                        ]
                    }
                ]
            },
        )
        candidates = data.get("candidates", [])
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts", [])
        return "\n".join(p.get("text", "") for p in parts).strip() or None

    async def generate_cited_answer(
        self,
        question: str,
        chunks: List[Dict[str, Any]],
    ) -> str:
        """Generate grounded answer with strict [Doc Name, p.X] citations."""
        if not chunks:
            return (
                "No authorized documents matched your query under your current tenant and role permissions."
            )

        if not self.settings.has_live_gemini:
            return self._deterministic_cited_answer(question, chunks)

        context_blocks = []
        for idx, c in enumerate(chunks, start=1):
            cite_tag = f"[{c['doc_title']}, p.{c['page_number']}]"
            context_blocks.append(
                f"Source {idx} {cite_tag} (chunk_id={c['chunk_id']}, section={c['section_title']}):\n{c['content']}"
            )
        context_str = "\n\n---\n\n".join(context_blocks)
        prompt = (
            "You are DocuVault AI, an enterprise RAG assistant. Answer the user's question using ONLY "
            "the provided sources. Every factual claim MUST include an inline citation in the exact format "
            "`[Doc Title, p.X]` matching the source header. Never invent citations or numbers.\n\n"
            f"Sources:\n{context_str}\n\nQuestion: {question}\n\nAnswer:"
        )
        try:
            data = await self._post_gemini(
                f"models/{self.settings.gemini_chat_model}:generateContent",
                {"contents": [{"parts": [{"text": prompt}]}]},
            )
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "\n".join(p.get("text", "") for p in parts).strip()
                if text:
                    return text
        except Exception:
            pass
        return self._deterministic_cited_answer(question, chunks)

    @staticmethod
    def _deterministic_cited_answer(question: str, chunks: List[Dict[str, Any]]) -> str:
        """High-precision deterministic extractive synthesis with exact [Doc Title, p.X] citations."""
        q_tokens = set(re.findall(r"[a-z0-9]+", question.lower()))
        lines: List[str] = []
        for chunk in chunks[:3]:
            cite = f"[{chunk['doc_title']}, p.{chunk['page_number']}]"
            content = chunk["content"].strip()
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", content) if s.strip()]
            scored_sents = sorted(
                sentences,
                key=lambda s: len(q_tokens & set(re.findall(r"[a-z0-9]+", s.lower()))),
                reverse=True,
            )
            snippet = " ".join(scored_sents[:2]) if scored_sents else content[:280]
            if len(snippet) > 320:
                snippet = snippet[:317] + "..."
            lines.append(f"- **{chunk['section_title']}**: {snippet} {cite}")

        header = f"Based on the authorized records retrieved for your query (*{question}*):\n\n"
        return header + "\n".join(lines)


class CohereRerankClient:
    """Cohere Rerank v3.5 client with tenacity retry on 429/5xx and graceful RRF fallback."""

    RERANK_URL = "https://api.cohere.com/v2/rerank"

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        self.settings = get_settings()
        self._http_client = http_client

    @retry(
        retry=retry_if_exception_type((RetryableAPIError, httpx.TimeoutException, httpx.ConnectError)),
        wait=wait_exponential_jitter(multiplier=0.3, max=4.0),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _call_cohere_rerank(
        self, query: str, documents: List[str], top_n: int
    ) -> Dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.settings.cohere_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.cohere_rerank_model,
            "query": query,
            "documents": documents,
            "top_n": top_n,
        }
        if self._http_client is not None:
            resp = await self._http_client.post(self.RERANK_URL, headers=headers, json=payload, timeout=15.0)
            _check_response_status(resp)
            return resp.json()
        async with httpx.AsyncClient() as client:
            resp = await client.post(self.RERANK_URL, headers=headers, json=payload, timeout=15.0)
            _check_response_status(resp)
            return resp.json()

    async def rerank(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_n: int = 5,
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """
        Rerank candidate chunks using Cohere.
        Returns (reranked_chunks, used_fallback_rrf).
        If Cohere is unavailable or returns 429/5xx after retries, falls back cleanly to RRF ordering.
        """
        if not candidates:
            return [], False

        if not self.settings.has_live_cohere:
            return self._local_cross_score_rerank(query, candidates, top_n), True

        try:
            docs = [f"{c.get('section_title', '')}\n{c['content']}" for c in candidates]
            data = await self._call_cohere_rerank(query, docs, min(top_n, len(candidates)))
            reranked: List[Dict[str, Any]] = []
            for item in data.get("results", []):
                idx = item["index"]
                chunk = dict(candidates[idx])
                chunk["rerank_score"] = float(item.get("relevance_score", chunk.get("score", 0.0)))
                reranked.append(chunk)
            return reranked, False
        except Exception:
            # Graceful fallback to RRF score ordering if Cohere rate-limits (429) or fails
            fallback = sorted(candidates, key=lambda c: c.get("score", 0.0), reverse=True)[:top_n]
            for c in fallback:
                c["rerank_score"] = c.get("score", 0.0)
            return fallback, True

    @staticmethod
    def _local_cross_score_rerank(
        query: str, candidates: List[Dict[str, Any]], top_n: int
    ) -> List[Dict[str, Any]]:
        """Deterministic lexical-overlap + RRF boost reranker for DEMO_MODE."""
        q_terms = set(re.findall(r"[a-z0-9]+", query.lower()))
        scored: List[Dict[str, Any]] = []
        for c in candidates:
            doc_terms = set(
                re.findall(r"[a-z0-9]+", f"{c.get('section_title', '')} {c['content']}".lower())
            )
            overlap = len(q_terms & doc_terms) / max(len(q_terms), 1)
            rrf_score = float(c.get("score", 0.0))
            combined = rrf_score * 0.65 + overlap * 0.35
            item = dict(c)
            item["rerank_score"] = round(combined, 4)
            scored.append(item)
        scored.sort(key=lambda x: x["rerank_score"], reverse=True)
        return scored[:top_n]
