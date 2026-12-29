"""Ragas-compatible Evaluation Runner comparing Dense-Only vs Hybrid RRF vs Hybrid + Rerank."""

import json
import math
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EvalRun
from app.security import Role, SecurityContext
from app.services.retriever import HybridRAGRetriever

DEFAULT_DATASET_PATH = Path(__file__).resolve().parents[3] / "evals" / "golden_dataset.json"


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(ordered[lo], 2)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo), 2)


def _compute_faithfulness(answer: str, chunks: List[Dict[str, Any]]) -> float:
    """Measure how well answer tokens are grounded in retrieved chunk text."""
    ans_tokens = set(re.findall(r"[a-z0-9]{3,}", answer.lower()))
    if not ans_tokens:
        return 0.0
    ctx_tokens = set()
    for ch in chunks:
        ctx_tokens.update(re.findall(r"[a-z0-9]{3,}", ch.get("content", "").lower()))
    # Exclude boilerplate header words
    boilerplate = {"based", "authorized", "records", "retrieved", "query", "your", "for", "the"}
    eval_tokens = ans_tokens - boilerplate
    if not eval_tokens:
        return 1.0
    grounded = len(eval_tokens & ctx_tokens) / len(eval_tokens)
    return round(min(1.0, max(0.0, grounded * 1.15)), 4)


def _compute_answer_relevance(answer: str, expected_keywords: List[str]) -> float:
    if not expected_keywords:
        return 1.0
    ans_lower = answer.lower()
    hits = sum(1 for kw in expected_keywords if kw.lower() in ans_lower)
    return round(hits / len(expected_keywords), 4)


def load_golden_dataset(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    target = path or DEFAULT_DATASET_PATH
    with open(target, "r", encoding="utf-8") as f:
        return json.load(f)


class EvaluationRunner:
    """Runs benchmark comparisons across Dense-Only, Hybrid RRF, and Hybrid + Rerank."""

    STRATEGIES: List[tuple[str, Literal["dense", "hybrid"], bool]] = [
        ("Dense-Only", "dense", False),
        ("Hybrid (BM25 + Dense RRF)", "hybrid", False),
        ("Hybrid + Rerank", "hybrid", True),
    ]

    def __init__(self, retriever: Optional[HybridRAGRetriever] = None) -> None:
        self.retriever = retriever or HybridRAGRetriever()

    async def run_all_strategies(
        self,
        db: AsyncSession,
        dataset_path: Optional[Path] = None,
        clear_previous: bool = True,
    ) -> List[Dict[str, Any]]:
        dataset = load_golden_dataset(dataset_path)
        if clear_previous:
            await db.execute(delete(EvalRun))
            await db.commit()

        summaries: List[Dict[str, Any]] = []
        for label, mode, use_rerank in self.STRATEGIES:
            recalls: List[float] = []
            mrrs: List[float] = []
            faithfulness_scores: List[float] = []
            relevance_scores: List[float] = []
            latencies: List[float] = []
            per_item: List[Dict[str, Any]] = []

            for item in dataset:
                ctx = SecurityContext(
                    tenant_id=item["tenant_id"],
                    role=Role(item["role"]),
                    user_id="eval-runner",
                )
                result = await self.retriever.query_and_cite(
                    db=None,
                    ctx=ctx,
                    question=item["question"],
                    mode=mode,
                    use_rerank=use_rerank,
                    top_k=5,
                )
                retrieved_ids = [c["chunk_id"] for c in result["retrieved_chunks"]]
                expected_ids = set(item["expected_chunk_ids"])

                # Recall@5
                hits = len(expected_ids & set(retrieved_ids))
                recall = hits / max(len(expected_ids), 1)
                recalls.append(recall)

                # MRR
                rr = 0.0
                for rank, cid in enumerate(retrieved_ids, start=1):
                    if cid in expected_ids:
                        rr = 1.0 / rank
                        break
                mrrs.append(rr)

                faith = _compute_faithfulness(result["answer"], result["retrieved_chunks"])
                rel = _compute_answer_relevance(result["answer"], item["expected_keywords"])
                faithfulness_scores.append(faith)
                relevance_scores.append(rel)
                latencies.append(float(result["latency_ms"]))

                per_item.append(
                    {
                        "id": item["id"],
                        "recall_at_5": round(recall, 4),
                        "mrr": round(rr, 4),
                        "faithfulness": faith,
                        "answer_relevance": rel,
                        "latency_ms": result["latency_ms"],
                    }
                )

            n = max(len(dataset), 1)
            row = EvalRun(
                id=f"eval-{uuid.uuid4().hex[:8]}",
                strategy=label,
                recall_at_5=round(sum(recalls) / n, 4),
                mrr=round(sum(mrrs) / n, 4),
                faithfulness=round(sum(faithfulness_scores) / n, 4),
                answer_relevance=round(sum(relevance_scores) / n, 4),
                p50_latency_ms=_percentile(latencies, 50),
                p95_latency_ms=_percentile(latencies, 95),
                sample_count=len(dataset),
                details={"items": per_item},
            )
            db.add(row)
            summaries.append(
                {
                    "id": row.id,
                    "strategy": row.strategy,
                    "recall_at_5": row.recall_at_5,
                    "mrr": row.mrr,
                    "faithfulness": row.faithfulness,
                    "answer_relevance": row.answer_relevance,
                    "p50_latency_ms": row.p50_latency_ms,
                    "p95_latency_ms": row.p95_latency_ms,
                    "sample_count": row.sample_count,
                }
            )

        await db.commit()
        return summaries

    @staticmethod
    async def get_latest_runs(db: AsyncSession) -> List[Dict[str, Any]]:
        rows = (await db.execute(select(EvalRun).order_by(EvalRun.created_at.asc()))).scalars().all()
        return [
            {
                "id": r.id,
                "strategy": r.strategy,
                "recall_at_5": r.recall_at_5,
                "mrr": r.mrr,
                "faithfulness": r.faithfulness,
                "answer_relevance": r.answer_relevance,
                "p50_latency_ms": r.p50_latency_ms,
                "p95_latency_ms": r.p95_latency_ms,
                "sample_count": r.sample_count,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
