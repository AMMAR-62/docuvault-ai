"""CLI script to run DocuVault AI evaluation benchmark and print Markdown table."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.db.session import AsyncSessionLocal, init_db  # noqa: E402
from app.services.evaluator import EvaluationRunner  # noqa: E402
from app.services.seed import seed_database_and_vectors  # noqa: E402


async def main() -> None:
    await init_db()
    async with AsyncSessionLocal() as db:
        await seed_database_and_vectors(db)
        runner = EvaluationRunner()
        results = await runner.run_all_strategies(db)

    print("| Strategy | Recall@5 | MRR | Faithfulness | Answer Relevance | P50 (ms) | P95 (ms) |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for r in results:
        print(
            f"| {r['strategy']} | {r['recall_at_5']:.2%} | {r['mrr']:.3f} | "
            f"{r['faithfulness']:.2%} | {r['answer_relevance']:.2%} | "
            f"{r['p50_latency_ms']:.1f} | {r['p95_latency_ms']:.1f} |"
        )


if __name__ == "__main__":
    asyncio.run(main())
