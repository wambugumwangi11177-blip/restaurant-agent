"""
backend/main.py
────────────────
Application entry point.

FIXES:
  - register_all_handlers() is now called at startup so the event bus
    actually has subscribers. Previously the orchestrator was wired but
    never activated — events fired into the void.
  - Added APScheduler for the WhatsApp morning briefing cron job.
  - Rate limiting middleware added (slowapi).
"""

import os
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from logging_config import configure_logging
from routers import (
    eleven_dishes,
    eleven_home,
    eleven_money,
    eleven_v11_money,
    eleven_v11_stock,
    eleven_decisions,
    eleven_v11_settings,
    eleven_v11_team,
    eleven_help,
    eleven_outcomes,
    store_prep,
    store_restock,
    store_test,
    health,
    webhooks,
    auth,
    staff,
    notifications,
    overview,
    ai_ask,
    staff_setup,
    store_recipes,
    eleven_import,
    store_intake,
    team_activity,
    founder_console,
    store_control,
    store_cash_close,
    store_insights,
    store_day,
    pos_evidence,
    eleven_handover,
    eleven_owner,
    admin_platform,
    team as team_router,
)
from middleware.timing import TimingMiddleware
from middleware.security_headers import SecurityHeadersMiddleware
from middleware.body_limit import BodySizeLimitMiddleware
from middleware.correlation import CorrelationIdMiddleware

# Install structured logging before anything else logs.
configure_logging()
logger = logging.getLogger(__name__)

# ── Sentry (optional) ─────────────────────────────────────────────────────────
# Error reporting. Losing this is the failure you most need to see, so an init
# problem is logged rather than swallowed — a bare `except: pass` here means
# believing you have error reporting while having none. Absence of SENTRY_DSN
# in production is surfaced by startup_checks, not here.
try:
    import sentry_sdk
    sentry_dsn = os.getenv("SENTRY_DSN")
    if sentry_dsn:
        sentry_sdk.init(dsn=sentry_dsn, traces_sample_rate=0.2)
except Exception:
    logging.getLogger("startup").exception(
        "[sentry] init failed — errors in this process will NOT be reported"
    )

# ── Rate limiting ───────────────────────────────────────────────────────────
# limiter now lives in rate_limit.py so routers can import it too — see that
# file's docstring for why (it was configured here but never applied to any
# endpoint, since routers importing from main.py would be circular).
from rate_limit import limiter, SLOWAPI_AVAILABLE
from time_utils import utcnow

app = FastAPI(title="Restaurant Agent API", version="2.0.0")

if SLOWAPI_AVAILABLE:
    from slowapi import _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# ── Global exception handler ─────────────────────────────────────────────────
