"""OpenStreetMap/Nominatim geocoding and OSRM road-distance quotes."""
import hashlib
import logging
from decimal import Decimal, ROUND_CEILING

import requests
from django.conf import settings
from django.core.cache import cache

from .models import DeliveryPricingConfig, DeliveryRateSlab

logger = logging.getLogger(__name__)
ROUTE_CACHE_SECONDS = 60 * 60 * 24 * 7
GEOCODE_CACHE_SECONDS = 60 * 60 * 24 * 30
SHOP_ADDRESS = (
    "Lakshmi Broliers, Railway Station Road, Uchipuli, Ramanathapuram, "
    "Tamil Nadu 623534, India"
)


class DeliveryQuoteError(Exception):
    """Raised when a reliable OpenStreetMap road-distance quote is unavailable."""


def city_level_destination(destination_address):
    """Use the locality/city for pricing, not the street-level delivery text."""
    parts = [part.strip() for part in str(destination_address or "").split(",") if part.strip()]
    if not parts:
        raise DeliveryQuoteError("Enter a complete delivery city or locality.")
    # Preserve the most specific locality supplied; the final district/state
    # components help Nominatim disambiguate places with similar names.
    return ", ".join(parts[-4:] + ["Tamil Nadu", "India"])


def _geocode(address):
    normalized = " ".join(address.casefold().split())
    key = "osm-geocode:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    cached = cache.get(key)
    if cached:
        return cached

    base = getattr(settings, "NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org").rstrip("/")
    headers = {
        "User-Agent": getattr(
            settings, "OSM_USER_AGENT",
            "AramCuts/1.0 (Lakshmi Broilers delivery distance service)",
        ),
        "Accept-Language": "en-IN,en",
    }
    try:
        response = requests.get(
            base + "/search",
            params={"q": address, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
            headers=headers,
            timeout=(3.05, 12),
        )
        response.raise_for_status()
        results = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("OpenStreetMap geocoding failed: %s", exc)
        raise DeliveryQuoteError("We couldn't locate this delivery city. Please check the address and try again.") from exc

    if not results:
        raise DeliveryQuoteError("We couldn't find this delivery city. Please check the locality or PIN code.")
    try:
        coordinates = (float(results[0]["lon"]), float(results[0]["lat"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise DeliveryQuoteError("The map service returned an invalid location.") from exc
    cache.set(key, coordinates, GEOCODE_CACHE_SECONDS)
    return coordinates


def get_osrm_road_distance_km(destination_address):
    city = city_level_destination(destination_address)
    origin = _geocode(SHOP_ADDRESS)
    destination = _geocode(city)
    route_key = "osrm-route:" + hashlib.sha256(
        repr((origin, destination)).encode("utf-8")
    ).hexdigest()
    cached = cache.get(route_key)
    if cached is not None:
        return Decimal(str(cached)).quantize(Decimal("0.01"))

    base = getattr(settings, "OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
    coordinates = "{},{};{},{}".format(origin[0], origin[1], destination[0], destination[1])
    try:
        response = requests.get(
            f"{base}/route/v1/driving/{coordinates}",
            params={"overview": "false", "alternatives": "false", "steps": "false"},
            headers={"User-Agent": getattr(settings, "OSM_USER_AGENT", "AramCuts/1.0")},
            timeout=(3.05, 15),
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("OSRM routing failed: %s", exc)
        raise DeliveryQuoteError("Road-distance service is temporarily unavailable. Please try again shortly.") from exc

    routes = payload.get("routes") or []
    if payload.get("code") != "Ok" or not routes:
        raise DeliveryQuoteError("No drivable road route was found for this delivery city.")
    distance_meters = routes[0].get("distance")
    if not isinstance(distance_meters, (int, float)) or distance_meters <= 0:
        raise DeliveryQuoteError("The routing service returned an invalid road distance.")

    distance_km = (Decimal(str(distance_meters)) / Decimal("1000")).quantize(
        Decimal("0.01"), rounding=ROUND_CEILING
    )
    cache.set(route_key, str(distance_km), ROUTE_CACHE_SECONDS)
    return distance_km


def calculate_delivery_quote(destination_address, order_subtotal):
    distance_km = get_osrm_road_distance_km(destination_address)
    config, _ = DeliveryPricingConfig.objects.get_or_create(pk=1)

    if distance_km > config.manual_review_distance_km:
        return {
            "distance_km": distance_km, "delivery_charge": None,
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
            "distance_km": distance_km, "delivery_charge": Decimal("0.00"),
            "status": "quoted", "review_note": "", "message": "Free delivery applied.",
        }

    slab = None
    for candidate in DeliveryRateSlab.objects.all():
        lower = distance_km >= candidate.min_distance_km if candidate.min_distance_km == 0 else distance_km > candidate.min_distance_km
        if lower and distance_km <= candidate.max_distance_km:
            slab = candidate
            break
    if slab is None:
        return {
            "distance_km": distance_km, "delivery_charge": None,
            "status": "manual_review",
            "review_note": "No automatic delivery rate is configured for this distance; shop confirmation is required.",
            "message": "Your delivery locality needs a delivery-fee confirmation from the shop.",
        }
    return {
        "distance_km": distance_km,
        "delivery_charge": slab.delivery_charge.quantize(Decimal("0.01")),
        "status": "quoted", "review_note": "",
        "message": "Delivery charge calculated using OpenStreetMap road distance from Uchipuli.",
    }
