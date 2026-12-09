"""Simple city-based delivery pricing; no maps, geocoding, or routing APIs."""
from decimal import Decimal

SHOP_CITY = "uchipuli"
SAME_CITY_CHARGE = Decimal("10.00")
OTHER_CITY_CHARGE = Decimal("20.00")


def calculate_delivery_quote(village_city, order_subtotal=None):
    """Charge ₹10 for Uchipuli and ₹20 for every other entered city."""
    city = " ".join(str(village_city or "").strip().casefold().split())
    if not city:
        raise ValueError("Enter your village or city.")
    same_city = city == SHOP_CITY
    charge = SAME_CITY_CHARGE if same_city else OTHER_CITY_CHARGE
    return {
        "distance_km": None,
        "delivery_charge": charge,
        "status": "quoted",
        "review_note": "",
        "message": "Same-city delivery charge applied." if same_city else "Other-city delivery charge applied.",
    }
