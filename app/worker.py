import os

from celery import Celery
from dotenv import load_dotenv

# Celery imports this module first, so load .env here too when running outside Docker.
load_dotenv()

celery_app = Celery(
    "little_agent_lab",
    broker=os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    backend=os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1"),
)


@celery_app.task(name="little_agent_lab.process_document")
def process_document_task(document_id: int):
    from .database import SessionLocal
    from .main import process_document_record, queue_insights

    db = SessionLocal()
    try:
        result = process_document_record(document_id, db)
        # The "deep dive" runs as its own job so the summary and chat are usable sooner.
        queue_insights(document_id, db)
        return result
    finally:
        db.close()


@celery_app.task(name="little_agent_lab.generate_insights")
def generate_insights_task(document_id: int):
    from .database import SessionLocal
    from .insights import generate_insights

    db = SessionLocal()
    try:
        generate_insights(document_id, db)
        return {"document_id": document_id, "status": "completed"}
    finally:
        db.close()
