"""Browser checks for phone-number-only customer registration and sign-in."""
import os
from playwright.sync_api import sync_playwright, expect

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        signup_response = page.goto(BASE_URL + "/signup/")
        assert signup_response and signup_response.status == 200
        expect(page.get_by_label("Mobile number *")).to_be_visible()
        expect(page.locator('input[name="username"]')).to_have_count(0)
        expect(page.get_by_text("OTP verification is not required.")).to_be_visible()

        login_response = page.goto(BASE_URL + "/login/")
        assert login_response and login_response.status == 200
        expect(page.get_by_label("Mobile number")).to_be_visible()
        expect(page.locator('input[name="username"]')).to_have_count(0)
        expect(page.locator('input[name="password"]')).to_be_visible()

        assert not errors, "Browser JavaScript errors: " + "; ".join(errors)
        browser.close()


if __name__ == "__main__":
    main()
