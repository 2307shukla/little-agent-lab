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
    from .main import process_document_record

    db = SessionLocal()
    try:
        return process_document_record(document_id, db)
    finally:
        db.close()
