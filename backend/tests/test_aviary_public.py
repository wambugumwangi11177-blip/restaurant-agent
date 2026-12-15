"""Run with the opt-in synthetic Aviary fixture. No tenant credentials needed."""

import os
from pathlib import Path
from unittest import SkipTest


def test_aviary_public():
    from aviary.engine import build

    if (
        not os.getenv("AVIARY_DEMO_PARTS")
        and not (Path(__file__).parents[1] / "aviary" / "sample.zip").exists()
    ):
        raise SkipTest("Aviary demo fixture unavailable")
    data = build()
    days = data["days"]
    assert len(days) == 60
    assert sum(d["tickets"] for d in days) == 287
    assert sum(d["sales"] for d in days) == 410950
    assert round(sum(d["net"] for d in days), 2) == -10326.60
    assert len(data["stock"]) == 339
    assert len(data["menu"]) == 424
    assert len(data["recipes"]) == 1054
    assert data["forecast"][0]["date"] == "2026-10-31"
    assert len(data["forecast"]) == 7
    assert all("cashier" not in x for x in data["till_lines"])
    assert all("accepted_by" not in x for x in data["ingredient_handovers"])
