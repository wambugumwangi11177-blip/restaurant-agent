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
        idea = _generate(key, prompt)
        if idea:
            _cached = {"status": "ready", "idea": idea}
            _until = time.monotonic() + 86400
        return _cached
    finally:
        _lock.release()


def _generate(key, prompt):
    try:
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
                return idea.strip()
            logging.getLogger(__name__).warning(
                "Aviary OpenRouter attempt %d had no usable text", attempt + 1
            )
    except httpx.HTTPError:
        return None
    return None


_stock_lock = Lock()
_stock_cache = {"status": "unavailable"}
_stock_until = 0.0


def stock_suggestion(payload):
    global _stock_until, _stock_cache
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return {"status": "unconfigured"}
    if time.monotonic() < _stock_until or not _stock_lock.acquire(blocking=False):
        return _stock_cache
    try:
        if time.monotonic() < _stock_until:
            return _stock_cache
        stock = json.loads(payload()[0])["stock"]
        gaps = [x for x in stock if x["cover"] is not None and x["cover"] < x["cycle"]]
        if not gaps:
            return {"status": "unavailable"}
        item = max(gaps, key=lambda x: x["plan"]["active"])
        idea = _generate(key, (
            f"A fictional kitchen may run short of {item['ingredient']} before its "
            f"usual delivery cycle ends. Used on {item['plan']['active']} of 30 days. "
            "Suggest a reversible check for this ingredient before prep and say what "
            "to measure. Two short plain sentences. No new facts, numbers, links, "
            "markdown, substitutions, food safety advice or order quantities."
        ))
        _stock_cache = ({"status": "ready", "idea": idea, "item": item["item_id"]}
                        if idea else {"status": "unavailable"})
        _stock_until = time.monotonic() + (86400 if idea else 1800)
        return _stock_cache
    finally:
        _stock_lock.release()
