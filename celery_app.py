"""
celery_app.py — Celery + Redis broker configuration
Run worker:  celery -A celery_app worker --loglevel=info
Run beat:    celery -A celery_app beat --loglevel=info
"""
from celery import Celery

def make_celery():
    celery = Celery(
        'placepro',
        broker='redis://localhost:6379/0',
        backend='redis://localhost:6379/0',
        include=['tasks']
    )
    celery.conf.update(
        task_serializer='json',
        result_serializer='json',
        accept_content=['json'],
        timezone='Asia/Kolkata',
        enable_utc=True,
        beat_schedule={
            'daily-deadline-reminders': {
                'task': 'tasks.send_deadline_reminders',
                'schedule': 86400,   # every 24h
            },
            'monthly-activity-report': {
                'task': 'tasks.send_monthly_report',
                'schedule': 86400 * 30,
            },
        }
    )
    return celery

celery = make_celery()
