import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from aviary import creative, learning


class LearningTest(unittest.TestCase):
    def sample(self):
        return {"days": [{"day": (date(2026, 9, 1) + timedelta(days=i)).isoformat(),
                          "sales": 500 * (i % 7)} for i in range(60)],
                "forecast": [{} for _ in range(7)]}

    def test_history_only(self):
        d = self.sample()
        learning.enrich(d)
        self.assertAlmostEqual(sum(d["learning"]["weights"]), 1)
        week = d["learning"]["weeks"][0]
        d["days"][-1]["sales"] = 50000
        learning.enrich(d)
        self.assertEqual(week, d["learning"]["weeks"][0])

    def test_closed_days(self):
        d = self.sample()
        for day in d["days"]:
            day["sales"] = 0
        learning.enrich(d)
        self.assertEqual(d["learning"]["error"], 0)
        self.assertEqual(d["forecast"][0]["confidence_low"], 0)

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": ""})
    def test_no_key(self):
        self.assertEqual(creative.suggestion(None)["status"], "unconfigured")

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "example"})
    @patch.object(creative, "_until", 0)
    @patch.object(creative, "_cached", {})
    @patch("aviary.creative.httpx.post")
    def test_shared_idea(self, post):
        def payload():
            return [json.dumps({"forecast": [{"day": "Friday", "predicted_revenue": 321}]})]

        idea = "Try a dedicated pickup counter. Compare waiting time."
        post.return_value.json.return_value = {"choices": [{"message": {"content": idea}}]}
        for _ in range(2):
            self.assertEqual(creative.suggestion(payload)["idea"], idea)
        post.assert_called_once()
        self.assertNotIn("321", str(post.call_args.kwargs["json"]))

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "example"})
    @patch.object(creative, "_until", 0)
    @patch.object(creative, "_cached", {})
    @patch("aviary.creative.httpx.post")
    def test_incomplete_reply(self, post):
        def payload():
            return [json.dumps({"forecast": [{"day": "Friday", "predicted_revenue": 321}]})]

        idea = "Try a dedicated pickup counter. Compare waiting time."
        post.return_value.json.side_effect = [
            {"choices": [{"message": {"content": content}}]} for content in ("", idea)
        ]
        self.assertEqual(creative.suggestion(payload)["idea"], idea)
        self.assertEqual(post.call_count, 2)