# Catches anything a route/dependency didn't handle itself (FastAPI's own
# HTTPException/RequestValidationError handling still takes precedence —
# this only fires for genuinely unexpected exceptions) so a client always
# gets a clean JSON error instead of whatever the default framework/server
# error page would otherwise return.
from fastapi import Request
from fastapi.responses import JSONResponse


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    from alerting import record_error_and_maybe_alert
    record_error_and_maybe_alert(request.method, request.url.path, exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


# ── Startup ───────────────────────────────────────────────────────────────────

@app.on_event("startup")
def on_startup():
    # 0. Fail-closed config validation — in production, refuse to boot with a
    #    security-critical misconfig (e.g. an unauthenticated M-Pesa callback).
    from startup_checks import enforce_startup_checks
    enforce_startup_checks()

    # 1. Schema — production Postgres must come from Alembic only (see Dockerfile).
    from database import init_db, schema_uses_create_all
    if schema_uses_create_all():
        try:
            init_db()
            logger.info("[OK] Database tables initialised (create_all)")
        except Exception as e:
            logger.warning(f"[WARN] DB init deferred: {e}")
    else:
        logger.info("[OK] Skipping create_all — expecting Alembic migrations")

    # 1b. Env-gated, idempotent Demo Restaurant tenant. The live Postgres is
    #     private to Railway, so the tenant is created from inside the service
    #     when DEMO_RESTAURANT_OWNER_EMAIL/_PASSWORD are set. No-op otherwise.
    from tenant_provisioning import provision_demo_from_env
    provision_demo_from_env()

    from leviii_test_seed import provision_test_data_from_env
    provision_test_data_from_env()

    from observer_mode import observer_mode_enabled
    if observer_mode_enabled():
        logger.warning("Observer mode enabled: operational subscribers and scheduler are disabled")
        return

    # 2. Wire the event bus — THIS WAS MISSING.
    #    Without this call, all orchestrator handlers were registered as
    #    functions but never subscribed to the bus. Events fired into void.
    try:
        from ai.orchestrator.executive import register_all_handlers
        register_all_handlers()
        logger.info("[OK] Orchestrator event handlers registered")
    except Exception as e:
        logger.warning(f"[WARN] Orchestrator registration failed: {e}")

    # 2b. Second, independent event-bus subscriber: in-app + push
    #     notifications (ai/notify.py), alongside (not instead of) the
    #     WhatsApp handlers above. A failure here must never block boot or
    #     affect the WhatsApp pipeline — same posture as 2.
    try:
        from ai.orchestrator.push_notifier import register_push_handlers
        register_push_handlers()
        logger.info("[OK] Push/in-app notification handlers registered")
    except Exception as e:
        logger.warning(f"[WARN] Push notification handler registration failed: {e}")

    # 3. Schedule morning WhatsApp briefing (07:00 EAT = 04:00 UTC)
    _start_scheduler()


def _start_scheduler():
    """Start APScheduler for the morning briefing cron job."""
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger

        scheduler = BackgroundScheduler(timezone="UTC")

        scheduler.add_job(
            _send_all_morning_briefings,
            CronTrigger(hour=4, minute=0),   # 07:00 EAT
            id="morning_briefing",
            replace_existing=True,
            misfire_grace_time=3600,
        )

        # Also check for late purchase orders every 2 hours
        scheduler.add_job(
            _check_late_purchase_orders,
            CronTrigger(hour="*/2"),
            id="po_late_check",
            replace_existing=True,
        )

        # ai/whatsapp/brain.py defines run_stock_check and run_slow_day_check
        # with docstrings describing exactly this schedule, but neither was
        # ever actually registered — found 2026-07-07 auditing the event/
        # scheduler orchestration end to end. Both are real, already-tested
        # functions (run_stock_check wraps get_critical_stock_alerts, already
        # exercised via the WhatsApp STOCK command this session).
        scheduler.add_job(
            _run_stock_check_job,
            CronTrigger(hour="8-22/2"),  # every 2 hours, 08:00-22:00 EAT window
            id="stock_check",
            replace_existing=True,
        )
        # Directive 016: theoretical-vs-actual usage variance, once daily
        # after most of the day's covers — deliberately NOT on the 2-hourly
        # cadence above. A shift-level summary, not a per-movement ping (see
        # ai/stock_custody.py and the stock-loss-prevention skill).
        scheduler.add_job(
            _run_variance_check_job,
            CronTrigger(hour=18, minute=0),  # 21:00 EAT
            id="variance_check",
            replace_existing=True,
        )
        scheduler.add_job(
            _run_slow_day_check_job,
            CronTrigger(hour=11, minute=0),  # 14:00 EAT — matches the function's own gate (only fires after 14:00 EAT)
            id="slow_day_check",
            replace_existing=True,
        )
        # Directive 018: par-level reorder check, once daily early — a draft
        # PO should be ready for the owner to approve before/during opening,
        # not discovered mid-shift.
        scheduler.add_job(
            _run_reorder_check_job,
            CronTrigger(hour=3, minute=0),   # 06:00 EAT
            id="reorder_check",
            replace_existing=True,
        )
        # Same-day reservation reminders to cut no-shows. Once per day so it never
        # re-sends (there is no per-reservation reminded flag) — see
        # brain.run_reservation_reminders.
        scheduler.add_job(
            _run_reservation_reminders_job,
            CronTrigger(hour=7, minute=0),   # 10:00 EAT
            id="reservation_reminders",
            replace_existing=True,
        )

        # Phase 5 continuous-learning loop — once daily, early, before the
        # morning briefing so the accuracy/drift numbers it feeds are fresh.
        scheduler.add_job(
            _run_learning_cycle_job,
            CronTrigger(hour=2, minute=0),   # 05:00 EAT
            id="learning_cycle",
            replace_existing=True,
            misfire_grace_time=3600,
        )

        # Weekly unattended strategist review — off by default (see
        # autonomous_strategist in feature_flags.py); registered unconditionally
        # so a redeploy-free env flip turns it on. Monday, after learning_cycle
        # has refreshed the accuracy numbers the strategist reads about itself.
        scheduler.add_job(
            _run_strategist_review_job,
            CronTrigger(day_of_week="mon", hour=5, minute=0),   # 08:00 EAT Monday
            id="strategist_review",
            replace_existing=True,
            misfire_grace_time=3600,
        )

        # Sprint 3 — suspicious-transaction (fraud) scan. Every 2h, same
        # cadence as po_late_check/stock_check above — frequent enough to
        # catch a same-shift burst, not so frequent it re-scans the same
        # 24h window pointlessly.
        scheduler.add_job(
            _run_fraud_check_job,
            CronTrigger(hour="*/2"),
            id="fraud_check",
            replace_existing=True,
        )

        # Sprint 2 — manager escalation sweep. Every 5 min, not daily/hourly
        # like everything else above: the whole point is catching an
        # unacknowledged critical alert within its 15-minute timeout, so the
        # poll interval has to be short relative to that.
        from apscheduler.triggers.interval import IntervalTrigger
        scheduler.add_job(
            _run_escalation_sweep_job,
            IntervalTrigger(minutes=5),
            id="escalation_sweep",
            replace_existing=True,
        )

        # Audit remediation, Tier 2 item 5 — retry failed event-bus deliveries
        # (see events/bus.py's NotificationOutbox). Same 5-min cadence as
        # escalation_sweep above, for the same reason: this is the one job in
        # this scheduler where "someone didn't get notified" degrades with
        # every extra minute of delay, unlike the once-daily analytics jobs.
        scheduler.add_job(
            _run_outbox_sweep_job,
            IntervalTrigger(minutes=5),
            id="outbox_sweep",
            replace_existing=True,
        )

        scheduler.add_job(
            _run_insight_scan_job,
            CronTrigger(minute=10),
            id="insight_scan",
            replace_existing=True,
            misfire_grace_time=1800,
        )

        scheduler.add_job(
            _run_approval_reminders_job,
            IntervalTrigger(minutes=5),
            id="approval_reminders",
            replace_existing=True,
        )

        # Audit remediation, Tier 2 item 6 — purge AgentAuditLog rows older
        # than 90 days, closing the gap docs/compliance-matrix.md flagged as
        # open ("Append-only (no auto-purge today) — reconcile vs DPA
        # '90-day rolling'"). Once daily, off-peak.
        scheduler.add_job(
            _run_audit_log_purge_job,
            CronTrigger(hour=1, minute=30),  # 04:30 EAT
            id="audit_log_purge",
            replace_existing=True,
        )

        scheduler.add_job(
            _run_owner_report_job,
            CronTrigger(hour=18, minute=0),  # 21:00 EAT
            kwargs={"job_kind": "daily"},
            id="owner_daily_report",
            replace_existing=True,
        )
        scheduler.add_job(
            _run_owner_report_job,
            CronTrigger(day_of_week="mon", hour=5, minute=0),  # 08:00 EAT Monday
            kwargs={"job_kind": "weekly"},
            id="owner_weekly_report",
            replace_existing=True,
        )
        scheduler.add_job(
            _run_owner_report_job,
            CronTrigger(day=1, hour=3, minute=0),  # 06:00 EAT on the 1st
            kwargs={"job_kind": "monthly"},
            id="owner_monthly_pnl",
            replace_existing=True,
        )

        scheduler.start()
        logger.info("[OK] Scheduler started (morning briefing: 07:00 EAT)")
    except ImportError:
        logger.warning("[WARN] APScheduler not installed — scheduled jobs disabled. Run: pip install apscheduler")
    except Exception as e:
        logger.warning(f"[WARN] Scheduler failed to start: {e}")


def _run_owner_report_job(job_kind: str = "daily"):
    try:
        from services.owner_reports import run_all_restaurants

        run_all_restaurants(job_kind)
    except Exception as exc:
        logger.warning("[owner_reports] %s failed: %s", job_kind, exc)


def _send_all_morning_briefings():
    """Send WhatsApp morning briefing to every active restaurant owner."""
    # Was a near-exact duplicate of ai.whatsapp.brain.run_morning_briefing —
    # same DRY pattern already fixed elsewhere this session (routers/deps.py).
    # Delegates to the real implementation instead of maintaining two copies.
    try:
        from database import SessionLocal
        from ai.whatsapp.brain import run_morning_briefing
        run_morning_briefing(SessionLocal)
    except Exception as exc:
        logger.error(f"[Briefing] Scheduler job failed: {exc}")


def _check_late_purchase_orders():
    """Emit PURCHASE_ORDER_LATE events for overdue POs."""
    try:
        from database import SessionLocal
        from events.bus import emit_async, EventType
        import models

        db = SessionLocal()
        try:
            now = utcnow()
            late_pos = (
                db.query(models.PurchaseOrder)
                .filter(
                    models.PurchaseOrder.status.in_(["PENDING", "SENT"]),
                    models.PurchaseOrder.expected_at < now,
                )
                .all()
            )
            for po in late_pos:
                days_late = (now - po.expected_at).days
                emit_async(EventType.PURCHASE_ORDER_LATE, {
                    "restaurant_id": po.restaurant_id,
                    "supplier_id": po.supplier_id,
                    "supplier_name": po.supplier.name if po.supplier else "",
                    "item_name": po.inventory_item.item_name if po.inventory_item else "",
                    "days_late": days_late,
                })
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[PO Check] Failed: {exc}")


def _run_stock_check_job():
    try:
        from database import SessionLocal
        from ai.whatsapp.brain import run_stock_check
        run_stock_check(SessionLocal)
    except Exception as exc:
        logger.error(f"[Stock Check] Scheduler job failed: {exc}")


def _run_variance_check_job():
    """Directive 016: compute the theoretical-vs-actual variance report for
    every restaurant and emit STOCK_VARIANCE_FLAGGED for any with at least
    one item over threshold. Emitting only when there's something to flag
    (rather than one event per restaurant regardless) is what keeps this a
    real signal instead of a daily no-op ping."""
    try:
        from database import SessionLocal
        from services import engine_triggers
        import models

        db = SessionLocal()
        try:
            for restaurant in db.query(models.Restaurant).all():
                engine_triggers.maybe_variance_alert(db, restaurant.id)
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Variance Check] Scheduler job failed: {exc}")


