from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel

from app.core.config import Settings
from app.core.database import get_app_settings
from app.workers.celery_app import BEAT_SCHEDULE_SPECS, SCHEDULE_BY_KEY, celery_app
from app.workers.tasks import CELERY_TASKS_BY_KEY, execute_worker_task_inline

router = APIRouter(prefix="/workers", tags=["workers"])


class WorkerScheduleOut(BaseModel):
    task_key: str
    celery_task_name: str
    cron_expression: str
    cadence_label: str
    description: str
    queue: str


class WorkerSchedulesResponse(BaseModel):
    broker_configured: bool
    task_always_eager: bool
    schedules: list[WorkerScheduleOut]


class WorkerTaskRunOut(BaseModel):
    task_key: str
    celery_task_name: str
    execution_mode: str
    status: str
    triggered_by: str
    task_id: str | None = None
    result: dict[str, Any] | None = None


def require_worker_admin(
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
    settings: Settings = Depends(get_app_settings),
) -> str:
    """Enforce RBAC role check for manual background worker task execution."""
    if not x_user_role or not x_user_role.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-User-Role header for privileged worker trigger.",
        )
    normalized_role = x_user_role.strip().lower()
    if normalized_role not in settings.worker_admin_role_set:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Role '{normalized_role}' is not permitted to trigger worker tasks. "
                f"Allowed roles: {', '.join(sorted(settings.worker_admin_role_set))}."
            ),
        )
    actor = (x_actor or "").strip()
    return actor if actor else f"worker-api:{normalized_role}"


@router.get("/schedules", response_model=WorkerSchedulesResponse)
async def list_worker_schedules(
    settings: Settings = Depends(get_app_settings),
) -> WorkerSchedulesResponse:
    """List all configured Celery Beat periodic customer success sweep schedules."""
    return WorkerSchedulesResponse(
        broker_configured=bool(settings.resolved_celery_broker_url),
        task_always_eager=bool(
            settings.celery_task_always_eager or celery_app.conf.task_always_eager
        ),
        schedules=[
            WorkerScheduleOut(
                task_key=spec.task_key,
                celery_task_name=spec.celery_task_name,
                cron_expression=spec.cron_expression,
                cadence_label=spec.cadence_label,
                description=spec.description,
                queue=spec.queue,
            )
            for spec in BEAT_SCHEDULE_SPECS
        ],
    )


@router.post("/tasks/{task_key}/run", response_model=WorkerTaskRunOut)
async def trigger_worker_task(
    task_key: str,
    request: Request,
    mode: Literal["inline", "celery"] = Query(default="inline"),
    actor: str = Depends(require_worker_admin),
    settings: Settings = Depends(get_app_settings),
) -> WorkerTaskRunOut:
    """Manually trigger a scheduled CS worker task (RBAC-protected)."""
    spec = SCHEDULE_BY_KEY.get(task_key)
    if spec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown worker task '{task_key}'.",
        )

    if mode == "celery":
        celery_task = CELERY_TASKS_BY_KEY[task_key]
        eager = bool(settings.celery_task_always_eager or celery_app.conf.task_always_eager)
        if eager:
            async_result = celery_task.apply(
                kwargs={"database_url": settings.database_url, "actor": actor}
            )
            result_data = async_result.get()
            return WorkerTaskRunOut(
                task_key=spec.task_key,
                celery_task_name=spec.celery_task_name,
                execution_mode="celery_eager",
                status="completed",
                triggered_by=actor,
                task_id=str(async_result.id) if async_result.id else None,
                result=result_data if isinstance(result_data, dict) else {"value": result_data},
            )
        async_result = celery_task.delay(database_url=settings.database_url, actor=actor)
        return WorkerTaskRunOut(
            task_key=spec.task_key,
            celery_task_name=spec.celery_task_name,
            execution_mode="celery_async",
            status="queued",
            triggered_by=actor,
            task_id=str(async_result.id) if async_result.id else None,
            result=None,
        )

    result = await execute_worker_task_inline(
        task_key=task_key,
        session_factory=request.app.state.session_factory,
        actor=actor,
    )
    return WorkerTaskRunOut(
        task_key=spec.task_key,
        celery_task_name=spec.celery_task_name,
        execution_mode="inline",
        status="completed",
        triggered_by=actor,
        task_id=None,
        result=result,
    )
