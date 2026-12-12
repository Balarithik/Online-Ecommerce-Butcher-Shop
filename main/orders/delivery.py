"""City-based delivery pricing with an optional owner-managed service area allowlist."""
from decimal import Decimal

from django.conf import settings

SHOP_CITY = "uchipuli"
SAME_CITY_CHARGE = Decimal("10.00")
OTHER_CITY_CHARGE = Decimal("20.00")


def normalize_city(value):
    return " ".join(str(value or "").strip().casefold().split())


def validate_serviceable_city(village_city):
    """Reject cities outside the configured allowlist when one is configured."""
    city = normalize_city(village_city)
    if not city:
        raise ValueError("Enter your village or city.")

    allowed_cities = {
        normalize_city(value)
        for value in getattr(settings, "DELIVERY_SERVICEABLE_CITIES", ())
        if normalize_city(value)
    }
    if allowed_cities and city not in allowed_cities:
        raise ValueError(
            f"Sorry, delivery is not currently available in {str(village_city).strip()}. "
            "Please contact Lakshmi Broliers to confirm service availability."
        )
    return city


def calculate_delivery_quote(village_city, order_subtotal=None):
    """Charge ₹10 for Uchipuli and ₹20 for other serviceable cities."""
    city = validate_serviceable_city(village_city)
    same_city = city == SHOP_CITY
    charge = SAME_CITY_CHARGE if same_city else OTHER_CITY_CHARGE
    return {
        "distance_km": None,
        "delivery_charge": charge,
        "status": "quoted",
        "review_note": "",
        "message": "Same-city delivery charge applied." if same_city else "Other-city delivery charge applied.",
    }
