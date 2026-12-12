"""End-to-end browser coverage for phone-number-only customer authentication."""
import os
from playwright.sync_api import sync_playwright, expect

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
TEST_MOBILE = "9876543210"
TEST_PASSWORD = "AramCuts-E2E-Password-2026!"


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        signup_context = browser.new_context()
        signup_page = signup_context.new_page()
        errors = []
        signup_page.on("pageerror", lambda error: errors.append(str(error)))

        signup_response = signup_page.goto(BASE_URL + "/signup/")
        assert signup_response and signup_response.status == 200
        expect(signup_page.locator('input[name="mobile"]')).to_be_visible()
        expect(signup_page.locator('input[name="username"]')).to_have_count(0)
        expect(signup_page.get_by_text("OTP verification is not required.")).to_be_visible()

        signup_page.locator('input[name="mobile"]').fill(TEST_MOBILE)
        signup_page.locator('input[name="first_name"]').fill("AramCuts Browser Test")
        signup_page.locator('input[name="password1"]').fill(TEST_PASSWORD)
        signup_page.locator('input[name="password2"]').fill(TEST_PASSWORD)
        signup_page.get_by_role("button", name="Create Account").click()
        signup_page.wait_for_url(BASE_URL + "/", timeout=10000)

        account_response = signup_page.goto(BASE_URL + "/account/")
        assert account_response and account_response.status == 200
        expect(signup_page.get_by_text("Your customer ID")).to_be_visible()
        expect(signup_page.locator('form').first.locator('input[name="mobile"]')).to_have_value(TEST_MOBILE)
        expect(signup_page.locator('input[name="username"]')).to_have_count(0)

        # A separate browser context proves password login works independently
        # of the session created by signup.
        login_context = browser.new_context()
        login_page = login_context.new_page()
        login_page.on("pageerror", lambda error: errors.append(str(error)))
        login_response = login_page.goto(BASE_URL + "/login/")
        assert login_response and login_response.status == 200
        expect(login_page.locator('input[name="mobile"]')).to_be_visible()
        expect(login_page.locator('input[name="username"]')).to_have_count(0)
        expect(login_page.locator('input[name="password"]')).to_be_visible()

        login_page.locator('input[name="mobile"]').fill(TEST_MOBILE)
        login_page.locator('input[name="password"]').fill(TEST_PASSWORD)
        login_page.get_by_role("button", name="Sign In").click()
        login_page.wait_for_url(BASE_URL + "/", timeout=10000)
        login_account = login_page.goto(BASE_URL + "/account/")
        assert login_account and login_account.status == 200
        expect(login_page.get_by_text("Your customer ID")).to_be_visible()

        assert not errors, "Browser JavaScript errors: " + "; ".join(errors)
        browser.close()


if __name__ == "__main__":
    main()
