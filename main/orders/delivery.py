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


class DeliveryLocationNotFound(DeliveryQuoteError):
    """Raised when Nominatim has no match for the customer's destination."""


def city_level_destination(destination_address):
    """Normalize a full address to its locality/city and district for geocoding."""
    import re
    district_names = {
        "ramanathapuram", "madurai", "sivaganga", "pudukkottai", "virudhunagar",
        "chennai", "coimbatore", "tiruchirappalli", "tirunelveli", "thoothukudi",
        "thanjavur", "dindigul", "theni", "salem", "erode", "vellore",
        "kanchipuram", "cuddalore", "tiruppur", "karur", "nagapattinam",
        "kanniyakumari", "krishnagiri", "dharmapuri", "namakkal", "tenkasi",
    }
    parts = []
    for raw in str(destination_address or "").split(","):
        part = re.sub(r"\b\d{6}\b", "", raw).strip(" -#")
        normalized = " ".join(part.casefold().split())
        if normalized and normalized not in {"india", "tamil nadu", "tn"}:
            parts.append(part)
    if not parts:
        raise DeliveryQuoteError("Enter a complete delivery city or locality.")
    normalized = [" ".join(part.casefold().split()) for part in parts]
    district_index = next((index for index in range(len(normalized) - 1, -1, -1) if normalized[index] in district_names), None)
    if district_index is not None and district_index > 0:
        locality = parts[district_index - 1]
        if re.search(r"\d|\b(road|rd|street|st|lane|door|flat|house|plot)\b", locality, re.I):
            selected = [parts[district_index]]
        else:
            selected = [locality, parts[district_index]]
    elif district_index == 0:
        selected = [parts[0]]
    else:
        selected = [parts[-1]]
    return ", ".join(selected + ["Tamil Nadu", "India"])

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
        raise DeliveryLocationNotFound("We couldn't find this delivery city.")
    try:
        coordinates = (float(results[0]["lon"]), float(results[0]["lat"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise DeliveryQuoteError("The map service returned an invalid location.") from exc
    cache.set(key, coordinates, GEOCODE_CACHE_SECONDS)
    return coordinates


def get_osrm_road_distance_km(destination_address):
    city = city_level_destination(destination_address)
    route_key = "osrm-route:" + hashlib.sha256(
        (SHOP_ADDRESS.casefold() + "|" + city.casefold()).encode("utf-8")
    ).hexdigest()
    cached = cache.get(route_key)
    if cached is not None:
        return Decimal(str(cached)).quantize(Decimal("0.01"))

    # The shop origin must resolve correctly. If the customer's destination
    # cannot be resolved (including a geocoder lookup failure), let the caller
    # apply the configured minimum delivery slab instead of blocking checkout.
    origin = _geocode(SHOP_ADDRESS)
    try:
        destination = _geocode(city)
    except DeliveryQuoteError as exc:
        raise DeliveryLocationNotFound(
            "Customer delivery city could not be resolved."
        ) from exc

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
    config, _ = DeliveryPricingConfig.objects.get_or_create(pk=1)
    try:
        distance_km = get_osrm_road_distance_km(destination_address)
    except DeliveryLocationNotFound:
        minimum_slab = DeliveryRateSlab.objects.order_by(
            "delivery_charge", "min_distance_km"
        ).first()
        if minimum_slab is None:
            raise DeliveryQuoteError(
                "Delivery pricing is not configured. Please contact the shop."
            )
        minimum_charge = minimum_slab.delivery_charge.quantize(Decimal("0.01"))
        logger.info(
            "Destination could not be geocoded; applying minimum delivery charge %s",
            minimum_charge,
        )
        return {
            "distance_km": None,
            "delivery_charge": minimum_charge,
            "status": "quoted",
            "review_note": "",
            "message": (
                "We couldn't identify this delivery city on the map. "
                "The minimum delivery charge has been applied."
            ),
        }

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
