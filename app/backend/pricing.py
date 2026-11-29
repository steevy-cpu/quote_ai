"""SQLite pricing catalog and quote calculations for the QuoteAI demo."""

import argparse
from contextlib import closing
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4


PRICING_VERSION = 1
CATALOG_PATH = Path(__file__).with_name("synthetic_rates.json")
QUANTITY_PATTERN = re.compile(r"[0-9]+(?:\.[0-9]+)?")
MAX_QUANTITY_LENGTH = 64


def initialize_catalog(connection: sqlite3.Connection) -> None:
    """Create the catalog and seed the current synthetic price version."""
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if catalog["pricing_version"] != PRICING_VERSION:
        raise ValueError("Synthetic catalog version does not match the pricing engine.")

    with connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS service_rates (
                pricing_version INTEGER NOT NULL CHECK (pricing_version > 0),
                service_id TEXT NOT NULL,
                unit TEXT NOT NULL,
                unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0),
                PRIMARY KEY (pricing_version, service_id)
            )
        """)
        seed_rates = {
            rate["service_id"]: (rate["unit"], rate["unit_price_cents"])
            for rate in catalog["rates"]
        }
        existing_rates = {
            service_id: (unit, price)
            for service_id, unit, price in connection.execute("""
                SELECT service_id, unit, unit_price_cents
                FROM service_rates
                WHERE pricing_version = ?
            """, (PRICING_VERSION,))
        }
        if existing_rates and existing_rates != seed_rates:
            raise ValueError("Catalog rates changed. Use a new pricing version.")

        connection.executemany("""
            INSERT INTO service_rates
                (pricing_version, service_id, unit, unit_price_cents)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (pricing_version, service_id) DO NOTHING
        """, (
            (PRICING_VERSION, service_id, unit, price)
            for service_id, (unit, price) in seed_rates.items()
        ))


def _get_rate(connection: sqlite3.Connection, service_id: str):
    return connection.execute("""
        SELECT unit, unit_price_cents
        FROM service_rates
        WHERE pricing_version = ? AND service_id = ?
    """, (PRICING_VERSION, service_id)).fetchone()


def _error(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message, "retryable": False}}


def calculate_quote(connection: sqlite3.Connection, items: list[dict]) -> dict:
    """Return a quote snapshot or a structured error for invalid input."""
    if not isinstance(items, list) or not items:
        return _error("invalid_items", "Provide at least one quote item.")

    quote_items = []
    for item in items:
        if not isinstance(item, dict) or item.keys() - {"service_id", "quantity", "unit", "options"}:
            return _error("invalid_item", "Provide a quote item with service_id, quantity, and unit.")

        service_id = item.get("service_id")
        if not isinstance(service_id, str) or not service_id.strip():
            return _error("invalid_service_id", "Provide a service ID.")
        rate = _get_rate(connection, service_id)
        if rate is None:
            return _error("unsupported_service", "This service is not in the pricing catalog.")

        unit, unit_price_cents = rate
        if item.get("unit") != unit:
            return _error("invalid_unit", f"Use {unit} for this service.")

        quantity_text = item.get("quantity")
        if (
            not isinstance(quantity_text, str)
            or len(quantity_text) > MAX_QUANTITY_LENGTH
            or not QUANTITY_PATTERN.fullmatch(quantity_text)
        ):
            return _error("invalid_quantity", "Provide a positive quantity as a decimal string.")
        quantity = Decimal(quantity_text)
        if quantity <= 0:
            return _error("invalid_quantity", "Provide a quantity greater than zero.")

        options = item.get("options", {})
        if not isinstance(options, dict) or options:
            return _error("unsupported_options", "Use an empty options object for demo pricing.")

        # Keep enough precision for the multiplication before rounding to whole cents.
        with localcontext() as context:
            context.prec = len(quantity.as_tuple().digits) + len(str(unit_price_cents)) + 1
            line_total = (quantity * unit_price_cents).to_integral_value(rounding=ROUND_HALF_UP)
        quote_items.append({
            "service_id": service_id,
            "quantity": quantity_text,
            "unit": unit,
            "options": {},
            "unit_price_cents": unit_price_cents,
            "line_total_cents": int(line_total),
        })

    subtotal_cents = sum(item["line_total_cents"] for item in quote_items)
    tax_cents = 0  # Demo assumption until the team defines tax rules.
    return {
        "quote_id": str(uuid4()),
        "pricing_version": PRICING_VERSION,
        "currency": "USD",
        "items": quote_items,
        "subtotal_cents": subtotal_cents,
        "tax_cents": tax_cents,
        "total_cents": subtotal_cents + tax_cents,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create the synthetic QuoteAI pricing database.")
    parser.add_argument("database", type=Path, help="Path for the SQLite database")
    args = parser.parse_args()
    args.database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(args.database)) as database:
        initialize_catalog(database)
    print(f"Synthetic pricing catalog ready at {args.database}")
