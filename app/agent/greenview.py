"""Local intake and MCP tool ports for a single Greenview service request."""

from decimal import Decimal
import re

from .mowing_area import NUMBER, mowing_area, quantity
from .workflow import Evidence, Intake, NoSupportingPassages, PricingQuote, QuoteAgent


UNITS = {"lawn_mowing": "sq_ft", "yard_cleanup": "hour", "garden_visit": "visit"}
SERVICES = {
    "lawn_mowing": r"\b(?:mow(?:ing)?|lawn mowing)\b",
    "yard_cleanup": r"\b(?:yard clean[- ]?up|leaf clean[- ]?up|gather (?:the )?leaves)\b",
    "garden_visit": r"\bgarden visits?\b",
}
MEASURES = {
    "yard_cleanup": NUMBER + r"\s+(?:agreed\s+)?hours?\b",
    "garden_visit": NUMBER + r"\s+(?:garden\s+)?visits?\b",
}
DAY = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)


class GreenviewExtractor:
    """Conservative rule-based extraction. Pricing quantities must have service-specific units."""

    def extract(self, customer_message: str, current: Intake) -> dict[str, str]:
        message = customer_message.lower()
        matches = [service for service, pattern in SERVICES.items() if re.search(pattern, message)]
        result = {"scope": customer_message}
        day = DAY.search(message)
        if day:
            result["target_date"] = day.group().title()
        if len(matches) > 1:
            return result
        awaiting_quantity = bool(current.service and not current.quantity)
        if awaiting_quantity and matches and matches[0] != current.service:
            # A quantity for a different service cannot answer the pending question.
            return result
        service = matches[0] if matches else current.service
        if service in (None, "lawn_mowing"):
            result.update(mowing_area(message, current, service))
        if service:
            result["service"] = service
        if service in MEASURES:
            amounts = re.findall(MEASURES[service], message)
            if awaiting_quantity and not amounts:
                unit = {"yard_cleanup": r"\s+hours?", "garden_visit": r"\s+visits?"}[service]
                reply = re.sub(r"^(?:ok(?:ay)?|yes|sure)\b[\s,]*", "", message.strip())
                answer = re.fullmatch(NUMBER + "(?:" + unit + r")?[.!]?", reply)
                if answer:
                    amounts = [answer.group(1)]
            if len(amounts) == 1:
                value = quantity(amounts[0])
                if Decimal(value) > 0:
                    result["quantity"] = value
        return result


class GreenviewAgent(QuoteAgent):
    def _build_proposal(self):
        """Jorge stores the draft scope, quote snapshot and citations in separate fields."""
        intake = self.intake
        if intake.service == "lawn_mowing":
            scope = f"Mow {intake.quantity} square feet of lawn per visit."
        else:
            scope = f"{intake.quantity} {UNITS[intake.service]} of {intake.service.replace('_', ' ')}."
        if intake.target_date:
            scope += f" Requested day: {intake.target_date} (pending staff confirmation)."
        return scope

    def next_question(self):
        missing = self.missing()
        if missing and missing[0] == "service":
            return "Which service should we quote: lawn mowing, yard cleanup, or garden visits?"
        if missing and missing[0] == "quantity":
            if self.intake.service == "lawn_mowing" and self.intake.property_area_sq_ft:
                area = Decimal(self.intake.property_area_sq_ft)
                return (f"Your property is {area:,f} sq. ft. Is all of it mowable grass? "
                        "If only part is grass, how many square feet of mowable lawn should we quote?")
            return {
                "lawn_mowing": "How many square feet of mowable lawn? Include the measured lawn area and unit.",
                "yard_cleanup": "How many agreed hours of yard cleanup? If unknown, staff must estimate them.",
                "garden_visit": "How many garden visits would you like?",
            }[self.intake.service]
        return super().next_question()


class GreenviewPorts:
    def __init__(self, call):
        self.call = call
        self.chunks = []
        self.requested_date = None

    def request_pricing(self, intake):
        self.requested_date = intake.target_date
        item = {"service_id": intake.service, "quantity": intake.quantity, "unit": UNITS[intake.service]}
        quote = self.call("calculate_quote", {"items": [item]})
        lines = tuple((i["service_id"], str(Decimal(i["line_total_cents"]) / 100)) for i in quote["items"])
        return PricingQuote(quote["currency"], lines, quote["quote_id"])

    def retrieve_company_evidence(self, query):
        queries = [query]
        if self.requested_date:
            queries.append("How are preferred dates and appointment reservations confirmed?")
        for topic in queries:
            results = self.call("search_knowledge", {"query": topic, "limit": 3})["chunks"]
            if topic == query and not results:
                raise NoSupportingPassages("Search succeeded but found no supporting service passage.")
            for chunk in results:
                if chunk not in self.chunks:
                    self.chunks.append(chunk)
        return [Evidence(p["chunk_id"], p["source"], p["text"]) for p in self.chunks]

    def deliver_version(self, proposal_id, version):
        return self.call("send_proposal", {
            "proposal_id": proposal_id, "version": version,
            "idempotency_key": f"local-outbox:{proposal_id}:{version}",
        })
