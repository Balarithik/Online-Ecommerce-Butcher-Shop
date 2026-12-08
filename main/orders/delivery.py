import hashlib
import logging
import re
from decimal import Decimal, ROUND_CEILING

import requests
from django.conf import settings
from django.core.cache import cache

from .models import DeliveryPricingConfig, DeliveryRateSlab
from admin_dashboard.service_control import reserve_request, record_result, ServicePaused

logger = logging.getLogger(__name__)

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
ROUTE_CACHE_SECONDS = 60 * 60 * 24

# Tamil Nadu district names help distinguish a locality from its district in
# a customer-entered/saved address. Google receives only the locality/city.
TAMIL_NADU_DISTRICTS = {
    "ariyalur", "chengalpattu", "chennai", "coimbatore", "cuddalore",
    "dharmapuri", "dindigul", "erode", "kallakurichi", "kanchipuram",
    "kanniyakumari", "karur", "krishnagiri", "madurai", "mayiladuthurai",
    "nagapattinam", "namakkal", "nilgiris", "perambalur", "pudukkottai",
    "ramanathapuram", "ranipet", "salem", "sivaganga", "tenkasi",
    "thanjavur", "theni", "thoothukudi", "tiruchirappalli",
    "tirunelveli", "tirupathur", "tiruppur", "tiruvallur",
    "tiruvannamalai", "tiruvarur", "vellore", "viluppuram", "virudhunagar",
}
GENERIC_ADDRESS_PARTS = {
    "india", "tamil nadu", "tn", "home", "work", "other",
    "near", "landmark", "pin", "pincode",
}


class DeliveryQuoteError(Exception):
    """Raised when a trustworthy Google road-distance quote cannot be obtained."""


def city_level_destination(destination_address):
    """Reduce a saved street address to its locality/city for route pricing.

    The original full address remains on the order for the delivery partner.
    This normalized value is used only for distance estimation.
    """
    raw_parts = [part.strip() for part in str(destination_address or "").split(",")]
    parts = []
    for raw in raw_parts:
        part = re.sub(r"\b(?:pin(?:code)?|postal\s*code)\s*[:#-]?\s*\d{6}\b", "", raw, flags=re.I)
        part = re.sub(r"\b\d{6}\b", "", part).strip(" -#")
        normalized = " ".join(part.casefold().split())
        if not normalized or normalized in GENERIC_ADDRESS_PARTS:
            continue
        if normalized in {"tamil nadu", "india"}:
            continue
        parts.append(part)

    if not parts:
        raise DeliveryQuoteError("We couldn't identify the delivery city from your saved address. Please update the address.")

    normalized_parts = [" ".join(part.casefold().split()) for part in parts]
    district_index = next(
        (index for index in range(len(normalized_parts) - 1, -1, -1)
         if normalized_parts[index] in TAMIL_NADU_DISTRICTS),
        None,
    )

    if district_index is not None and district_index > 0:
        locality = parts[district_index - 1]
        district = parts[district_index]
        # If the preceding component is a house/street fragment (common for
        # city-only addresses such as "12 Main Road, Chennai"), route to the
        # district/city itself rather than treating the street as a locality.
        street_fragment = bool(re.search(
            r"\\d|\\b(road|rd|street|st|lane|ln|door|flat|house|plot|apartment|near)\\b",
            locality,
            flags=re.I,
        ))
        destination_parts = [district] if street_fragment else [locality, district]
    elif district_index == 0:
        destination_parts = [parts[0]]
    else:
        # Without a recognized district, the last comma-separated component
        # is the best city/locality candidate (e.g. "... , Madurai").
        destination_parts = [parts[-1]]

    return ", ".join(destination_parts + ["Tamil Nadu", "India"])


