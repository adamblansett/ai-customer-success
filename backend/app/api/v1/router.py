from fastapi import APIRouter

from app.adoption.router import router as adoption_router
from app.api.v1.audit import router as audit_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.health import router as health_router
from app.health.router import router as health_scores_router
from app.qbr.router import router as qbr_router
from app.renewals.router import router as renewals_router
from app.workers.router import router as workers_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(dashboard_router)
api_v1_router.include_router(health_scores_router)
api_v1_router.include_router(adoption_router)
api_v1_router.include_router(qbr_router)
api_v1_router.include_router(renewals_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(workers_router)
