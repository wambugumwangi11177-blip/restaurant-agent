"""One shared optional creative suggestion per worker per day, demo facts only."""
import json
import os
import re
import time
from threading import Lock

import httpx

_lock = Lock()
_cached = {"status": "unavailable"}
_until = 0.0


def suggestion(payload):
    global _cached, _until
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return {"status": "unconfigured"}
    if time.monotonic() < _until or not _lock.acquire(blocking=False):
        return _cached
    try:
        if time.monotonic() < _until:
            return _cached
        data = json.loads(payload()[0])
        peak = max(data["forecast"], key=lambda x: x["predicted_revenue"])
        prompt = (
            f"A fictional restaurant expects {peak['day']} to be busiest next week. "
            "Suggest one low-cost, reversible service experiment for that day and "
            "how to measure it against a comparable shift. Two short plain English "
            "sentences. No numbers, markdown, links, new factual claims or promises."
        )
        _cached = {"status": "unavailable"}
        _until = time.monotonic() + 1800
        response = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": "openrouter/free", "max_tokens": 180,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=10,
        )
        response.raise_for_status()
        idea = response.json()["choices"][0]["message"]["content"]
        if isinstance(idea, str) and 30 <= len(idea.strip()) <= 420 and not re.search(
            r"[<>\d]|https?:|www\.", idea, re.I
        ):
            _cached = {"status": "ready", "idea": idea.strip()}
            _until = time.monotonic() + 86400
        return _cached
    except (httpx.HTTPError, ValueError, IndexError, TypeError, KeyError):
        return _cached
    finally:
        _lock.release()