def get_google_road_distance_km(destination_address):
    api_key = getattr(settings, "GOOGLE_MAPS_API_KEY", "")
    origin_address = getattr(settings, "DELIVERY_SHOP_ADDRESS", "")
    if not api_key:
        raise DeliveryQuoteError("Google Maps is not configured. Please contact the shop.")
    if not origin_address:
        raise DeliveryQuoteError("The shop delivery origin is not configured.")

    city_destination = city_level_destination(destination_address)
    normalized = " ".join(city_destination.casefold().split())
    cache_key = "delivery-route-city-km:" + hashlib.sha256(
        f"{origin_address.casefold()}|{normalized}".encode("utf-8")
    ).hexdigest()
    cached_distance = cache.get(cache_key)
    if cached_distance is not None:
        return Decimal(str(cached_distance)).quantize(Decimal("0.01"))

    payload = {
        "origin": {"address": origin_address},
        "destination": {"address": city_destination},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_UNAWARE",
        "regionCode": "IN",
        "languageCode": "en-IN",
        "units": "METRIC",
    }
    reserved = False
    try:
        reserve_request("google_maps", "compute_routes", essential=False)
        reserved = True
        response = requests.post(
            ROUTES_URL,
            json=payload,
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": "routes.distanceMeters",
            },
            timeout=(3.05, 12),
        )
        response.raise_for_status()
        data = response.json()
    except ServicePaused as exc:
        raise DeliveryQuoteError("Delivery distance service is temporarily paused. Please contact the shop.") from exc
    except (requests.RequestException, ValueError) as exc:
        if reserved:
            record_result("google_maps", "compute_routes", False, str(exc)[:255])
        logger.warning("Google Routes API request failed: %s", exc)
        raise DeliveryQuoteError("We couldn't calculate the delivery-city distance. Please try again.") from exc

    routes = data.get("routes") or []
    if not routes or not isinstance(routes[0].get("distanceMeters"), (int, float)):
        if reserved:
            record_result("google_maps", "compute_routes", False, "No route returned for city-level destination")
        logger.warning("Google Routes API returned no usable route: %s", data.get("error", data))
        raise DeliveryQuoteError("We couldn't find a drivable route to this delivery city. Please contact the shop.")

    if reserved:
        record_result("google_maps", "compute_routes", True)

    distance_km = (Decimal(str(routes[0]["distanceMeters"])) / Decimal("1000")).quantize(
        Decimal("0.01"), rounding=ROUND_CEILING
    )
    cache.set(cache_key, str(distance_km), ROUTE_CACHE_SECONDS)
    return distance_km


def calculate_delivery_quote(destination_address, order_subtotal):
    distance_km = get_google_road_distance_km(destination_address)
    config, _ = DeliveryPricingConfig.objects.get_or_create(pk=1)

    if distance_km > config.manual_review_distance_km:
        return {
            "distance_km": distance_km,
            "delivery_charge": None,
            "status": "manual_review",
            "review_note": (
                f"Delivery is beyond the standard {config.manual_review_distance_km} km service radius. "
                "The shop must confirm availability and delivery fee."
            ),
            "message": "This delivery locality is beyond the standard service area. The shop will confirm availability and charges.",
        }

    subtotal = Decimal(str(order_subtotal)).quantize(Decimal("0.01"))
    if config.free_delivery_enabled and subtotal >= config.free_delivery_minimum_order:
        return {
            "distance_km": distance_km,
            "delivery_charge": Decimal("0.00"),
            "status": "quoted",
            "review_note": "",
            "message": "Free delivery applied.",
        }

    slab = None
    for candidate in DeliveryRateSlab.objects.all():
        lower = distance_km >= candidate.min_distance_km if candidate.min_distance_km == 0 else distance_km > candidate.min_distance_km
        if lower and distance_km <= candidate.max_distance_km:
            slab = candidate
            break

    if slab is None:
        return {
            "distance_km": distance_km,
            "delivery_charge": None,
            "status": "manual_review",
            "review_note": "No automatic delivery rate is configured for this distance; shop confirmation is required.",
            "message": "Your delivery locality needs a delivery-fee confirmation from the shop.",
        }

    return {
        "distance_km": distance_km,
        "delivery_charge": slab.delivery_charge.quantize(Decimal("0.01")),
        "status": "quoted",
        "review_note": "",
        "message": "Delivery charge calculated using Google Maps road distance to your locality.",
    }
