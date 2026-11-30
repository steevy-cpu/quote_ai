"""Resolve square-foot measurements in the context of the pending mowing question."""

from decimal import Decimal
import re


WORDS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))
NUMBER = r"(?<![\w.,-])(" + "|".join(WORDS) + r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
AREA = re.compile(NUMBER + r"\s*(?:sq\.?\s*ft\.?|squared?\s+(?:feet|foot))(?!\w)")
CLAUSE = re.compile(r"[,;.!?]|\b(?:and|but|whereas|while)\b")
LAWN = re.compile(r"\b(?:lawn|grass|turf|mowable area)\b")
LOT = re.compile(r"\b(?:property|lot|parcel|yard)\b")
OTHER_SURFACE = re.compile(r"\b(?:driveway|patio|pavement|concrete|paving|house|garage|shed|building|deck|roof)\b")
UNCERTAIN = re.compile(r"\b(?:if|maybe|might|unsure|uncertain|or|between|at least|at most|less than|more than|not sure|don't know)\b"
                       r"|\d\s*[-–—]\s*\d|\d\s+to\s+\d")
ALL_GRASS = re.compile(r"(?:(?:yes|yeah|yep)[,\s]+)?(?:all of it(?: is (?:mowable )?(?:grass|lawn))?|the whole (?:lot|property)"
                       r"|(?:it(?:'s| is) )?all (?:mowable )?(?:grass|lawn))|yes|yeah|yep")


def quantity(value):
    return str(WORDS.get(value, value)).replace(",", "")


def area_role(left, right, pending):
    # A service name in "lawn mowing on my property" does not label the area as grass.
    context = re.sub(r"\blawn mowing\b", "", f"{left} {right}")
    lawn, lot = bool(LAWN.search(context)), bool(LOT.search(context))
    if (lawn and lot) or OTHER_SURFACE.search(context) or re.search(r"\bnot\b|n't\b", context):
        return None
    if lot:
        return "property"
    if re.fullmatch(r"(?:needs?|requires?) mowing[.!]?", right) and not UNCERTAIN.search(context):
        return "lawn"
    if lawn:
        return "lawn"
    if pending and not right.strip(" .!"):
        # A single unqualified measurement can refer back to the area we asked
        # for. Resolve its referent independently of fillers and word order.
        if not left or re.fullmatch(r"(?:ok(?:ay)?|yes|sure)[,\s]*", left):
            return "lawn"
        other_object = re.search(r"\b(?:my|our|the|an?)\s+(?!(?:area|measurement)\b)\w+", left)
        refers_back = re.search(r"\b(?:it|this|that|measured|the area|the measurement)\b", left)
        if refers_back and not other_object:
            return "lawn"
    return None


def mowing_area(message, current, service):
    """Return separate unconfirmed property and billable lawn areas for this turn."""
    message = message.lower().replace("’", "'").strip()
    pending = current.service == "lawn_mowing" and not current.quantity
    known_lot = current.property_area_sq_ft
    answer = message.rstrip(".,! ").strip()
    if pending and known_lot and ALL_GRASS.fullmatch(answer):
        return {"quantity": known_lot}
    if pending and re.match(r"^no\b", answer) and not AREA.search(answer):
        return {"property_area_sq_ft": ""}

    measurements = list(AREA.finditer(message))
    if not measurements:
        bare = re.fullmatch(r"(?:(?:ok(?:ay)?|yes|sure)[,\s]+)?" + NUMBER, answer)
        if not (pending and bare):
            return {}
        value = quantity(bare[1])
        if Decimal(value) > 0 and (not known_lot or Decimal(value) <= Decimal(known_lot)):
            return {"quantity": value}
        return {}

    # Never resolve ranges or competing numbers by choosing the first measurement.
    remainder = AREA.sub(" ", message)
    if (UNCERTAIN.search(message) or re.search(r"\d", remainder)
            or re.search(r"\b(?:except|minus|excluding)\b", message)):
        return {"property_area_sq_ft": ""}
    lots, lawns = set(), set()
    for i, match in enumerate(measurements):
        start = measurements[i - 1].end() if i else 0
        end = measurements[i + 1].start() if i + 1 < len(measurements) else len(message)
        left = message[start:match.start()].strip()
        right = message[match.end():end].strip()
        # Split only *between* measurements. A trailing qualification such as
        # "400 sq ft, that's the whole property" still describes the same area.
        if i:
            left = CLAUSE.split(left)[-1].strip()
        if i + 1 < len(measurements):
            right = CLAUSE.split(right)[0].strip()
        role = area_role(left, right, pending and len(measurements) == 1)
        value = quantity(match[1])
        if Decimal(value) <= 0:
            return {"property_area_sq_ft": ""}
        if role == "property":
            lots.add(value)
        elif role == "lawn":
            lawns.add(value)
        else:
            return {"property_area_sq_ft": ""}

    if len(lots) > 1 or len(lawns) > 1:
        return {"property_area_sq_ft": ""}
    fields = {}
    if lots:
        known_lot, = lots
        fields["property_area_sq_ft"] = known_lot
    if lawns and service == "lawn_mowing":
        lawn_area, = lawns
        if known_lot and Decimal(lawn_area) > Decimal(known_lot):
            return {"property_area_sq_ft": known_lot}
        fields["quantity"] = lawn_area
    return fields
