"""Authenticated customer checkout browser regression."""
import os
from playwright.sync_api import sync_playwright, expect

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(BASE_URL + "/signup/")
        page.locator('input[name="mobile"]').fill("9876543211")
        page.locator('input[name="first_name"]').fill("Browser Customer")
        page.locator('input[name="password1"]').fill("AramCuts-E2E-Password-2026!")
        page.locator('input[name="password2"]').fill("AramCuts-E2E-Password-2026!")
        page.get_by_role("button", name="Create Account").click()
        page.wait_for_url(BASE_URL + "/")
        page.goto(BASE_URL + "/orders/checkout/98765/1.000/")
        expect(page.locator("#checkoutForm")).to_be_visible()
        page.locator("#id_name").fill("Browser Customer")
        page.locator("#id_mobile").fill("9876543211")
        page.locator("#addr_house").fill("12/4")
        page.locator("#addr_street").fill("Test Street")
        page.locator("#addr_city").fill("Uchipuli")
        page.locator("#addr_pincode").fill("623534")
        page.locator("#placeOrderBtn").click()
        page.wait_for_url("**/orders/confirmation/**", timeout=20000)
        expect(page.get_by_text("Order Placed Successfully")).to_be_visible()
        cart_response = page.goto(BASE_URL + "/orders/cart/data/")
        assert cart_response and cart_response.status == 200
        assert cart_response.json()["items"] == []
        browser.close()

if __name__ == "__main__":
    main()