def _run_fraud_check_job():
    """Sprint 3: run the suspicious-transaction report for every restaurant,
    emit SUSPICIOUS_TRANSACTION_FLAGGED only for ones with at least one
    flagged pattern — mirrors _run_variance_check_job's "alert on the report,
    not a daily no-op ping" shape exactly."""
    try:
        from database import SessionLocal
        from events.bus import emit_async, EventType
        from ai.fraud.detection import compute_fraud_report
        import models

        db = SessionLocal()
        try:
            for restaurant in db.query(models.Restaurant).all():
                report = compute_fraud_report(db, restaurant.id, window_hours=24)
                if not report.flagged:
                    continue
                emit_async(EventType.SUSPICIOUS_TRANSACTION_FLAGGED, {
                    "restaurant_id": restaurant.id,
                    "void_spike_count": len(report.void_spikes),
                    "refund_velocity_count": len(report.refund_velocity),
                    "payment_mismatch_count": len(report.payment_mismatches),
                    "off_hours_count": len(report.off_hours),
                    "void_spikes": [
                        {"actor_email": f.actor_email, "window_count": f.window_count}
                        for f in report.void_spikes
                    ],
                    "refund_velocity": [
                        {"actor_email": f.actor_email, "count": f.count}
                        for f in report.refund_velocity
                    ],
                })
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Fraud Check] Scheduler job failed: {exc}")


