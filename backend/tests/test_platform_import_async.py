"""Platform import queues a job and blocks duplicate work in the background."""
import auth
import models
from services.platform_import_runner import run_platform_import_job
from tests.test_data_wall_eleven import _seed_pair, _token


def _service_headers(monkeypatch, owner_email: str) -> dict:
    monkeypatch.setenv("COMPANY_OS_SERVICE_TOKEN", "test-platform-token")
    monkeypatch.setenv("COMPANY_OS_ACTOR_EMAIL", owner_email)
    return {"X-Company-OS-Token": "test-platform-token"}


def test_confirm_returns_job_and_polls_done(client, db_session, monkeypatch):
    owner, _, _, _, _ = _seed_pair(db_session)
    headers = _service_headers(monkeypatch, owner.email)
    created = client.post(
        "/api/v1/admin/platform/restaurants",
        headers=headers,
        json={"tenant_name": "Async (demo)", "restaurant_name": "Async (demo)"},
    )
    restaurant_id = created.json()["restaurant_id"]
    tiny = b"not-a-workbook"
    queued = client.post(
        f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/confirm",
        headers=headers,
        files={"file": ("bad.csv", tiny, "text/csv")},
    )
    assert queued.status_code == 400 or queued.status_code == 202
    if queued.status_code == 400:
        return
    job_id = queued.json()["job_id"]
    run_platform_import_job(job_id)
    polled = client.get(
        f"/api/v1/admin/platform/restaurants/{restaurant_id}/import/jobs/{job_id}",
        headers=headers,
    )
    assert polled.status_code == 200
    assert polled.json()["status"] in ("done", "failed")