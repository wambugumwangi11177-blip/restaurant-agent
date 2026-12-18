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


def _stock_action(key, item):
    # Only a validated action can reach the UI. The record supplies the ingredient.
    actions = (
        "Confirm the next delivery time with the supplier.",
        "Check planned portions against the remaining stock.",
        "Recount the remaining stock before kitchen handover.",
    )
    name = item["ingredient"]
    choice = _generate(key, (
        f"Kitchen inventory: {name}. Full days covered: {item['cover']}. "
        f"Estimated arrival in {item.get('lead', item['cycle'])} days. Used on {item['plan']['active']} "
        "of the last 30 days. Choose the most useful next check. Return exactly "
        "one sentence copied verbatim from the following options, nothing else:\n"
        + "\n".join(actions)
    ))
    selected = choice in actions
    if not selected:
        choice = actions[0]
    return dict(status="ready", source="model" if selected else "rules",
                item=item["item_id"], idea=f"{name} may run short. {choice}")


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
        gaps = [x for x in stock if x["cover"] is not None and x["cover"] < x.get("lead", x["cycle"])]
        if not gaps:
            return {"status": "unavailable"}
        item = max(gaps, key=lambda x: x["plan"]["active"])
        _stock_cache = _stock_action(key, item)
        _stock_until = time.monotonic() + (86400 if _stock_cache["source"] == "model" else 1800)
        return _stock_cache
    finally:
        _stock_lock.release()