def _run_approval_reminders_job():
    try:
        from database import SessionLocal
        from services.approval_workflow import backfill_missing_reminders, process_all_due_reminders
        from services.day_close_reminders import process_all_day_close_reminders
        from services.register_reminders import process_all_register_reminders

        db = SessionLocal()
        try:
            backfill_missing_reminders(db)
            process_all_due_reminders(db)
            process_all_day_close_reminders(db)
            process_all_register_reminders(db)
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Approval Reminders] Scheduler job failed: {exc}")


def _run_insight_scan_job():
    """Hourly: file 'What we noticed' cards from wastage, usage, prices and day close."""
    try:
        from database import SessionLocal
        from services.insight_scan import scan_all_restaurants

        db = SessionLocal()
        try:
            filed = scan_all_restaurants(db)
            if filed:
                logger.info(f"[Insight Scan] filed {filed} card(s)")
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Insight Scan] Scheduler job failed: {exc}")


def _run_escalation_sweep_job():
    """Sprint 2: advance the manager-escalation ladder for every unacknowledged
    severity-tagged Notification, across all restaurants — a single global
    scan (not per-restaurant like the jobs above) since it's keyed off the
    Notification table directly, not restaurant-scoped source data."""
    try:
        from database import SessionLocal
        from ai.escalation.engine import run_escalation_sweep

        db = SessionLocal()
        try:
            result = run_escalation_sweep(db)
            if result["escalated_to_managers"] or result["escalated_to_call"]:
                logger.info(f"[Escalation Sweep] {result}")
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Escalation Sweep] Scheduler job failed: {exc}")


