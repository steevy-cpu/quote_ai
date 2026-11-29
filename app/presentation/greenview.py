"""Customer-readable descriptions of the quantities on a saved Greenview quote."""

from decimal import Decimal


def work_description(item):
    amount = item["quantity"]
    plural = Decimal(amount) != 1
    service = item["service_id"]
    if service == "lawn_mowing":
        return f"Mow {amount} sq ft of lawn per visit"
    if service == "garden_visit":
        return f"Garden care for {amount} {'visits' if plural else 'visit'}"
    if service == "yard_cleanup":
        return f"Yard cleanup for {amount} {'hours' if plural else 'hour'}"
    return f"{service.replace('_', ' ').capitalize()} ({amount} {item['unit'].replace('_', ' ')})"
