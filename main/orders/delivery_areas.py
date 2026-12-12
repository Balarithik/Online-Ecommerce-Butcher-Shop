"""Curated Uchipuli-area delivery locations and approximate distance pricing.

Distances are approximate locality-to-locality planning estimates, not live road
routing. Confirm outer-area coverage with the shop before expanding the catalog.
"""
from decimal import Decimal

SHOP_CENTRE = "Uchipuli"

# Approximate distance from the shared Uchipuli map-pin centre, in kilometres.
# These are not road-route distances. The finite catalog prevents arbitrary
# locations from receiving a delivery quote.
DELIVERY_AREAS = (
    {"name": "Uchipuli", "distance_km": Decimal("0.0"), "aliases": ("Uchippuli",)},
    {"name": "Enmanamkondan", "distance_km": Decimal("2.0"), "aliases": ("Enmanankondan", "Enmanam Kondan")},
    {"name": "Irumeni", "distance_km": Decimal("2.0"), "aliases": ()},
    {"name": "Keelanagachi", "distance_km": Decimal("3.0"), "aliases": ("Nagachi Keela", "Keela Nagachi")},
    {"name": "Nagachi", "distance_km": Decimal("3.0"), "aliases": ()},
    {"name": "Pudumadam", "distance_km": Decimal("3.2"), "aliases": ("Puthumadam",)},
    {"name": "Pirappanvalasai", "distance_km": Decimal("3.5"), "aliases": ("Pirappan Valasai",)},
    {"name": "Nochiyurani", "distance_km": Decimal("4.0"), "aliases": ("Nochiyoorani",)},
    {"name": "Thamaraikulam", "distance_km": Decimal("5.0"), "aliases": ("Thamarai Kulam",)},
    {"name": "Attangarai", "distance_km": Decimal("5.0"), "aliases": ("Attrangarai", "Athangarai")},
    {"name": "Mochiurani", "distance_km": Decimal("5.2"), "aliases": ("Mochiyurani",)},
    {"name": "Alagankulam", "distance_km": Decimal("6.4"), "aliases": ("Alakankulam",)},
    {"name": "Perungulam", "distance_km": Decimal("10.5"), "aliases": ()},
    {"name": "Rettaiyurani", "distance_km": Decimal("9.0"), "aliases": ()},
    {"name": "Panaikulam", "distance_km": Decimal("9.6"), "aliases": ("Panaikkulam",)},
    {"name": "Vedalai", "distance_km": Decimal("11.3"), "aliases": ("Vethalai",)},
    {"name": "Muttupettai", "distance_km": Decimal("11.3"), "aliases": ("Muthupettai",)},
    {"name": "Erniyur", "distance_km": Decimal("13.1"), "aliases": ("Eraniyur",)},
    {"name": "Mandapam", "distance_km": Decimal("14.0"), "aliases": ()},
    {"name": "Sembadaiyarkulam", "distance_km": Decimal("14.0"), "aliases": ("Sambadaiyarkulam", "Sembadaiarkulam")},
    {"name": "Puduvalasai", "distance_km": Decimal("15.0"), "aliases": ("Puduvilasai", "Puduvlasai")},
    {"name": "Vellariodai", "distance_km": Decimal("16.0"), "aliases": ("Vellarioodai",)},
    {"name": "Therbogi", "distance_km": Decimal("17.0"), "aliases": ("Therbhogi",)},
    {"name": "Valantharavai", "distance_km": Decimal("17.0"), "aliases": ("Valantaravai",)},
    {"name": "Koravalli", "distance_km": Decimal("18.0"), "aliases": ()},
    {"name": "Manangudi", "distance_km": Decimal("18.0"), "aliases": ()},
    {"name": "Karan", "distance_km": Decimal("18.0"), "aliases": ()},
    {"name": "Kumbaram", "distance_km": Decimal("18.0"), "aliases": ()},
    {"name": "Kusavankudi", "distance_km": Decimal("19.0"), "aliases": ()},
    {"name": "Sathakonvalasai", "distance_km": Decimal("19.0"), "aliases": ("Sattakonvalasai", "Sathakkonvalasai")},
    {"name": "Maraikayarpattinam", "distance_km": Decimal("19.0"), "aliases": ("Maraikayar Pattinam",)},
    {"name": "Pattinamkathan", "distance_km": Decimal("20.0"), "aliases": ("Pattinam Kathan", "Pattinamkattan")},
)


def normalize_area_name(value):
    return " ".join(str(value or "").strip().casefold().split())


def delivery_charge_for_distance(distance_km):
    distance = Decimal(str(distance_km))
    if distance > Decimal("20.0"):
        raise ValueError("Delivery is currently available only within approximately 20 km of Uchipuli.")
    if distance <= Decimal("3.0"):
        return Decimal("10.00")
    if distance <= Decimal("7.0"):
        return Decimal("20.00")
    if distance <= Decimal("12.0"):
        return Decimal("30.00")
    if distance <= Decimal("16.0"):
        return Decimal("40.00")
    return Decimal("50.00")


def _area_index():
    index = {}
    for area in DELIVERY_AREAS:
        index[normalize_area_name(area["name"])] = area
        for alias in area["aliases"]:
            index[normalize_area_name(alias)] = area
    return index


_AREA_INDEX = _area_index()


def find_delivery_area(value):
    return _AREA_INDEX.get(normalize_area_name(value))


def search_delivery_areas(query="", limit=10):
    normalized_query = normalize_area_name(query)
    if not normalized_query:
        return list(DELIVERY_AREAS[:limit])

    matches = []
    for area in DELIVERY_AREAS:
        names = (area["name"], *area["aliases"])
        if any(normalize_area_name(name).startswith(normalized_query) for name in names):
            matches.append(area)
    if len(matches) < limit:
        for area in DELIVERY_AREAS:
            if area in matches:
                continue
            names = (area["name"], *area["aliases"])
            if any(normalized_query in normalize_area_name(name) for name in names):
                matches.append(area)
    return matches[:limit]
