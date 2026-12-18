from unittest import TestCase
from unittest.mock import patch
import json

from aviary import creative
from aviary.stock_plan import apply_plan, plan_ingredient, estimate, need, projection


class StockTest(TestCase):
    def test_exact_cycle_and_buffer(self):
        item = dict(cycle=2, qty=40)
        apply_plan(item, [20]*60, "monthly")
        self.assertEqual(item["cover"], 2)
        self.assertEqual(item["target"], 100)
        self.assertEqual(need(item["plan"]["week"], 10), 200)

    def test_quiet(self):
        item = dict(cycle=7, qty=0)
        apply_plan(item, [0]*60, "monthly")
        self.assertIsNone(item["cover"])
        self.assertEqual(item["target"], 0)
        with self.assertRaises(ValueError):
            projection([0]*59, 7, "recent")

    def test_method_and_sudden_change(self):
        h = [2]*53 + [10]*7
        self.assertEqual(estimate(h, 2, "recent"), 20)
        self.assertEqual(projection(h, 2, "monthly")["miss"], round(96 / 29, 4))
        item = dict(supplier_id="unknown", cycle=2, qty=0)
        plan_ingredient(item, h)
        self.assertEqual(item["plan"]["method"], "recent")

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "example"})
    @patch.object(creative, "_stock_until", 0)
    @patch.object(creative, "_stock_cache", {})
    @patch("aviary.creative._generate")
    def test_stock_idea(self, generate):
        item = dict(item_id="a", ingredient="Rice", cover=1, cycle=2, plan={"active": 4})
        generate.return_value = "Check counts before prep."
        for i in range(2):
            result = creative.stock_suggestion(lambda: [json.dumps({"stock": [item]})])
            self.assertEqual(result["item"], "a")
        generate.assert_called_once()

    @patch("aviary.creative._generate")
    def test_off_topic_stock_response(self, generate):
        item = dict(item_id="chick", ingredient="Boneless chicken thigh",
                    cover=1, cycle=2, plan={"active": 12})
        generate.return_value = "Check thyme stems before slicing. Measure total weight."
        result = creative._stock_action("example", item)
        self.assertEqual(result["source"], "rules")
        self.assertNotIn("thyme", result["idea"])
        self.assertIn(item["ingredient"], result["idea"])
        generate.return_value = "Check planned portions against the remaining stock."
        self.assertEqual(creative._stock_action("example", item)["source"], "model")

    def test_measured_lead_and_fallback(self):
        item = dict(supplier_id="G", cycle=7, qty=20)
        plan_ingredient(item, [10]*60)
        self.assertEqual((item["lead"], item["lead_orders"], item["target"]), (1, 9, 40))
        item["supplier_id"] = "unknown"
        plan_ingredient(item, [10]*60)
        self.assertEqual((item["lead"], item["lead_orders"], item["target"]), (7, 0, 100))

    def test_forecast_per_ingredient(self):
        item = dict(supplier_id="G", cycle=7, qty=0)
        plan_ingredient(item, ([1, 1, 1, 1, 15, 1, 1]*9)[:60])
        self.assertEqual(item["plan"]["method"], "weekday")
        plan_ingredient(item, [0]*59+[1])
        self.assertEqual(item["plan"]["method"], "monthly")
