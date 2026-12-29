"""FastAPI entrypoint for DocuVault AI."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.config import get_settings
from app.db.session import AsyncSessionLocal, init_db
from app.services.evaluator import EvaluationRunner
from app.services.seed import seed_database_and_vectors


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as db:
        await seed_database_and_vectors(db)
        existing_evals = await EvaluationRunner.get_latest_runs(db)
        if not existing_evals:
            await EvaluationRunner().run_all_strategies(db)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Multi-Tenant Hybrid RAG & Multimodal Document Engine",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
