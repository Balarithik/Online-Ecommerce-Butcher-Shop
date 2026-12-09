"""Browser regression tests for the public product page and checkout routing."""
import os
from playwright.sync_api import sync_playwright, expect

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
SHOP_ORIGIN = (
    "Lakshmi Broliers, Railway Station Road, Uchipuli, "
    "Ramanathapuram, Tamil Nadu 623534, India"
)


def test_google_routes_live(playwright):
    """Exercise the real Google Routes API through Playwright's API client.

    The test is opt-in so CI never requires or exposes a production API key.
    Configure the GOOGLE_MAPS_API_KEY GitHub Actions secret to enable it.
    """
    if not GOOGLE_MAPS_API_KEY:
        print("SKIP: GOOGLE_MAPS_API_KEY secret is not configured; live Google Routes test not run.")
        return

    api = playwright.request.new_context(timeout=20000)
    response = api.post(
        "https://routes.googleapis.com/directions/v2:computeRoutes",
        data={
            "origin": {"address": SHOP_ORIGIN},
            "destination": {"address": "Ramanathapuram, Tamil Nadu, India"},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_UNAWARE",
            "regionCode": "IN",
            "languageCode": "en-IN",
            "units": "METRIC",
        },
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": GOOGLE_MAPS_API_KEY,
            "X-Goog-FieldMask": "routes.distanceMeters",
        },
    )
    try:
        assert response.status == 200, (
            f"Google Routes API returned HTTP {response.status}; "
            "check Routes API enablement, billing, key restrictions and quota."
        )
        payload = response.json()
        routes = payload.get("routes") or []
        assert routes, f"Google Routes API returned no driving route: {payload.get('error', 'empty routes')}"
        distance_meters = routes[0].get("distanceMeters")
        assert isinstance(distance_meters, (int, float)) and distance_meters > 0, (
            "Google Routes API response did not contain a valid driving distance."
        )
        print(
            "PASS: Google Routes API returned Uchipuli → Ramanathapuram "
            f"driving distance: {distance_meters / 1000:.2f} km."
        )
    finally:
        api.dispose()



def main():
    with sync_playwright() as playwright:
        test_google_routes_live(playwright)
        browser = playwright.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        home_response = page.goto(BASE_URL + "/")
        assert home_response and home_response.status == 200, "Home page did not load"
        expect(page.get_by_role("region", name="Currently in Testing")).to_have_count(0)
        home_text = " ".join(page.locator("body").inner_text().split())
        assert "Railway station road, Uchipuli" in home_text
        assert "Ramanathapuram 623534" in home_text
        assert page.locator("[class*='animate-pulse'], [class*='animate-ping'], [class*='animate-bounce'], [class*='animate-spin']").count() == 0, "Flicker animation classes remain on the home page"
        expect(page.get_by_text("Share feedback")).to_have_count(0)
        expect(page.locator("#feedback-message")).to_have_count(0)

        response = page.goto(f"{BASE_URL}/products/selected_product/98765/")
        assert response and response.status == 200, "Product detail page did not load"

        quantity = page.locator("#qty")
        expect(quantity).to_have_value("1")

        page.locator("#qty-increase").click()
        expect(quantity).to_have_value("1.250")

        page.locator("#qty-decrease").click()
        expect(quantity).to_have_value("1.000")

        quantity.fill("0.250")
        page.locator("#qty-decrease").click()
        expect(quantity).to_have_value("0.250")

        quantity.fill("100")
        page.locator("#qty-increase").click()
        expect(quantity).to_have_value("100.000")

        quantity.fill("1.500")
        page.get_by_role("button", name="Buy Now").click()
        page.wait_for_url("**/login/**", timeout=10000) if "/login/" in page.url else page.wait_for_timeout(500)
        assert "/products/Checkout/98765/1.500/" in page.url or "next=" in page.url, (
            f"Buy Now did not preserve selected product/quantity: {page.url}"
        )

        assert not errors, "Browser JavaScript errors: " + "; ".join(errors)
        browser.close()


if __name__ == "__main__":
    main()