def _run_outbox_sweep_job():
    """Audit remediation, Tier 2 item 5: retry NotificationOutbox rows left
    behind by a failed events/bus.py handler call. events.bus.sweep_outbox()
    owns its own DB session (it's called from a bare scheduler tick, not a
    request), so this wrapper only needs the standard log-don't-crash guard
    every job in this file uses."""
    try:
        from events.bus import sweep_outbox
        result = sweep_outbox()
        if result["delivered"] or result["still_failed"] or result["dead"]:
            logger.info(f"[Outbox Sweep] {result}")
    except Exception as exc:
        logger.error(f"[Outbox Sweep] Scheduler job failed: {exc}")


def _run_audit_log_purge_job():
    """Audit remediation, Tier 2 item 6: delete AgentAuditLog rows older than
    90 days, closing the gap docs/compliance-matrix.md flags as open ("DPA
    '90-day rolling'" vs "no auto-purge today"). Hard delete, not
    anonymization — AgentAuditLog's own docstring frames it as an immutable
    audit trail of AI-driven actions (what changed, why, who approved), not a
    customer PII store; the 90-day retention line is about not keeping that
    operational trail forever, unlike Order/Reservation rows (see
    routers/export.py's erasure path), which stay for tax integrity and are
    pseudonymized instead of deleted."""
    try:
        from database import SessionLocal
        from time_utils import utcnow
        from datetime import timedelta
        import models

        db = SessionLocal()
        try:
            cutoff = utcnow() - timedelta(days=90)
            deleted = (
                db.query(models.AgentAuditLog)
                .filter(models.AgentAuditLog.created_at < cutoff)
                .delete(synchronize_session=False)
            )
            db.commit()
            if deleted:
                logger.info(f"[Audit Log Purge] Deleted {deleted} row(s) older than 90 days")
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Audit Log Purge] Scheduler job failed: {exc}")


