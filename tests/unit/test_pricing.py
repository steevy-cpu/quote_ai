import sqlite3
import unittest
from uuid import UUID

from app.backend.pricing import calculate_quote, initialize_catalog


MOWING = {"service_id": "lawn_mowing", "quantity": "2500", "unit": "sq_ft"}


class PricingTests(unittest.TestCase):
    def setUp(self):
        self.database = sqlite3.connect(":memory:")
        self.addCleanup(self.database.close)
        initialize_catalog(self.database)

    def test_fractional_cents_round_per_line(self):
        from app.backend.pricing import change_catalog_rate
        change_catalog_rate(self.database, "lawn_mowing", ".045", 1)
        result = calculate_quote(self.database, [dict(MOWING, quantity="1")] * 2)
        self.assertEqual([i["line_total_cents"] for i in result["items"]], [5, 5])
        self.assertEqual(result["total_cents"], 10)
        initialize_catalog(self.database)
        self.assertEqual(calculate_quote(self.database, [MOWING])["pricing_version"], 2)

    def test_mowing_quote_matches_the_catalog(self):
        quote = calculate_quote(self.database, [MOWING])

        self.assertEqual(UUID(quote["quote_id"]).version, 4)
        self.assertEqual(quote["pricing_version"], 1)
        self.assertEqual(quote["currency"], "USD")
        self.assertEqual(quote["items"], [
            dict(MOWING, options={}, unit_price_cents=4, line_total_cents=10000)
        ])
        self.assertEqual(quote["subtotal_cents"], 10000)
        self.assertEqual(quote["tax_cents"], 0)
        self.assertEqual(quote["total_cents"], 10000)

    def test_fractional_quantities_round_half_up_per_line(self):
        cleanup = {
            "service_id": "yard_cleanup", "quantity": "1.005",
            "unit": "hour", "options": {},
        }
        quote = calculate_quote(self.database, [cleanup, cleanup, MOWING])

        self.assertEqual([item["line_total_cents"] for item in quote["items"]], [3518, 3518, 10000])
        self.assertEqual(quote["total_cents"], 17036)

    def test_catalog_can_be_seeded_twice(self):
        initialize_catalog(self.database)
        count = self.database.execute("SELECT COUNT(*) FROM service_rates").fetchone()[0]
        self.assertEqual(count, 3)

    def test_catalog_rejects_rate_changes_under_the_same_version(self):
        with self.database:
            self.database.execute("UPDATE service_rates SET unit_price_cents = 1")
        with self.assertRaisesRegex(ValueError, "new pricing version"):
            initialize_catalog(self.database)

    def test_invalid_inputs_return_structured_errors(self):
        missing_quantity = {key: value for key, value in MOWING.items() if key != "quantity"}
        cases = [
            ([], "invalid_items"),
            ([None], "invalid_item"),
            ([dict(MOWING, unit_price_cents=1)], "invalid_item"),
            ([dict(MOWING, service_id="")], "invalid_service_id"),
            ([dict(MOWING, service_id="painting")], "unsupported_service"),
            ([dict(MOWING, unit="hour")], "invalid_unit"),
            ([dict(MOWING, options={"discount": 10})], "unsupported_options"),
            ([missing_quantity], "invalid_quantity"),
        ]
        cases.extend(
            ([dict(MOWING, quantity=value)], "invalid_quantity")
            for value in (0, 2.5, True, None, "0", "-1", "NaN", "1e3", " ")
        )
        for items, code in cases:
            with self.subTest(items=items):
                error = calculate_quote(self.database, items)["error"]
                self.assertEqual(error["code"], code)
                self.assertFalse(error["retryable"])
                self.assertTrue(error["message"])
