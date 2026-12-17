"""One shared optional creative suggestion per worker per day, demo facts only."""
import json
import logging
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
        for attempt in range(2):
            try:
                response = httpx.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json={
                        "model": "openrouter/free",
                        "max_tokens": 768,
                        "reasoning": {"enabled": False},
                        "messages": [{"role": "user", "content": prompt}],
                    },
                    timeout=16,
                )
                response.raise_for_status()
                idea = response.json()["choices"][0]["message"]["content"]
            except (httpx.TimeoutException, ValueError, IndexError, TypeError, KeyError):
                idea = None
            if isinstance(idea, str) and 30 <= len(idea.strip()) <= 420 and not re.search(
                r"[<>\d]|https?:|www\.", idea, re.I
            ):
                _cached = {"status": "ready", "idea": idea.strip()}
                _until = time.monotonic() + 86400
                break
            logging.getLogger(__name__).warning(
                "Aviary OpenRouter attempt %d had no usable text", attempt + 1
            )
        return _cached
    except (httpx.HTTPError, ValueError, IndexError, TypeError, KeyError):
        return _cached
    finally:
        _lock.release()
