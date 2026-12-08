from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import Settings
from app.models import Classroom
from app.services.operations import set_classroom_state
from app.services.policy import build_classroom_policies
from app.services.schedule_logic import desired_state_for_time
from app.services.settings import (
    get_dns_refresh_interval_minutes,
    get_schedule_default_state,
)

logger = logging.getLogger(__name__)


def run_schedule_iteration(session_factory, firewall_backend, app_settings: Settings, webfilter_backend=None) -> None:
    tz = ZoneInfo(app_settings.timezone)
    now = datetime.now(tz).replace(tzinfo=None)
    with session_factory() as session:
        default_state = get_schedule_default_state(session, app_settings)
        classrooms = session.scalars(
            select(Classroom)
            .options(selectinload(Classroom.schedule_rules))
            .order_by(Classroom.name)
        ).all()
        changed = False
        for classroom in classrooms:
            if classroom.manual_override_until and classroom.manual_override_until > now:
                continue
            if classroom.manual_override_until and classroom.manual_override_until <= now:
                classroom.manual_override_until = None
                classroom.manual_override_by_user_id = None
                changed = True
            desired_state = desired_state_for_time(classroom.schedule_rules, now, default_state)
            if desired_state != classroom.internet_state:
                set_classroom_state(
                    session,
                    classroom,
                    desired_state,
                    actor=None,
                    app_settings=app_settings,
                    source="schedule",
                )
                changed = True
        if changed:
            session.commit()
        else:
            session.rollback()

    sync_firewall_state(session_factory, firewall_backend, app_settings, webfilter_backend)


def sync_firewall_state(session_factory, firewall_backend, app_settings: Settings, webfilter_backend=None) -> None:
    with session_factory() as session:
        policies, internal_cidrs = build_classroom_policies(session, app_settings)
    firewall_backend.sync(policies, internal_cidrs)
    if webfilter_backend:
        webfilter_backend.sync(policies, internal_cidrs)


def start_scheduler(session_factory, firewall_backend, app_settings: Settings, webfilter_backend=None) -> AsyncIOScheduler | None:
    if not app_settings.scheduler_enabled:
        logger.info("Scheduler is disabled by configuration")
        return None
    scheduler = AsyncIOScheduler(timezone=app_settings.timezone)
    scheduler.add_job(
        run_schedule_iteration,
        trigger=IntervalTrigger(seconds=app_settings.scheduler_interval_seconds),
        args=[session_factory, firewall_backend, app_settings, webfilter_backend],
        id="schedule-runner",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    with session_factory() as session:
        refresh_minutes = get_dns_refresh_interval_minutes(session, app_settings)
    scheduler.add_job(
        sync_firewall_state,
        trigger=IntervalTrigger(minutes=refresh_minutes),
        args=[session_factory, firewall_backend, app_settings, webfilter_backend],
        id="policy-sync",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Scheduler started with interval=%ss", app_settings.scheduler_interval_seconds)
    return scheduler


def reschedule_dns_refresh(scheduler: AsyncIOScheduler | None, refresh_minutes: int) -> None:
    if not scheduler:
        return
    scheduler.reschedule_job(
        "policy-sync",
        trigger=IntervalTrigger(minutes=refresh_minutes),
    )
    logger.info("Rescheduled policy-sync to interval=%sm", refresh_minutes)
