"""FastAPI entrypoint serving the GTM API and compiled Approval Desk SPA."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from core.config import assert_production_safe, get_settings
from core.db.connection import init_db
from dashboard.api.auth import auth_router
from dashboard.api.routes.mcp import router as mcp_router
from dashboard.api.routes.accuracy import router as accuracy_router
from dashboard.api.routes.agent import router as agent_router
from dashboard.api.routes.analytics import router as analytics_router
from dashboard.api.routes.approvals import router as approvals_router
from dashboard.api.routes.core_v1 import router as core_v1_router
from dashboard.api.routes.crm import router as crm_router
from dashboard.api.routes.entities import router as entities_router
from dashboard.api.routes.governance import router as governance_router
from dashboard.api.routes.partners import admin_partners_router, portal_router
from dashboard.api.routes.pillar1 import router as pillar1_router
from dashboard.api.routes.pillar2 import router as pillar2_router
from dashboard.api.routes.pillar3 import router as pillar3_router
from dashboard.api.routes.pillar4 import router as pillar4_router
from dashboard.api.routes.webhooks import router as webhooks_router
from dashboard.api.routes.communities import router as communities_router
from dashboard.api.routes.content_v2 import router as content_v2_router
from dashboard.api.routes.inbound import public_router as public_inbound_router
from dashboard.api.routes.inbound import router as inbound_router
from dashboard.api.routes.jobs_v2 import router as jobs_v2_router
from dashboard.api.routes.money import router as money_router
from dashboard.api.routes.offline_v2 import router as offline_v2_router
from dashboard.api.routes.outbound_v2 import router as outbound_v2_router
from dashboard.api.routes.tenders_v2 import router as tenders_v2_router
from dashboard.api.routes.team import router as team_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    assert_production_safe(settings)
    init_db()
    if settings.start_with_sending_stopped:
        from core.db.connection import SessionLocal
        from core.workflow.accuracy import ensure_first_boot_stop

        with SessionLocal() as db:
            ensure_first_boot_stop(db)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Modular GTM Automation Suite — Approval Desk & Partner Portal",
        version="0.2.0",
        lifespan=lifespan,
    )

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts_list)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", tags=["system"])
    def healthcheck() -> dict:
        return {
            "status": "ok",
            "app_domain": settings.app_domain,
            "environment": settings.environment,
        }

    app.include_router(auth_router)
    app.include_router(agent_router)
    app.include_router(approvals_router)
    app.include_router(core_v1_router)
    app.include_router(pillar1_router)
    app.include_router(pillar2_router)
    app.include_router(pillar3_router)
    app.include_router(pillar4_router)
    app.include_router(crm_router)
    app.include_router(admin_partners_router)
    app.include_router(portal_router)
    app.include_router(webhooks_router)
    app.include_router(entities_router)
    app.include_router(governance_router)
    app.include_router(money_router)
    app.include_router(analytics_router)
    app.include_router(accuracy_router)
    app.include_router(communities_router)
    app.include_router(content_v2_router)
    app.include_router(jobs_v2_router)
    app.include_router(outbound_v2_router)
    app.include_router(tenders_v2_router)
    app.include_router(offline_v2_router)
    app.include_router(team_router)
    app.include_router(inbound_router)
    app.include_router(public_inbound_router)
    app.include_router(mcp_router)  # Claude / Antigravity connector (POST /mcp)

    dist_dir = settings.dashboard_dist_dir
    assets_dir = dist_dir / "assets"
    index_html = dist_dir / "index.html"

    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/", include_in_schema=False)
    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str = ""):
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse({"detail": "API route not found"}, status_code=404)
        if index_html.exists():
            return FileResponse(str(index_html))
        return JSONResponse(
            {
                "service": "GTM Approval Desk API",
                "docs": "/docs",
                "note": "Build dashboard/web (npm run build) to serve the web UI on /.",
            }
        )

    return app


app = create_app()
