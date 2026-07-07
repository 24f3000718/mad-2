from celery import Celery

def make_celery(app_name=__name__):
    celery = Celery(
        app_name,
        broker='redis://localhost:6379/0',
        backend='redis://localhost:6379/0',
        include=['tasks']          # tasks.py is auto-discovered
    )
    celery.conf.update(
        task_serializer='json',
        result_serializer='json',
        accept_content=['json'],
        timezone='Asia/Kolkata',
        enable_utc=True,

        # ── Celery Beat schedule (runs when you start beat) ──────────────
        beat_schedule={
            'daily-deadline-reminders': {
                'task': 'tasks.send_deadline_reminders',
                'schedule': 60 * 60 * 24,       # every 24 hours
                # 'schedule': crontab(hour=9, minute=0),  # uncomment for 9 AM daily
            },
            'monthly-activity-report': {
                'task': 'tasks.send_monthly_report',
                'schedule': 60 * 60 * 24 * 30,  # every 30 days
                # 'schedule': crontab(day_of_month=1, hour=8, minute=0),
            },
        }
    )
    return celery

celery = make_celery()
