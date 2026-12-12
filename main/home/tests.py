import re

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from orders.models import Order
from store.models import Products
from .models import CustomerAddress, CustomerProfile, CustomerFeedback


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CustomerAuthenticationTests(TestCase):
    def test_health_check_reports_main_application_is_alive(self):
        response = self.client.get(reverse('health_check'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})
        self.assertEqual(response['Access-Control-Allow-Origin'], '*')
        self.assertIn('no-store', response['Cache-Control'])

    def test_health_check_only_accepts_get_requests(self):
        response = self.client.post(reverse('health_check'))

        self.assertEqual(response.status_code, 405)

    def test_customer_can_sign_up_and_is_logged_in(self):
        response = self.client.post(reverse('customer_signup'), {
            'username': 'customer', 'password1': 'A-strong-password123',
            'password2': 'A-strong-password123',
        })
        self.assertRedirects(response, reverse('home'))
        self.assertTrue(User.objects.filter(username='customer').exists())
        self.assertEqual(str(self.client.get(reverse('home')).wsgi_request.user), 'customer')

    def test_every_new_customer_gets_a_unique_id_and_dashboard_displays_it(self):
        first = User.objects.create_user('customer-one', password='A-strong-password123')
        second = User.objects.create_user('customer-two', password='A-strong-password123')

        first_id = first.customer_profile.customer_id
        second_id = second.customer_profile.customer_id
        self.assertRegex(first_id, r'^LBC-[A-F0-9]{12}
        csrf_client = Client(enforce_csrf_checks=True)
        signup_page = csrf_client.get(
            reverse('customer_signup'),
            {'next': '/products/Checkout/1/1.000/'},
        )
        response_html = signup_page.content.decode()
        csrf_match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', response_html)

        self.assertEqual(signup_page.status_code, 200)
        self.assertIsNotNone(csrf_match)
        self.assertIn('csrftoken', csrf_client.cookies)
        self.assertIn('no-store', signup_page['Cache-Control'])

        rejected = csrf_client.post(reverse('customer_signup'), {
            'username': 'csrf-customer',
            'password1': 'A-strong-password123',
            'password2': 'A-strong-password123',
            'next': '/products/Checkout/1/1.000/',
        })
        self.assertEqual(rejected.status_code, 403)

        response = csrf_client.post(reverse('customer_signup'), {
            'csrfmiddlewaretoken': csrf_match.group(1),
            'username': 'csrf-customer',
            'password1': 'A-strong-password123',
            'password2': 'A-strong-password123',
            'next': '/products/Checkout/1/1.000/',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username='csrf-customer').exists())

    def test_customer_can_log_in(self):
        User.objects.create_user('customer', password='A-strong-password123')
        response = self.client.post(reverse('customer_login'), {
            'username': 'customer', 'password': 'A-strong-password123',
        })
        self.assertRedirects(response, reverse('home'))

    def test_customer_login_sets_csrf_cookie_and_rejects_missing_token(self):
        User.objects.create_user('customer', password='A-strong-password123')
        csrf_client = Client(enforce_csrf_checks=True)
        login_page = csrf_client.get(reverse('customer_login'))
        self.assertIn('csrftoken', csrf_client.cookies)
        self.assertIn('no-store', login_page['Cache-Control'])

        rejected = csrf_client.post(reverse('customer_login'), {
            'username': 'customer',
            'password': 'A-strong-password123',
        })
        self.assertEqual(rejected.status_code, 403)

    @override_settings(WHATSAPP_NUMBER='919876543210')
    def test_whatsapp_link_uses_the_environment_backed_setting(self):
        response = self.client.get(reverse('home'))

        self.assertContains(
            response,
            'https://wa.me/919876543210?text=Hi%20Lakshmi%20Broliers,%20I%20would%20like%20to%20place%20an%20order',
        )

    def test_account_dashboard_requires_login(self):
        response = self.client.get(reverse('customer_account'))

        self.assertRedirects(
            response,
            f"{reverse('customer_login')}?next={reverse('customer_account')}",
        )

    def test_account_dashboard_uses_themed_confirmation_modal(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)

        response = self.client.get(reverse('customer_account'))

        self.assertContains(response, 'id="confirmation-modal"')
        self.assertContains(response, 'Delete your account?')
        self.assertNotContains(response, 'return confirm(')

    def test_customer_can_update_profile_and_manage_saved_addresses(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)

        response = self.client.post(reverse('customer_account'), {
            'action': 'update_profile',
            'username': 'asha-kumar',
            'first_name': 'Asha',
            'last_name': 'Kumar',
            'email': 'asha@example.com',
            'mobile': '9876543210',
        })
        self.assertRedirects(response, reverse('customer_account'))
        user.refresh_from_db()
        self.assertEqual(user.username, 'asha-kumar')
        self.assertEqual(user.get_full_name(), 'Asha Kumar')
        self.assertEqual(user.email, 'asha@example.com')
        self.assertEqual(user.customer_profile.mobile, '9876543210')

        response = self.client.post(reverse('customer_account'), {
            'action': 'save_address',
            'label': 'Home',
            'recipient_name': 'Asha Kumar',
            'mobile': '9876543210',
            'village_city': 'Uchipuli',
            'address': '12/4, Main Road, Near Bus stand, Uchipuli, PIN: 623534',
        })
        self.assertRedirects(response, reverse('customer_account'))
        address = CustomerAddress.objects.get(user=user)
        self.assertTrue(address.is_default)
        self.assertEqual(address.formatted_address, '12/4, Main Road, Near Bus stand, Uchipuli, PIN: 623534')
        self.assertEqual(self.client.get(reverse('customer_account')).status_code, 200)

        second_response = self.client.post(reverse('customer_account'), {
            'action': 'save_address',
            'label': 'Work',
            'recipient_name': 'Asha Kumar',
            'mobile': '9876543210',
            'village_city': 'Uchipuli',
            'address': 'Office, Main Road, Uchipuli',
        })
        self.assertRedirects(second_response, reverse('customer_account'))
        work_address = CustomerAddress.objects.get(user=user, label='Work')
        self.client.post(reverse('customer_account'), {
            'action': 'set_default',
            'address_id': work_address.pk,
        })
        address.refresh_from_db()
        work_address.refresh_from_db()
        self.assertFalse(address.is_default)
        self.assertTrue(work_address.is_default)

        self.client.post(reverse('customer_account'), {
            'action': 'delete_address',
            'address_id': work_address.pk,
        })
        address.refresh_from_db()
        self.assertTrue(address.is_default)

    def test_customer_cannot_edit_another_users_address(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        other_user = User.objects.create_user('other', password='A-strong-password123')
        address = CustomerAddress.objects.create(
            user=other_user,
            recipient_name='Other customer',
            mobile='9876543210',
            address='1, Main Road, Uchipuli',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('customer_account'), {'edit_address': address.pk})

        self.assertEqual(response.status_code, 404)

    def test_customer_can_delete_account_without_deleting_order_history(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)
        CustomerProfile.objects.create(user=user, mobile='9876543210')
        CustomerAddress.objects.create(
            user=user,
            recipient_name='Customer',
            mobile='9876543210',
            address='1, Main Road, Uchipuli',
            is_default=True,
        )
        order = Order.objects.create(
            user=user,
            product_name='Test product',
            name='Customer',
            mobile='9876543210',
            price='100.00',
            location='1, Main Road, Uchipuli',
        )

        response = self.client.post(reverse('delete_customer_account'))

        self.assertRedirects(response, reverse('home'))
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(CustomerAddress.objects.filter(user_id=user.pk).exists())
        order.refresh_from_db()
        self.assertIsNone(order.user_id)
        self.assertEqual(order.name, 'Deleted customer')
        self.assertIsNone(order.mobile)
        self.assertEqual(order.location, '')


class HomeProductNavigationTests(TestCase):
    def test_home_buy_now_opens_the_selected_product_page(self):
        product = Products.objects.create(
            name='Fresh Chicken',
            price=200,
            description='Cut fresh to order',
            image1='products_images/test.png',
        )
        response = self.client.get(reverse('home'))
        target = reverse('selected_product', kwargs={'product_id': product.id})
        page_html = response.content.decode()
        buy_now_position = page_html.index('Buy Now')
        buy_now_link_start = page_html.rfind('<a', 0, buy_now_position)
        buy_now_link_end = page_html.find('</a>', buy_now_position)

        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(buy_now_link_start, 0)
        self.assertGreater(buy_now_link_end, buy_now_link_start)
        self.assertIn(f'href="{target}"', page_html[buy_now_link_start:buy_now_link_end])



class CustomerFeedbackTests(TestCase):
    def test_about_page_displays_customer_feedback_form(self):
        response = self.client.get(reverse("aboutus"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="about-feedback"')
        self.assertContains(response, 'action="/feedback/"')
        self.assertContains(response, "Help us serve you better")

    def test_order_confirmation_displays_ordering_feedback_form(self):
        user = User.objects.create_user("order-feedback-customer", password="Strong-password-123!")
        order = Order.objects.create(
            user=user,
            product_name="Fresh Chicken",
            product_id=1,
            name="Order Feedback Customer",
            mobile="9876543210",
            location="12 Main Road, Uchipuli",
            quantity="1",
            price="240.00",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("order_confirmation", args=[order.order_id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Order Confirmed - Lakshmi Broliers")
        self.assertContains(response, "We have received your order and our team will begin preparing it shortly.")
        self.assertNotContains(response, f"Order Confirmed #{order.order_id}")
        self.assertNotContains(response, f"Order %23{order.order_id}")
        self.assertContains(response, 'id="order-feedback"')
        self.assertContains(response, "How was your ordering experience?")
        self.assertContains(response, 'name="category"')
        self.assertContains(response, 'name="rating"')

    def test_feedback_submission_returns_to_order_confirmation(self):
        user = User.objects.create_user("feedback-return-customer", password="Strong-password-123!")
        order = Order.objects.create(
            user=user,
            product_name="Fresh Chicken",
            product_id=1,
            name="Feedback Return Customer",
            mobile="9876543210",
            location="12 Main Road, Uchipuli",
            quantity="1",
            price="240.00",
        )
        self.client.force_login(user)
        target = reverse("order_confirmation", args=[order.order_id])

        response = self.client.post(reverse("submit_feedback"), {
            "category": "ordering",
            "rating": "5",
            "message": "The ordering process was simple.",
            "next": target,
        })

        self.assertRedirects(response, target)
        feedback = CustomerFeedback.objects.get()
        self.assertEqual(feedback.user, user)
        self.assertEqual(feedback.category, "ordering")

    def test_anonymous_customer_can_submit_feedback(self):
        response = self.client.post(reverse("submit_feedback"), {
            "category": "ordering",
            "rating": "5",
            "message": "Checkout was clear and easy to use.",
            "contact_email": "tester@example.com",
            "next": "/",
        })
        self.assertRedirects(response, reverse("home"))
        feedback = CustomerFeedback.objects.get()
        self.assertEqual(feedback.category, "ordering")
        self.assertEqual(feedback.rating, 5)
        self.assertEqual(feedback.contact_email, "tester@example.com")
        self.assertIsNone(feedback.user_id)

    def test_signed_in_feedback_is_linked_to_customer(self):
        user = User.objects.create_user("feedback-customer", password="Strong-password-123!")
        self.client.force_login(user)
        self.client.post(reverse("submit_feedback"), {
            "category": "delivery",
            "rating": "4",
            "message": "Delivery updates were helpful.",
        })
        self.assertEqual(CustomerFeedback.objects.get().user, user)

    def test_feedback_honeypot_discards_automated_submission(self):
        response = self.client.post(reverse("submit_feedback"), {
            "website": "https://spam.example",
            "category": "website",
            "rating": "5",
            "message": "Spam",
        })
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(CustomerFeedback.objects.exists())

    def test_feedback_rejects_invalid_rating_and_empty_message(self):
        response = self.client.post(reverse("submit_feedback"), {
            "category": "website",
            "rating": "9",
            "message": "",
        })
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(CustomerFeedback.objects.exists())

    def test_testing_banner_is_removed_from_public_pages(self):
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "Currently in Testing")
        self.assertNotContains(response, "Testing Model")
        self.assertNotContains(response, "Share feedback")
        self.assertNotContains(response, reverse("submit_feedback"))

    def test_shop_address_is_consistent_and_public_pages_have_no_flicker_classes(self):
        home = self.client.get(reverse("home"))
        self.assertContains(home, "Lakshmi Broliers")
        self.assertContains(home, "Railway station road, Uchipuli,")
        self.assertContains(home, "Ramanathapuram 623534")
        # Animation utility classes may remain in markup, but the shared base
        # template must neutralize them so no page renders flickering/pulsing UI.
        for animation_class in ("animate-pulse", "animate-ping", "animate-bounce", "animate-spin"):
            self.assertContains(home, f".{animation_class}")
        self.assertContains(home, "animation: none !important")

        about = self.client.get(reverse("aboutus"))
        self.assertContains(about, "Lakshmi Broliers, Railway station road, Uchipuli, Ramanathapuram 623534")
        self.assertContains(about, "Lakshmi%20Broliers,%20Railway%20station%20road")
)
        self.assertRegex(second_id, r'^LBC-[A-F0-9]{12}
        csrf_client = Client(enforce_csrf_checks=True)
        signup_page = csrf_client.get(
            reverse('customer_signup'),
            {'next': '/products/Checkout/1/1.000/'},
        )
        response_html = signup_page.content.decode()
        csrf_match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', response_html)

        self.assertEqual(signup_page.status_code, 200)
        self.assertIsNotNone(csrf_match)
        self.assertIn('csrftoken', csrf_client.cookies)
        self.assertIn('no-store', signup_page['Cache-Control'])

        rejected = csrf_client.post(reverse('customer_signup'), {
            'username': 'csrf-customer',
            'password1': 'A-strong-password123',
            'password2': 'A-strong-password123',
            'next': '/products/Checkout/1/1.000/',
        })
        self.assertEqual(rejected.status_code, 403)

        response = csrf_client.post(reverse('customer_signup'), {
            'csrfmiddlewaretoken': csrf_match.group(1),
            'username': 'csrf-customer',
            'password1': 'A-strong-password123',
            'password2': 'A-strong-password123',
            'next': '/products/Checkout/1/1.000/',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username='csrf-customer').exists())

    def test_customer_can_log_in(self):
        User.objects.create_user('customer', password='A-strong-password123')
        response = self.client.post(reverse('customer_login'), {
            'username': 'customer', 'password': 'A-strong-password123',
        })
        self.assertRedirects(response, reverse('home'))

    def test_customer_login_sets_csrf_cookie_and_rejects_missing_token(self):
        User.objects.create_user('customer', password='A-strong-password123')
        csrf_client = Client(enforce_csrf_checks=True)
        login_page = csrf_client.get(reverse('customer_login'))
        self.assertIn('csrftoken', csrf_client.cookies)
        self.assertIn('no-store', login_page['Cache-Control'])

        rejected = csrf_client.post(reverse('customer_login'), {
            'username': 'customer',
            'password': 'A-strong-password123',
        })
        self.assertEqual(rejected.status_code, 403)

    @override_settings(WHATSAPP_NUMBER='919876543210')
    def test_whatsapp_link_uses_the_environment_backed_setting(self):
        response = self.client.get(reverse('home'))

        self.assertContains(
            response,
            'https://wa.me/919876543210?text=Hi%20Lakshmi%20Broliers,%20I%20would%20like%20to%20place%20an%20order',
        )

    def test_account_dashboard_requires_login(self):
        response = self.client.get(reverse('customer_account'))

        self.assertRedirects(
            response,
            f"{reverse('customer_login')}?next={reverse('customer_account')}",
        )

    def test_account_dashboard_uses_themed_confirmation_modal(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)

        response = self.client.get(reverse('customer_account'))

        self.assertContains(response, 'id="confirmation-modal"')
        self.assertContains(response, 'Delete your account?')
        self.assertNotContains(response, 'return confirm(')

    def test_customer_can_update_profile_and_manage_saved_addresses(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)

        response = self.client.post(reverse('customer_account'), {
            'action': 'update_profile',
            'username': 'asha-kumar',
            'first_name': 'Asha',
            'last_name': 'Kumar',
            'email': 'asha@example.com',
            'mobile': '9876543210',
        })
        self.assertRedirects(response, reverse('customer_account'))
        user.refresh_from_db()
        self.assertEqual(user.username, 'asha-kumar')
        self.assertEqual(user.get_full_name(), 'Asha Kumar')
        self.assertEqual(user.email, 'asha@example.com')
        self.assertEqual(user.customer_profile.mobile, '9876543210')

        response = self.client.post(reverse('customer_account'), {
            'action': 'save_address',
            'label': 'Home',
            'recipient_name': 'Asha Kumar',
            'mobile': '9876543210',
            'village_city': 'Uchipuli',
            'address': '12/4, Main Road, Near Bus stand, Uchipuli, PIN: 623534',
        })
        self.assertRedirects(response, reverse('customer_account'))
        address = CustomerAddress.objects.get(user=user)
        self.assertTrue(address.is_default)
        self.assertEqual(address.formatted_address, '12/4, Main Road, Near Bus stand, Uchipuli, PIN: 623534')
        self.assertEqual(self.client.get(reverse('customer_account')).status_code, 200)

        second_response = self.client.post(reverse('customer_account'), {
            'action': 'save_address',
            'label': 'Work',
            'recipient_name': 'Asha Kumar',
            'mobile': '9876543210',
            'village_city': 'Uchipuli',
            'address': 'Office, Main Road, Uchipuli',
        })
        self.assertRedirects(second_response, reverse('customer_account'))
        work_address = CustomerAddress.objects.get(user=user, label='Work')
        self.client.post(reverse('customer_account'), {
            'action': 'set_default',
            'address_id': work_address.pk,
        })
        address.refresh_from_db()
        work_address.refresh_from_db()
        self.assertFalse(address.is_default)
        self.assertTrue(work_address.is_default)

        self.client.post(reverse('customer_account'), {
            'action': 'delete_address',
            'address_id': work_address.pk,
        })
        address.refresh_from_db()
        self.assertTrue(address.is_default)

    def test_customer_cannot_edit_another_users_address(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        other_user = User.objects.create_user('other', password='A-strong-password123')
        address = CustomerAddress.objects.create(
            user=other_user,
            recipient_name='Other customer',
            mobile='9876543210',
            address='1, Main Road, Uchipuli',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('customer_account'), {'edit_address': address.pk})

        self.assertEqual(response.status_code, 404)

    def test_customer_can_delete_account_without_deleting_order_history(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)
        CustomerProfile.objects.create(user=user, mobile='9876543210')
        CustomerAddress.objects.create(
            user=user,
            recipient_name='Customer',
            mobile='9876543210',
            address='1, Main Road, Uchipuli',
            is_default=True,
        )
        order = Order.objects.create(
            user=user,
            product_name='Test product',
            name='Customer',
            mobile='9876543210',
            price='100.00',
            location='1, Main Road, Uchipuli',
        )

        response = self.client.post(reverse('delete_customer_account'))

        self.assertRedirects(response, reverse('home'))
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(CustomerAddress.objects.filter(user_id=user.pk).exists())
        order.refresh_from_db()
        self.assertIsNone(order.user_id)
        self.assertEqual(order.name, 'Deleted customer')
        self.assertIsNone(order.mobile)
        self.assertEqual(order.location, '')


class HomeProductNavigationTests(TestCase):
    def test_home_buy_now_opens_the_selected_product_page(self):
        product = Products.objects.create(
            name='Fresh Chicken',
            price=200,
            description='Cut fresh to order',
            image1='products_images/test.png',
        )
        response = self.client.get(reverse('home'))
        target = reverse('selected_product', kwargs={'product_id': product.id})
        page_html = response.content.decode()
        buy_now_position = page_html.index('Buy Now')
        buy_now_link_start = page_html.rfind('<a', 0, buy_now_position)
        buy_now_link_end = page_html.find('</a>', buy_now_position)

        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(buy_now_link_start, 0)
        self.assertGreater(buy_now_link_end, buy_now_link_start)
        self.assertIn(f'href="{target}"', page_html[buy_now_link_start:buy_now_link_end])



class CustomerFeedbackTests(TestCase):
    def test_about_page_displays_customer_feedback_form(self):
        response = self.client.get(reverse("aboutus"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="about-feedback"')
        self.assertContains(response, 'action="/feedback/"')
        self.assertContains(response, "Help us serve you better")

    def test_order_confirmation_displays_ordering_feedback_form(self):
        user = User.objects.create_user("order-feedback-customer", password="Strong-password-123!")
        order = Order.objects.create(
            user=user,
            product_name="Fresh Chicken",
            product_id=1,
            name="Order Feedback Customer",
            mobile="9876543210",
            location="12 Main Road, Uchipuli",
            quantity="1",
            price="240.00",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("order_confirmation", args=[order.order_id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Order Confirmed - Lakshmi Broliers")
        self.assertContains(response, "We have received your order and our team will begin preparing it shortly.")
        self.assertNotContains(response, f"Order Confirmed #{order.order_id}")
        self.assertNotContains(response, f"Order %23{order.order_id}")
        self.assertContains(response, 'id="order-feedback"')
        self.assertContains(response, "How was your ordering experience?")
        self.assertContains(response, 'name="category"')
        self.assertContains(response, 'name="rating"')

    def test_feedback_submission_returns_to_order_confirmation(self):
        user = User.objects.create_user("feedback-return-customer", password="Strong-password-123!")
        order = Order.objects.create(
            user=user,
            product_name="Fresh Chicken",
            product_id=1,
            name="Feedback Return Customer",
            mobile="9876543210",
            location="12 Main Road, Uchipuli",
            quantity="1",
            price="240.00",
        )
        self.client.force_login(user)
        target = reverse("order_confirmation", args=[order.order_id])

        response = self.client.post(reverse("submit_feedback"), {
            "category": "ordering",
            "rating": "5",
            "message": "The ordering process was simple.",
            "next": target,
        })

        self.assertRedirects(response, target)
        feedback = CustomerFeedback.objects.get()
        self.assertEqual(feedback.user, user)
        self.assertEqual(feedback.category, "ordering")

    def test_anonymous_customer_can_submit_feedback(self):
        response = self.client.post(reverse("submit_feedback"), {
            "category": "ordering",
            "rating": "5",
            "message": "Checkout was clear and easy to use.",
            "contact_email": "tester@example.com",
            "next": "/",
        })
        self.assertRedirects(response, reverse("home"))
        feedback = CustomerFeedback.objects.get()
        self.assertEqual(feedback.category, "ordering")
        self.assertEqual(feedback.rating, 5)
        self.assertEqual(feedback.contact_email, "tester@example.com")
        self.assertIsNone(feedback.user_id)

    def test_signed_in_feedback_is_linked_to_customer(self):
        user = User.objects.create_user("feedback-customer", password="Strong-password-123!")
        self.client.force_login(user)
        self.client.post(reverse("submit_feedback"), {
            "category": "delivery",
            "rating": "4",
            "message": "Delivery updates were helpful.",
        })
        self.assertEqual(CustomerFeedback.objects.get().user, user)

    def test_feedback_honeypot_discards_automated_submission(self):
        response = self.client.post(reverse("submit_feedback"), {
            "website": "https://spam.example",
            "category": "website",
            "rating": "5",
            "message": "Spam",
        })
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(CustomerFeedback.objects.exists())

    def test_feedback_rejects_invalid_rating_and_empty_message(self):
        response = self.client.post(reverse("submit_feedback"), {
            "category": "website",
            "rating": "9",
            "message": "",
        })
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(CustomerFeedback.objects.exists())

    def test_testing_banner_is_removed_from_public_pages(self):
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "Currently in Testing")
        self.assertNotContains(response, "Testing Model")
        self.assertNotContains(response, "Share feedback")
        self.assertNotContains(response, reverse("submit_feedback"))

    def test_shop_address_is_consistent_and_public_pages_have_no_flicker_classes(self):
        home = self.client.get(reverse("home"))
        self.assertContains(home, "Lakshmi Broliers")
        self.assertContains(home, "Railway station road, Uchipuli,")
        self.assertContains(home, "Ramanathapuram 623534")
        # Animation utility classes may remain in markup, but the shared base
        # template must neutralize them so no page renders flickering/pulsing UI.
        for animation_class in ("animate-pulse", "animate-ping", "animate-bounce", "animate-spin"):
            self.assertContains(home, f".{animation_class}")
        self.assertContains(home, "animation: none !important")

        about = self.client.get(reverse("aboutus"))
        self.assertContains(about, "Lakshmi Broliers, Railway station road, Uchipuli, Ramanathapuram 623534")
        self.assertContains(about, "Lakshmi%20Broliers,%20Railway%20station%20road")
)
        self.assertNotEqual(first_id, second_id)

        self.client.force_login(first)
        response = self.client.get(reverse('customer_account'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Your customer ID')
        self.assertContains(response, first_id)

    def test_customer_signup_sets_csrf_cookie_and_accepts_matching_form_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        signup_page = csrf_client.get(
            reverse('customer_signup'),
            {'next': '/products/Checkout/1/1.000/'},
        )
        response_html = signup_page.content.decode()
        csrf_match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', response_html)

        self.assertEqual(signup_page.status_code, 200)
        self.assertIsNotNone(csrf_match)
        self.assertIn('csrftoken', csrf_client.cookies)
        self.assertIn('no-store', signup_page['Cache-Control'])

        rejected = csrf_client.post(reverse('customer_signup'), {
            'username': 'csrf-customer',
            'password1': 'A-strong-password123',
            'password2': 'A-strong-password123',
            'next': '/products/Checkout/1/1.000/',
        })
        self.assertEqual(rejected.status_code, 403)

        response = csrf_client.post(reverse('customer_signup'), {
            'csrfmiddlewaretoken': csrf_match.group(1),
            'username': 'csrf-customer',
            'password1': 'A-strong-password123',
            'password2': 'A-strong-password123',
            'next': '/products/Checkout/1/1.000/',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username='csrf-customer').exists())

    def test_customer_can_log_in(self):
        User.objects.create_user('customer', password='A-strong-password123')
        response = self.client.post(reverse('customer_login'), {
            'username': 'customer', 'password': 'A-strong-password123',
        })
        self.assertRedirects(response, reverse('home'))

    def test_customer_login_sets_csrf_cookie_and_rejects_missing_token(self):
        User.objects.create_user('customer', password='A-strong-password123')
        csrf_client = Client(enforce_csrf_checks=True)
        login_page = csrf_client.get(reverse('customer_login'))
        self.assertIn('csrftoken', csrf_client.cookies)
        self.assertIn('no-store', login_page['Cache-Control'])

        rejected = csrf_client.post(reverse('customer_login'), {
            'username': 'customer',
            'password': 'A-strong-password123',
        })
        self.assertEqual(rejected.status_code, 403)

    @override_settings(WHATSAPP_NUMBER='919876543210')
    def test_whatsapp_link_uses_the_environment_backed_setting(self):
        response = self.client.get(reverse('home'))

        self.assertContains(
            response,
            'https://wa.me/919876543210?text=Hi%20Lakshmi%20Broliers,%20I%20would%20like%20to%20place%20an%20order',
        )

    def test_account_dashboard_requires_login(self):
        response = self.client.get(reverse('customer_account'))

        self.assertRedirects(
            response,
            f"{reverse('customer_login')}?next={reverse('customer_account')}",
        )

    def test_account_dashboard_uses_themed_confirmation_modal(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)

        response = self.client.get(reverse('customer_account'))

        self.assertContains(response, 'id="confirmation-modal"')
        self.assertContains(response, 'Delete your account?')
        self.assertNotContains(response, 'return confirm(')

    def test_customer_can_update_profile_and_manage_saved_addresses(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)

        response = self.client.post(reverse('customer_account'), {
            'action': 'update_profile',
            'username': 'asha-kumar',
            'first_name': 'Asha',
            'last_name': 'Kumar',
            'email': 'asha@example.com',
            'mobile': '9876543210',
        })
        self.assertRedirects(response, reverse('customer_account'))
        user.refresh_from_db()
        self.assertEqual(user.username, 'asha-kumar')
        self.assertEqual(user.get_full_name(), 'Asha Kumar')
        self.assertEqual(user.email, 'asha@example.com')
        self.assertEqual(user.customer_profile.mobile, '9876543210')

        response = self.client.post(reverse('customer_account'), {
            'action': 'save_address',
            'label': 'Home',
            'recipient_name': 'Asha Kumar',
            'mobile': '9876543210',
            'village_city': 'Uchipuli',
            'address': '12/4, Main Road, Near Bus stand, Uchipuli, PIN: 623534',
        })
        self.assertRedirects(response, reverse('customer_account'))
        address = CustomerAddress.objects.get(user=user)
        self.assertTrue(address.is_default)
        self.assertEqual(address.formatted_address, '12/4, Main Road, Near Bus stand, Uchipuli, PIN: 623534')
        self.assertEqual(self.client.get(reverse('customer_account')).status_code, 200)

        second_response = self.client.post(reverse('customer_account'), {
            'action': 'save_address',
            'label': 'Work',
            'recipient_name': 'Asha Kumar',
            'mobile': '9876543210',
            'village_city': 'Uchipuli',
            'address': 'Office, Main Road, Uchipuli',
        })
        self.assertRedirects(second_response, reverse('customer_account'))
        work_address = CustomerAddress.objects.get(user=user, label='Work')
        self.client.post(reverse('customer_account'), {
            'action': 'set_default',
            'address_id': work_address.pk,
        })
        address.refresh_from_db()
        work_address.refresh_from_db()
        self.assertFalse(address.is_default)
        self.assertTrue(work_address.is_default)

        self.client.post(reverse('customer_account'), {
            'action': 'delete_address',
            'address_id': work_address.pk,
        })
        address.refresh_from_db()
        self.assertTrue(address.is_default)

    def test_customer_cannot_edit_another_users_address(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        other_user = User.objects.create_user('other', password='A-strong-password123')
        address = CustomerAddress.objects.create(
            user=other_user,
            recipient_name='Other customer',
            mobile='9876543210',
            address='1, Main Road, Uchipuli',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('customer_account'), {'edit_address': address.pk})

        self.assertEqual(response.status_code, 404)

    def test_customer_can_delete_account_without_deleting_order_history(self):
        user = User.objects.create_user('customer', password='A-strong-password123')
        self.client.force_login(user)
        CustomerProfile.objects.create(user=user, mobile='9876543210')
        CustomerAddress.objects.create(
            user=user,
            recipient_name='Customer',
            mobile='9876543210',
            address='1, Main Road, Uchipuli',
            is_default=True,
        )
        order = Order.objects.create(
            user=user,
            product_name='Test product',
            name='Customer',
            mobile='9876543210',
            price='100.00',
            location='1, Main Road, Uchipuli',
        )

        response = self.client.post(reverse('delete_customer_account'))

        self.assertRedirects(response, reverse('home'))
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(CustomerAddress.objects.filter(user_id=user.pk).exists())
        order.refresh_from_db()
        self.assertIsNone(order.user_id)
        self.assertEqual(order.name, 'Deleted customer')
        self.assertIsNone(order.mobile)
        self.assertEqual(order.location, '')


class HomeProductNavigationTests(TestCase):
    def test_home_buy_now_opens_the_selected_product_page(self):
        product = Products.objects.create(
            name='Fresh Chicken',
            price=200,
            description='Cut fresh to order',
            image1='products_images/test.png',
        )
        response = self.client.get(reverse('home'))
        target = reverse('selected_product', kwargs={'product_id': product.id})
        page_html = response.content.decode()
        buy_now_position = page_html.index('Buy Now')
        buy_now_link_start = page_html.rfind('<a', 0, buy_now_position)
        buy_now_link_end = page_html.find('</a>', buy_now_position)

        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(buy_now_link_start, 0)
        self.assertGreater(buy_now_link_end, buy_now_link_start)
        self.assertIn(f'href="{target}"', page_html[buy_now_link_start:buy_now_link_end])



class CustomerFeedbackTests(TestCase):
    def test_about_page_displays_customer_feedback_form(self):
        response = self.client.get(reverse("aboutus"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="about-feedback"')
        self.assertContains(response, 'action="/feedback/"')
        self.assertContains(response, "Help us serve you better")

    def test_order_confirmation_displays_ordering_feedback_form(self):
        user = User.objects.create_user("order-feedback-customer", password="Strong-password-123!")
        order = Order.objects.create(
            user=user,
            product_name="Fresh Chicken",
            product_id=1,
            name="Order Feedback Customer",
            mobile="9876543210",
            location="12 Main Road, Uchipuli",
            quantity="1",
            price="240.00",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("order_confirmation", args=[order.order_id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Order Confirmed - Lakshmi Broliers")
        self.assertContains(response, "We have received your order and our team will begin preparing it shortly.")
        self.assertNotContains(response, f"Order Confirmed #{order.order_id}")
        self.assertNotContains(response, f"Order %23{order.order_id}")
        self.assertContains(response, 'id="order-feedback"')
        self.assertContains(response, "How was your ordering experience?")
        self.assertContains(response, 'name="category"')
        self.assertContains(response, 'name="rating"')

    def test_feedback_submission_returns_to_order_confirmation(self):
        user = User.objects.create_user("feedback-return-customer", password="Strong-password-123!")
        order = Order.objects.create(
            user=user,
            product_name="Fresh Chicken",
            product_id=1,
            name="Feedback Return Customer",
            mobile="9876543210",
            location="12 Main Road, Uchipuli",
            quantity="1",
            price="240.00",
        )
        self.client.force_login(user)
        target = reverse("order_confirmation", args=[order.order_id])

        response = self.client.post(reverse("submit_feedback"), {
            "category": "ordering",
            "rating": "5",
            "message": "The ordering process was simple.",
            "next": target,
        })

        self.assertRedirects(response, target)
        feedback = CustomerFeedback.objects.get()
        self.assertEqual(feedback.user, user)
        self.assertEqual(feedback.category, "ordering")

    def test_anonymous_customer_can_submit_feedback(self):
        response = self.client.post(reverse("submit_feedback"), {
            "category": "ordering",
            "rating": "5",
            "message": "Checkout was clear and easy to use.",
            "contact_email": "tester@example.com",
            "next": "/",
        })
        self.assertRedirects(response, reverse("home"))
        feedback = CustomerFeedback.objects.get()
        self.assertEqual(feedback.category, "ordering")
        self.assertEqual(feedback.rating, 5)
        self.assertEqual(feedback.contact_email, "tester@example.com")
        self.assertIsNone(feedback.user_id)

    def test_signed_in_feedback_is_linked_to_customer(self):
        user = User.objects.create_user("feedback-customer", password="Strong-password-123!")
        self.client.force_login(user)
        self.client.post(reverse("submit_feedback"), {
            "category": "delivery",
            "rating": "4",
            "message": "Delivery updates were helpful.",
        })
        self.assertEqual(CustomerFeedback.objects.get().user, user)

    def test_feedback_honeypot_discards_automated_submission(self):
        response = self.client.post(reverse("submit_feedback"), {
            "website": "https://spam.example",
            "category": "website",
            "rating": "5",
            "message": "Spam",
        })
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(CustomerFeedback.objects.exists())

    def test_feedback_rejects_invalid_rating_and_empty_message(self):
        response = self.client.post(reverse("submit_feedback"), {
            "category": "website",
            "rating": "9",
            "message": "",
        })
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(CustomerFeedback.objects.exists())

    def test_testing_banner_is_removed_from_public_pages(self):
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "Currently in Testing")
        self.assertNotContains(response, "Testing Model")
        self.assertNotContains(response, "Share feedback")
        self.assertNotContains(response, reverse("submit_feedback"))

    def test_shop_address_is_consistent_and_public_pages_have_no_flicker_classes(self):
        home = self.client.get(reverse("home"))
        self.assertContains(home, "Lakshmi Broliers")
        self.assertContains(home, "Railway station road, Uchipuli,")
        self.assertContains(home, "Ramanathapuram 623534")
        # Animation utility classes may remain in markup, but the shared base
        # template must neutralize them so no page renders flickering/pulsing UI.
        for animation_class in ("animate-pulse", "animate-ping", "animate-bounce", "animate-spin"):
            self.assertContains(home, f".{animation_class}")
        self.assertContains(home, "animation: none !important")

        about = self.client.get(reverse("aboutus"))
        self.assertContains(about, "Lakshmi Broliers, Railway station road, Uchipuli, Ramanathapuram 623534")
        self.assertContains(about, "Lakshmi%20Broliers,%20Railway%20station%20road")
