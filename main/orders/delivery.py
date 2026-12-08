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


def city_level_destination(address):
    """Reduce a saved street address to locality/city for delivery pricing.

    The full address remains on the order for the rider. Google Routes receives
    only locality/city details so house-number formatting does not break lookup.
    """
    parts = []
    for raw_part in str(address or "").split(","):
        part = " ".join(raw_part.strip().split())
        part = re.sub(r"\b(?:PIN|Pincode|Postal Code)\s*:?\s*\d{5,6}\b", "", part, flags=re.I).strip()
        part = re.sub(r"\b\d{6}\b", "", part).strip()
        if not part or part.casefold() in {"india", "bharat"}:
            continue
        if part.casefold().startswith(("near ", "landmark:")):
            continue
        parts.append(part)

    if not parts:
        raise DeliveryQuoteError("We couldn't identify the city in your saved address. Please update it with its locality and city.")

    state_names = (
        "tamil nadu", "kerala", "karnataka", "andhra pradesh", "telangana",
        "maharashtra", "goa", "gujarat", "rajasthan", "uttar pradesh",
        "madhya pradesh", "west bengal", "odisha", "punjab", "haryana",
        "bihar", "jharkhand", "assam", "chhattisgarh", "uttarakhand",
        "himachal pradesh", "delhi", "jammu and kashmir",
    )
    has_state = any(state in parts[-1].casefold() for state in state_names)
    if has_state:
        city_parts = parts[-3:] if len(parts) >= 4 else parts[-2:]
    elif len(parts) >= 4:
        city_parts = parts[-2:]
    elif len(parts) == 3:
        city_parts = parts[-1:]
    else:
        city_parts = parts

    destination = ", ".join(city_parts)
    if "india" not in destination.casefold():
        destination = f"{destination}, India"
    return destination

class DeliveryQuoteError(Exception):
    """Raised when a trustworthy Google road-distance quote cannot be obtained."""


def get_google_road_distance_km(destination_address):
    api_key = getattr(settings, "GOOGLE_MAPS_API_KEY", "")
    origin_address = getattr(settings, "DELIVERY_SHOP_ADDRESS", "")
    if not api_key:
        raise DeliveryQuoteError("Google Maps is not configured. Please contact the shop.")
    if not origin_address:
        raise DeliveryQuoteError("The shop delivery origin is not configured.")

    destination_city = city_level_destination(destination_address)
    normalized = " ".join(destination_city.casefold().split())
    cache_key = "delivery-route-km:" + hashlib.sha256(
        f"{origin_address.casefold()}|{normalized}".encode("utf-8")
    ).hexdigest()
    cached_distance = cache.get(cache_key)
    if cached_distance is not None:
        return Decimal(str(cached_distance)).quantize(Decimal("0.01"))

    payload = {
        "origin": {"address": origin_address},
        "destination": {"address": destination_city},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_UNAWARE",
        "regionCode": "IN",
        "languageCode": "en-IN",
        "units": "METRIC",
    }
    try:
        reserve_request('google_maps', 'compute_routes', essential=False)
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
        record_result('google_maps', 'compute_routes', True)
    except ServicePaused as exc:
        raise DeliveryQuoteError("Delivery distance service is temporarily paused. Please contact the shop.") from exc
    except (requests.RequestException, ValueError) as exc:
        record_result('google_maps', 'compute_routes', False, str(exc)[:255])
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        response_text = getattr(getattr(exc, "response", None), "text", "")
        logger.warning("Google Routes API request failed (status=%s): %s %s", status_code, exc, response_text[:500])
        if status_code in (400, 403):
            raise DeliveryQuoteError("Google Maps could not calculate this city route. Check that Routes API and billing are enabled for the configured API key.") from exc
        raise DeliveryQuoteError("The delivery-distance service is temporarily unavailable. Please try again or contact the shop.") from exc

    routes = data.get("routes") or []
    if not routes or not isinstance(routes[0].get("distanceMeters"), (int, float)):
        logger.warning("Google Routes API returned no usable route: %s", data.get("error", data))
        raise DeliveryQuoteError("We couldn't find a drivable route to this address. Please check the address.")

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
            "message": "This address is beyond the standard delivery area. The shop will confirm delivery availability and charges.",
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
            "message": "Your address needs a delivery-fee confirmation from the shop before dispatch.",
        }

    return {
        "distance_km": distance_km,
        "delivery_charge": slab.delivery_charge.quantize(Decimal("0.01")),
        "status": "quoted",
        "review_note": "",
        "message": "Delivery charge calculated from Google Maps road distance.",
    }
