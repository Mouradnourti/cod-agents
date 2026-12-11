from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery("cod_agents", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_always_eager=settings.celery_task_always_eager,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
)

# tasks.py is added in a later step: celery_app.autodiscover_tasks(["app.worker"]) will pick it up.
celery_app.autodiscover_tasks(["app.worker"])
