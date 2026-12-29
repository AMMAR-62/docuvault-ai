"""End-to-end FastAPI API tests for /healthz, /api/documents RBAC, and /api/query."""

from fastapi.testclient import TestClient

from app.main import app


def test_healthz_and_rbac_api_endpoints():
    with TestClient(app) as client:
        # 1. Health check
        health = client.get("/healthz")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["database"] == "connected"
        assert body["qdrant"] == "connected"

        # 2. Admin sees all 3 acme_corp docs (including Executive HR Policy)
        admin_docs = client.get(
            "/api/documents",
            headers={"X-Tenant-ID": "acme_corp", "X-User-Role": "Admin"},
        )
        assert admin_docs.status_code == 200
        admin_ids = {d["id"] for d in admin_docs.json()["documents"]}
        assert "doc-acme-hr-exec" in admin_ids
        assert "doc-acme-invoice-q4" in admin_ids
        assert "doc-acme-api-spec" in admin_ids

        # 3. Guest sees ONLY public API spec, ZERO Admin/Finance docs
        guest_docs = client.get(
            "/api/documents",
            headers={"X-Tenant-ID": "acme_corp", "X-User-Role": "Guest"},
        )
        assert guest_docs.status_code == 200
        guest_ids = {d["id"] for d in guest_docs.json()["documents"]}
        assert guest_ids == {"doc-acme-api-spec"}

        # 4. Guest querying Executive Compensation gets zero HR chunks
        guest_q = client.post(
            "/api/query",
            headers={"X-Tenant-ID": "acme_corp", "X-User-Role": "Guest"},
            json={"question": "What is the executive annual performance bonus?", "mode": "hybrid", "use_rerank": True},
        )
        assert guest_q.status_code == 200
        q_data = guest_q.json()
        assert all(c["doc_id"] != "doc-acme-hr-exec" for c in q_data["retrieved_chunks"])
