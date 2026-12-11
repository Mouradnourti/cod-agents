from uuid import UUID

from app.worker.celery_app import celery_app


@celery_app.task(name="cod_agents.execute_run")
def execute_run_task(run_id: str) -> str:
    # Imported lazily so importing the worker module never touches Postgres/Anthropic.
    from app.orchestrator.runner import build_default_runner

    # run_id_ctx is set inside runner.execute, so worker logs carry the run_id too.
    return build_default_runner().execute(UUID(run_id)).status