def _run_reorder_check_job():
    """Directive 018: for every restaurant, find items at their reorder
    point with a par_level and default_supplier_id set, draft a purchase
    order (demand-adjusted), and notify the owner it's awaiting approval.
    Items with neither set are simply never drafted — no guessing at a par
    level or a supplier nobody configured."""
    try:
        from database import SessionLocal
        from services import engine_triggers
        import models

        db = SessionLocal()
        try:
            for restaurant in db.query(models.Restaurant).all():
                engine_triggers.maybe_draft_reorders(db, restaurant.id)
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Reorder Check] Scheduler job failed: {exc}")


def _run_learning_cycle_job():
    """Phase 5 continuous-learning loop: record tomorrow's revenue forecast and
    score any matured predictions against actuals, across every restaurant."""
    try:
        from database import SessionLocal
        from ai.evaluation.learning import run_learning_cycle
        db = SessionLocal()
        try:
            run_learning_cycle(db)
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Learning Cycle] Scheduler job failed: {exc}")


def _run_slow_day_check_job():
    try:
        from database import SessionLocal
        from ai.whatsapp.brain import run_slow_day_check
        run_slow_day_check(SessionLocal)
    except Exception as exc:
        logger.error(f"[Slow Day Check] Scheduler job failed: {exc}")


def _run_reservation_reminders_job():
    try:
        from database import SessionLocal
        from ai.whatsapp.brain import run_reservation_reminders
        run_reservation_reminders(SessionLocal)
    except Exception as exc:
        logger.error(f"[Reservation Reminders] Scheduler job failed: {exc}")


def _run_strategist_review_job():
    """Weekly unattended strategy review — the strategist looks at each
    restaurant on its own standing goal, no owner-initiated request. Gated
    behind autonomous_strategist so opting in is explicit (spends LLM tokens
    same as the on-demand endpoint). Narrate-only: pushes the headline via
    WhatsApp + in-app notification, never writes/approves anything itself —
    applying a step still goes through the existing approval endpoints."""
    try:
        import feature_flags
        if not feature_flags.is_enabled("autonomous_strategist"):
            return

        from database import SessionLocal
        from ai.orchestrator.strategist import run_strategy, format_for_whatsapp, STANDING_GOAL
        from ai.whatsapp.brain import send_to_owner
        from events.bus import emit_async, EventType
        import models

        db = SessionLocal()
        try:
            for restaurant in db.query(models.Restaurant).all():
                result = run_strategy(db, restaurant.id, STANDING_GOAL, triggered_by="scheduler")
                if not result.get("available") or result.get("mode") != "llm":
                    continue  # nothing to say if it fell back to deterministic
                strategy = result["strategy"]
                send_to_owner(db, restaurant, format_for_whatsapp(strategy), message_type="strategy_review")
                emit_async(EventType.STRATEGY_REVIEW_GENERATED, {
                    "restaurant_id": restaurant.id,
                    "headline": strategy.get("headline", ""),
                })
        finally:
            db.close()
    except Exception as exc:
        logger.error(f"[Strategist Review] Scheduler job failed: {exc}")


