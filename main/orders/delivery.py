"""Village-based delivery pricing; no maps, geocoding, or routing APIs."""
from decimal import Decimal

from .delivery_areas import (
    SHOP_CENTRE,
    delivery_charge_for_distance,
    find_delivery_area,
    normalize_area_name,
)

SHOP_CITY = normalize_area_name(SHOP_CENTRE)


def validate_serviceable_city(village_city):
    """Return the canonical village name or reject unknown/out-of-zone locations."""
    area = find_delivery_area(village_city)
    if not area:
        entered = str(village_city or "").strip()
        if not entered:
            raise ValueError("Enter your village or city.")
        raise ValueError(
            f"Delivery is not listed for {entered}. Choose a village from the suggestions "
            "or contact Lakshmi Broilers to confirm service."
        )
    return area["name"]


def calculate_delivery_quote(village_city, order_subtotal=None):
    """Calculate a fixed distance-slab fee for a curated Uchipuli-area village."""
    canonical_name = validate_serviceable_city(village_city)
    area = find_delivery_area(canonical_name)
    distance = area["distance_km"]
    charge = delivery_charge_for_distance(distance)
    return {
        "distance_km": distance,
        "delivery_charge": charge,
        "status": "quoted",
        "review_note": "",
        "village": canonical_name,
        "message": (
            f"Approx. {distance.normalize()} km from {SHOP_CENTRE}; "
            f"delivery charge ₹{charge:.0f}."
        ),
    }
