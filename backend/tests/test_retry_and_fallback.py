"""Tests for tenacity HTTP 429/5xx retry and graceful RRF fallback behavior."""

import httpx
import pytest

from app.services.clients import CohereRerankClient, GeminiClient


@pytest.mark.asyncio
async def test_cohere_rerank_retries_on_429_and_falls_back_to_rrf(monkeypatch):
    """
    When Cohere returns HTTP 429 repeatedly, tenacity must retry 3 times and then
    gracefully fall back to RRF score ordering without crashing.
    """
    call_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(status_code=429, json={"message": "Too Many Requests"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        client = CohereRerankClient(http_client=mock_http)
        monkeypatch.setattr(client.settings, "cohere_api_key", "test-key")
        monkeypatch.setattr(client.settings, "demo_mode", False)

        candidates = [
            {"chunk_id": "c1", "content": "low rrf", "score": 0.41},
            {"chunk_id": "c2", "content": "high rrf", "score": 0.93},
        ]
        reranked, used_fallback = await client.rerank("test query", candidates, top_n=2)

    assert call_count == 3  # Retried 3 attempts via tenacity
    assert used_fallback is True
    assert [c["chunk_id"] for c in reranked] == ["c2", "c1"]  # RRF ordering preserved


@pytest.mark.asyncio
async def test_gemini_embed_retries_on_429_and_falls_back_deterministically(monkeypatch):
    """
    When Gemini embedding endpoint returns HTTP 429, tenacity retries and falls back
    to deterministic local embedding so ingestion/query never crashes.
    """
    call_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(status_code=429, json={"error": {"code": 429, "message": "Quota exceeded"}})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        client = GeminiClient(http_client=mock_http)
        monkeypatch.setattr(client.settings, "gemini_api_key", "test-gemini-key")
        monkeypatch.setattr(client.settings, "demo_mode", False)

        vec = await client.embed_text("invoice settlement controls")

    assert call_count == 3
    assert len(vec) == client.settings.embedding_dim
    assert any(v != 0.0 for v in vec)
