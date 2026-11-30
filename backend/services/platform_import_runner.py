"""Run platform import jobs off the request thread."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from sqlalchemy.orm import Session

import models
from eleven_import import apply_import, parse_csv, parse_xlsx
from services.demo_date_shift import shift_restaurant_dates_to_yesterday, tenant_allows_demo_shift
from services.history_date_align import compute_history_day_shift
from services.platform_history_import import (
    apply_history_pack,
    extract_history_csvs,
    is_history_pack,
)
from staff_audit import record_entry
from time_utils import utcnow

logger = logging.getLogger("platform_import_runner")

def _import_tmp_root() -> Path:
    override = os.getenv("PLATFORM_IMPORT_TMP")
    if override:
        return Path(override)
    repo_root = Path(__file__).resolve().parent.parent.parent
    return repo_root / ".tmp" / "platform_imports"


def _parse(filename: str, data: bytes, sheet: str | None):
    name = (filename or "").lower()
    if is_history_pack(filename, data):
        return None
    if name.endswith(".csv"):
        return parse_csv(data, sheet or "")
    if name.endswith(".xlsx"):
        return parse_xlsx(data)
    raise ValueError("Upload an .xlsx workbook, template .csv, or a history .zip pack.")


def run_platform_import_job(job_id: int) -> None:
    from database import SessionLocal

    db = SessionLocal()
    try:
        job = db.query(models.PlatformImportJob).filter(models.PlatformImportJob.id == job_id).first()
        if job is None or job.status not in ("pending", "running"):
            return
        job.status = "running"
        db.commit()
        actor = db.query(models.User).filter(models.User.id == job.uploaded_by_user_id).first()
        if actor is None:
            job.status = "failed"
            job.error = "Uploader not found."
            job.completed_at = utcnow()
            db.commit()
            return
        path = Path(job.file_path)
        try:
            data = path.read_bytes()
            history = is_history_pack(job.filename, data)
            if history:
                files = extract_history_csvs(data)
                day_shift = None
                if job.align_sales_to_yesterday:
                    restaurant = (
                        db.query(models.Restaurant).filter(models.Restaurant.id == job.restaurant_id).first()
                    )
                    tenant = None
                    if restaurant:
                        tenant = db.query(models.Tenant).filter(models.Tenant.id == restaurant.tenant_id).first()
                    if tenant_allows_demo_shift(tenant):
                        day_shift = compute_history_day_shift(db, job.restaurant_id, files)
                    else:
                        raise ValueError("Date shift is only for demo tenants.")
                summary = apply_history_pack(
                    db, job.restaurant_id, actor, files, day_shift=day_shift
                )
                job.import_kind = "history_pack"
            else:
                parsed = _parse(job.filename, data, job.sheet)
                summary = apply_import(db, job.restaurant_id, actor, parsed)
                job.import_kind = "template"
                if job.align_sales_to_yesterday:
                    shift_restaurant_dates_to_yesterday(db, job.restaurant_id)
            failed_rows: list[dict] = []
            sheets = {k: v for k, v in summary.items() if isinstance(v, dict)}
            inserted = sum(part.get("inserted", 0) for part in sheets.values())
            skipped = sum(part.get("skipped", 0) for part in sheets.values())
            for sheet_name, part in sheets.items():
                for fail in part.get("failed") or []:
                    failed_rows.append({"sheet": sheet_name, **fail})
            db.add(
                models.ImportRun(
                    restaurant_id=job.restaurant_id,
                    uploaded_by_user_id=actor.id,
                    filename=job.filename,
                    inserted=inserted,
                    skipped=skipped,
                    failed_json=json.dumps(failed_rows),
                    summary_json=json.dumps(summary),
                )
            )
            record_entry(
                db,
                job.restaurant_id,
                actor,
                "import_confirmed",
                "import",
                f"{actor.email} confirmed a platform import: {inserted} new row(s), {skipped} already present.",
                detail={"inserted": inserted, "skipped": skipped, "sheets": summary, "via": "admin_platform_async"},
            )
            job.status = "done"
            job.result_json = json.dumps({"inserted": inserted, "skipped": skipped, "sheets": summary})
            job.completed_at = utcnow()
            db.commit()
        except Exception as exc:
            logger.exception("platform import job %s failed", job_id)
            db.rollback()
            job = db.query(models.PlatformImportJob).filter(models.PlatformImportJob.id == job_id).first()
            if job:
                job.status = "failed"
                job.error = str(exc)[:500]
                job.completed_at = utcnow()
                db.commit()
        finally:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
    finally:
        db.close()


def enqueue_platform_import(
    db: Session,
    *,
    restaurant_id: int,
    actor: models.User,
    filename: str,
    data: bytes,
    sheet: str | None,
    align_sales_to_yesterday: bool,
) -> models.PlatformImportJob:
    tmp_root = _import_tmp_root()
    tmp_root.mkdir(parents=True, exist_ok=True)
    kind = "history_pack" if is_history_pack(filename, data) else "template"
    job = models.PlatformImportJob(
        restaurant_id=restaurant_id,
        uploaded_by_user_id=actor.id,
        filename=filename or "upload",
        file_path="",
        sheet=sheet,
        status="pending",
        align_sales_to_yesterday=align_sales_to_yesterday,
        import_kind=kind,
        created_at=utcnow(),
    )
    db.add(job)
    db.flush()
    path = tmp_root / f"job_{job.id}_{filename or 'upload'}"
    path.write_bytes(data)
    job.file_path = str(path)
    db.commit()
    return job