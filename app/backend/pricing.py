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
        connection.execute("""
            CREATE TABLE IF NOT EXISTS company_rate_changes (
                revision INTEGER PRIMARY KEY, service_id TEXT NOT NULL, unit_rate TEXT NOT NULL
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


def usd_rate(cents):
    dollars = Decimal(cents).scaleb(-2)
    return format(dollars, f".{max(2, -dollars.as_tuple().exponent)}f")


def valid_rate(value):
    return (isinstance(value, str) and len(value) <= 16
            and re.fullmatch(r"(?:[0-9]{1,9}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})", value)
            and Decimal(value) > 0)


def active_catalog(connection):
    rows = connection.execute("""
        SELECT s.service_id, s.unit, s.unit_price_cents,
               (SELECT unit_rate FROM company_rate_changes WHERE service_id=s.service_id
                ORDER BY revision DESC LIMIT 1), (SELECT MAX(revision) FROM company_rate_changes)
        FROM service_rates s WHERE s.pricing_version=? ORDER BY s.service_id
    """, (PRICING_VERSION,)).fetchall()
    return {"version": (rows[0][4] if rows else None) or PRICING_VERSION,
            "rates": [{"service_id": sid, "unit": unit, "unit_rate": override or usd_rate(cents)}
                      for sid, unit, cents, override, _ in rows]}


def change_catalog_rate(connection, service_id, rate, version):
    if not valid_rate(rate) or type(version) is not int:
        return _error("invalid_rate", "Enter a positive USD rate with up to six decimal places and a catalog version.")
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        catalog = active_catalog(connection)
        if catalog["version"] != version:
            return _error("version_conflict", "Reload the catalog before changing its rates.")
        if service_id not in {item["service_id"] for item in catalog["rates"]}:
            return _error("unsupported_service", "Choose a service from the catalog.")
        connection.execute("INSERT INTO company_rate_changes VALUES (?, ?, ?)",
                           (version + 1, service_id, usd_rate(rate_cents(rate))))
        return active_catalog(connection)


def rate_cents(dollars):
    cents = Decimal(dollars).scaleb(2).normalize()
    return int(cents) if cents == cents.to_integral_value() else format(cents, "f")


def line_amount(quantity, cents):
    with localcontext() as context:
        context.prec = len(quantity) + len(str(cents)) + 2
        return int((Decimal(quantity) * Decimal(cents)).to_integral_value(rounding=ROUND_HALF_UP))


def adjusted_quote(quote, index, rate, reason):
    """Derive a new snapshot from this version's saved prices, independently of the catalog."""
    if type(index) is not int or not 0 <= index < len(quote["items"]) or not valid_rate(rate):
        return _error("invalid_adjustment", "Choose a line and enter a positive USD rate (up to six decimal places).")
    if not isinstance(reason, str) or not 0 < len(reason.strip()) <= 250:
        return _error("invalid_adjustment", "Give a short reason (up to 250 characters).")
    items = list(quote["items"])
    item = items[index]
    cents = rate_cents(rate)
    if Decimal(cents) == Decimal(item["unit_price_cents"]):
        return _error("invalid_adjustment", "Enter a different unit rate.")
    items[index] = dict(item, original_unit_price_cents=item.get("original_unit_price_cents", item["unit_price_cents"]),
                        adjustment_reason=reason.strip(), unit_price_cents=cents,
                        line_total_cents=line_amount(item["quantity"], cents))
    subtotal = sum(line["line_total_cents"] for line in items)
    return dict(quote, quote_id=str(uuid4()), items=items, subtotal_cents=subtotal,
                total_cents=subtotal + quote["tax_cents"])


def _error(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message, "retryable": False}}


def calculate_quote(connection: sqlite3.Connection, items: list[dict]) -> dict:
    """Return a quote snapshot or a structured error for invalid input."""
    if not isinstance(items, list) or not items:
        return _error("invalid_items", "Provide at least one quote item.")

    catalog = active_catalog(connection)
    rates = {rate["service_id"]: rate for rate in catalog["rates"]}
    quote_items = []
    for item in items:
        if not isinstance(item, dict) or item.keys() - {"service_id", "quantity", "unit", "options"}:
            return _error("invalid_item", "Provide a quote item with service_id, quantity, and unit.")

        service_id = item.get("service_id")
        if not isinstance(service_id, str) or not service_id.strip():
            return _error("invalid_service_id", "Provide a service ID.")
        rate = rates.get(service_id)
        if rate is None:
            return _error("unsupported_service", "This service is not in the pricing catalog.")

        unit, unit_price_cents = rate["unit"], rate_cents(rate["unit_rate"])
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

        quote_items.append({
            "service_id": service_id,
            "quantity": quantity_text,
            "unit": unit,
            "options": {},
            "unit_price_cents": unit_price_cents,
            "line_total_cents": line_amount(quantity_text, unit_price_cents),
        })

    subtotal_cents = sum(item["line_total_cents"] for item in quote_items)
    tax_cents = 0  # Demo assumption until the team defines tax rules.
    return {
        "quote_id": str(uuid4()),
        "pricing_version": catalog["version"],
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