# ── CORS ──────────────────────────────────────────────────────────────────────
# Real Vercel production domain is included as a fallback default (not just
# localhost) — found 2026-07-07 that a misconfigured/placeholder CORS_ORIGINS
# on Railway silently breaks frontend login with a browser-side "network
# error" (CORS preflight is rejected before the request body is ever sent,
# so the backend logs show nothing — this is invisible without checking the
# preflight response directly). CORS_ORIGINS env var still takes priority
# when set correctly; this is a safety net, not a replacement for setting it.
default_origins = (
    "http://localhost:3000,http://127.0.0.1:3000,http://192.168.100.4:3000,"
    "https://restaurant-agent-o38i.vercel.app"
)
cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", default_origins).split(",")]
logger.info(f"[CORS] Allowed origins: {cors_origins}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(TimingMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(BodySizeLimitMiddleware)
# Added last so it wraps OUTERMOST: the request_id is set before any other
# middleware or route runs (so their logs carry it) and the oversized-body
# rejection above still emits under the correlation id.
app.add_middleware(CorrelationIdMiddleware)
from observer_mode import ObserverModeMiddleware
app.add_middleware(ObserverModeMiddleware)
from middleware.money_redaction import MoneyRedactionMiddleware
app.add_middleware(MoneyRedactionMiddleware)
from middleware.founder_readonly import FounderReadOnlyMiddleware
app.add_middleware(FounderReadOnlyMiddleware)

# ── Routers ───────────────────────────────────────────────────────────────────
#
# API versioning (2026-07-10): the data API is now canonically served under
# /api/v1/* (documented in OpenAPI). The original unversioned paths (/orders,
# /menu, …) are ALSO mounted so the current frontend keeps working unchanged, but
# hidden from the schema (include_in_schema=False) to mark them deprecated — new
# consumers should target /api/v1. Migrate the frontend to /api/v1, then drop the
# legacy mount in a later release.
#
# NOT versioned, deliberately:
#   • auth.router already carries its own /api/v1/auth prefix.
#   • webhooks — MacSoft POSTs to a fixed, externally-registered URL; versioning
#     it would break the push endpoint they have already been given.
#   • health — conventionally unversioned (probes/uptime checks hit /health).
# LEVIII Eleven owner + store surfaces only (webhooks + scheduler use DB/ai directly).
_VERSIONED_ROUTERS = [
    staff.router,
    overview.router,
    notifications.router,
    ai_ask.router,
    staff_setup.router,
    store_recipes.router,
    eleven_import.router,
    store_intake.router,
    store_control.router,
    store_cash_close.router,
    store_insights.router,
    store_day.router,
    pos_evidence.router,
    eleven_handover.router,
    eleven_owner.router,
    admin_platform.router,
    team_router.router,
    eleven_dishes.router,
    eleven_money.router,
    eleven_v11_money.router,
    eleven_v11_stock.router,
    eleven_decisions.router,
    eleven_v11_settings.router,
    eleven_v11_team.router,
    team_activity.router,
    founder_console.router,
    eleven_help.router,
    eleven_home.router,
    eleven_outcomes.router,
    store_restock.router,
    store_prep.router,
    store_test.router,
]

app.include_router(auth.router)
app.include_router(health.router)
app.include_router(webhooks.router)
for _r in _VERSIONED_ROUTERS:
    app.include_router(_r, prefix="/api/v1")


@app.get("/")
def read_root():
    return {"service": "Restaurant Agent API", "version": "2.0.0", "status": "ok"}


@app.get("/metrics")
def metrics_endpoint(request: Request):
    """Prometheus scrape target — process-local request counters + latency (see
    metrics.py). By Prometheus convention unauthenticated — which also makes it
    a free traffic-reconnaissance endpoint on a public URL. When METRICS_TOKEN
    is set (recommended in production) it must be supplied as the
    `Authorization: Bearer <token>` header or `?token=` query param. Multi-worker
    aggregation needs a shared collector (same Redis caveat as rate limiting)."""
    from fastapi import HTTPException, Response
    import metrics
    expected = os.getenv("METRICS_TOKEN", "").strip()
    if expected:
        supplied = (
            request.headers.get("authorization", "").removeprefix("Bearer ").strip()
            or request.query_params.get("token", "").strip()
        )
        if supplied != expected:
            raise HTTPException(status_code=403, detail="Forbidden")
    return Response(content=metrics.render(), media_type="text/plain; version=0.0.4")


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    # Bind all interfaces: required inside the container so Railway's edge proxy
    # can reach the app; not exposed directly to the internet.
    uvicorn.run(app, host="0.0.0.0", port=port)  # nosec B104
