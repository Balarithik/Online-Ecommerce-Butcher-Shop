import re
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile

from django.test import Client
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.conf import settings
from django.contrib.auth import get_user_model
from cloudinary.exceptions import Error as CloudinaryError
from main.settings import _cloudinary_credentials
from store.models import Products, StorePricing
from orders.models import Order, NotificationDelivery
from home.models import CustomerFeedback


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AdminEndpointTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            'admin-ui-test',
            'admin-ui@example.com',
            'test-password',
        )
        self.client.force_login(self.admin)

    def test_feedback_center_displays_customer_feedback_and_rating_summary(self):
        customer = get_user_model().objects.create_user(
            username="feedback-customer", email="feedback@example.com",
            first_name="Feedback", last_name="Customer",
        )
        CustomerFeedback.objects.create(
            user=customer, category="website", rating=5,
            message="The ordering experience was smooth.",
            contact_email="feedback@example.com",
        )
        CustomerFeedback.objects.create(
            category="delivery", rating=3,
            message="Please improve delivery updates.",
        )

        response = self.client.get(reverse("admin_feedback"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Customer Feedback")
        self.assertContains(response, "The ordering experience was smooth.")
        self.assertContains(response, "Please improve delivery updates.")
        self.assertContains(response, "Average rating")
        self.assertEqual(response.context["total_feedback"], 2)
        self.assertEqual(response.context["average_rating"], 4)
        self.assertEqual(response.context["positive_feedback"], 1)

    def test_feedback_center_filters_by_category_rating_and_search(self):
        CustomerFeedback.objects.create(
            category="website", rating=5,
            message="Website was very easy to use.",
        )
        CustomerFeedback.objects.create(
            category="delivery", rating=2,
            message="Delivery was delayed.",
        )

        response = self.client.get(reverse("admin_feedback"), {
            "category": "delivery", "rating": "2", "q": "delayed",
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Delivery was delayed.")
        self.assertNotContains(response, "Website was very easy to use.")
        self.assertEqual(response.context["feedback_page"].paginator.count, 1)

    def test_feedback_center_requires_admin_login(self):
        self.client.logout()
        response = self.client.get(reverse("admin_feedback"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin_login/", response.url)

    def test_notification_center_is_available_from_custom_admin(self):
        order = Order.objects.create(
            product_name="Test Chicken",
            name="Notification Customer",
            mobile="9876543210",
            quantity="0.500",
            price="125.00",
        )
        NotificationDelivery.objects.create(
            order=order,
            channel="sms",
            event="order_placed",
            recipient="9876543210",
        )
        response = self.client.get(reverse("admin_notifications"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Notification Deliveries")
        self.assertContains(response, "9876543210")
        self.assertContains(response, "Order placed")
        self.assertContains(response, reverse("admin_notifications"))

    def test_notification_center_filters_by_status_and_channel(self):
        order = Order.objects.create(
            product_name="Filter Chicken",
            name="Filter Customer",
            mobile="9876543210",
            quantity="0.500",
            price="125.00",
        )
        NotificationDelivery.objects.create(
            order=order, channel="sms", event="order_placed",
            recipient="9876543210", status="pending",
        )
        NotificationDelivery.objects.create(
            order=order, channel="sms", event="delivered",
            recipient="919123456789", status="sent",
        )
        response = self.client.get(reverse("admin_notifications"), {
            "channel": "sms", "status": "sent",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "919123456789")
        self.assertNotContains(response, "9876543210")

    def test_notification_center_requires_admin_login(self):
        self.client.logout()
        response = self.client.get(reverse("admin_notifications"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin_login/", response.url)

    def test_custom_404_page_is_rendered_when_debug_is_disabled(self):
        with override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver"]):
            response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "We can't find that page", status_code=404)

    def test_custom_500_handler_returns_branded_error_page(self):
        from django.test import RequestFactory
        from main.views import server_error

        request = RequestFactory().get("/trigger-server-error/")
        response = server_error(request)
        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "Something went wrong", status_code=500)

    def test_delete_endpoint_rejects_get(self):
        self.assertEqual(self.client.get(reverse('delete_product', args=[999])).status_code, 405)

    def test_cloudinary_credentials_support_standard_cloudinary_url(self):
        credentials = _cloudinary_credentials({
            'CLOUDINARY_URL': 'cloudinary://key-value:credential-value@cloud-name',
        })

        self.assertEqual(credentials, ('cloud-name', 'key-value', 'credential-value'))

    def test_individual_cloudinary_values_override_cloudinary_url(self):
        credentials = _cloudinary_credentials({
            'CLOUDINARY_URL': 'cloudinary://url-key:url-value@url-cloud',
            'CLOUDINARY_CLOUD_NAME': 'explicit-cloud',
            'CLOUDINARY_API_KEY': 'explicit-key',
            'CLOUDINARY_API_SECRET': 'explicit-secret',
        })

        self.assertEqual(credentials, ('explicit-cloud', 'explicit-key', 'explicit-secret'))

    def test_dashboard_and_inventory_render_responsive_navigation_and_cards(self):
        Products.objects.create(
            name='Test Poultry Cut',
            price=250,
            description='Freshly cut to order',
            image1='products_images/test.png',
        )
        Order.objects.create(
            product_id=1,
            product_name='Test Poultry Cut',
            name='Test Customer',
            mobile='9876543210',
            quantity='0.250',
            price='62.50',
            location='Uchipuli Main Road',
            latitude='9.310044',
            longitude='78.994671',
        )

        dashboard = self.client.get(reverse('admin_dashboard'))
        inventory = self.client.get(reverse('admin_products'))

        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, 'id="mobileMenuBtn"')
        self.assertContains(dashboard, "Notification Deliveries")
        self.assertContains(dashboard, 'id="mobileSidebarBackdrop"')
        self.assertContains(dashboard, 'class="space-y-3 p-3 md:hidden"')
        self.assertContains(dashboard, 'Manage Order')
        self.assertNotContains(dashboard, 'Open shared GPS pin')
        self.assertContains(dashboard, 'admin-ui-test')
        self.assertNotContains(dashboard, 'Admin Master')
        self.assertEqual(inventory.status_code, 200)
        self.assertContains(inventory, 'Test Poultry Cut')
        self.assertContains(inventory, 'md:hidden')
        self.assertContains(inventory, 'In Stock')
        self.assertContains(inventory, 'Out of Stock')

    def test_admin_can_update_common_price_and_it_is_used_for_all_products(self):
        product_a = Products.objects.create(name="Price A", price="190.00", description="A", image1="products_images/a.png")
        product_b = Products.objects.create(name="Price B", price="320.00", description="B", image1="products_images/b.png")
        response = self.client.post(reverse("admin_products"), {"common_price": "240"})
        self.assertRedirects(response, reverse("admin_products"))
        self.assertEqual(StorePricing.get_common_price(), Decimal("240.00"))
        self.assertEqual(product_a.display_price, Decimal("240.00"))
        self.assertEqual(product_b.display_price, Decimal("240.00"))

    def test_common_price_rejects_invalid_values(self):
        before = StorePricing.get_common_price()
        response = self.client.post(reverse("admin_products"), {"common_price": "-1"})
        self.assertRedirects(response, reverse("admin_products"))
        self.assertEqual(StorePricing.get_common_price(), before)

    def test_admin_can_set_stock_state_explicitly(self):
        product = Products.objects.create(name="Stock toggle", price="200.00", description="Stock", image1="products_images/s.png", is_available=True)
        response = self.client.post(reverse("toggle_product_availability", args=[product.id]), {"is_available": "false"})
        product.refresh_from_db()
        self.assertFalse(product.is_available)
        self.assertRedirects(response, reverse("admin_products"))

    def test_orders_page_sorts_pending_orders_before_other_statuses(self):
        cancelled = Order.objects.create(
            product_id=1,
            product_name='Cancelled Chicken',
            name='Cancelled Customer',
            mobile='9876543210',
            quantity='0.250',
            price='62.50',
            location='Cancelled address',
            status='cancelled',
        )
        delivered = Order.objects.create(
            product_id=1,
            product_name='Delivered Chicken',
            name='Delivered Customer',
            mobile='9876543210',
            quantity='0.250',
            price='62.50',
            location='Delivered address',
            status='delivered',
        )
        pending_older = Order.objects.create(
            product_id=1,
            product_name='Pending Older Chicken',
            name='Pending Older Customer',
            mobile='9876543210',
            quantity='0.250',
            price='62.50',
            location='Pending older address',
            status='pending',
        )
        pending_newer = Order.objects.create(
            product_id=1,
            product_name='Pending Newer Chicken',
            name='Pending Newer Customer',
            mobile='9876543210',
            quantity='0.250',
            price='62.50',
            location='Pending newer address',
            status='pending',
        )

        response = self.client.get(reverse('admin_orders'))

        self.assertEqual(response.status_code, 200)
        ordered_ids = list(response.context['orders'].values_list('order_id', flat=True))
        self.assertEqual(
            ordered_ids,
            [pending_newer.order_id, pending_older.order_id, delivered.order_id, cancelled.order_id],
        )

    def test_orders_page_renders_mobile_order_cards(self):
        Order.objects.create(
            product_id=1,
            product_name='Fresh Chicken',
            name='Test Customer',
            mobile='9876543210',
            quantity='0.250',
            price='62.50',
            location='Uchipuli Main Road',
            latitude='9.310044',
            longitude='78.994671',
        )

        response = self.client.get(reverse('admin_orders'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="space-y-3 md:hidden"')
        self.assertContains(response, 'Manage Order')
        self.assertContains(response, 'Open shared GPS pin')
        self.assertContains(response, 'Uchipuli Main Road')

    def test_customers_page_renders_responsive_customers_and_order_counts(self):
        customer = get_user_model().objects.create_user(
            username='shop-customer',
            email='customer@example.com',
            first_name='Lakshmi',
            last_name='Customer',
        )
        Order.objects.create(
            user=customer,
            product_name='Fresh Chicken',
            name='Lakshmi Customer',
            mobile='9876543210',
            quantity='0.250',
            price='62.50',
        )

        response = self.client.get(reverse('admin_customers'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Registered Customers')
        self.assertContains(response, 'class="space-y-3 md:hidden"')
        self.assertContains(response, 'Lakshmi Customer')
        self.assertContains(response, 'customer@example.com')
        self.assertContains(response, '1 order')
        self.assertContains(response, 'Orders')

    def test_customers_page_search_returns_empty_state(self):
        response = self.client.get(reverse('admin_customers'), {'q': 'missing-customer'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No customers match your search.')
        self.assertContains(response, 'Matching customers')

    def test_order_management_modal_uses_responsive_theme_styles(self):
        order = Order.objects.create(
            product_id=1,
            product_name='Fresh Chicken',
            name='Test Customer',
            mobile='9876543210',
            quantity='0.250',
            price='62.50',
            location='Uchipuli Main Road',
            latitude='9.310044',
            longitude='78.994671',
        )

        response = self.client.get(reverse('update_order', args=[order.order_id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="dialog"')
        self.assertContains(response, 'max-h-[92vh]')
        self.assertContains(response, 'Open shared GPS pin in Maps')
        self.assertNotContains(response, 'px-lg')
        self.assertNotContains(response, 'font-headline-md')

    def test_admin_login_is_a_standalone_branded_page(self):
        response = self.client.get(reverse('admin_login'), {'next': '/admin_dashboard/'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Lakshmi Broliers')
        self.assertContains(response, 'name="next" value="/admin_dashboard/"')
        self.assertContains(response, 'id="togglePassword"')
        self.assertNotContains(response, 'id="adminSidebar"')
        self.assertEqual(response.content.decode().count('<main'), 1)

    def test_admin_login_displays_invalid_credentials_message(self):
        response = self.client.post(reverse('admin_login'), {
            'username': self.admin.username,
            'password': 'incorrect-password',
            'next': '/admin_dashboard/',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Invalid credentials or not an administrator.')
    def test_admin_login_sets_csrf_cookie_and_accepts_matching_form_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        login_page = csrf_client.get(reverse('admin_login'), {'next': '/admin_dashboard/'})
        response_html = login_page.content.decode()
        csrf_match = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', response_html)

        self.assertIsNotNone(csrf_match)
        self.assertIn('csrftoken', csrf_client.cookies)
        self.assertIn('no-store', login_page['Cache-Control'])

        rejected = csrf_client.post(reverse('admin_login'), {
            'username': 'invalid-admin',
            'password': 'invalid-password',
        })
        self.assertEqual(rejected.status_code, 403)

        response = csrf_client.post(reverse('admin_login'), {
            'csrfmiddlewaretoken': csrf_match.group(1),
            'username': 'invalid-admin',
            'password': 'invalid-password',
            'next': '/admin_dashboard/',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Invalid credentials or not an administrator.')
        self.assertContains(response, 'name="next" value="/admin_dashboard/"')

    def test_add_product_modal_uses_responsive_theme_layout(self):
        response = self.client.get(reverse('add_product_modal'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="dialog"')
        self.assertContains(response, 'max-h-[92vh]')
        self.assertContains(response, 'Main Image (Required)')
        self.assertContains(response, 'Image 2 (Optional)')
        self.assertContains(response, 'data-upload-url')
        self.assertContains(response, 'data-cloudinary-upload')
        self.assertNotContains(response, 'p-xl')
        self.assertNotContains(response, 'font-headline-lg')

    @override_settings(
        CLOUDINARY_UPLOAD_CONFIGURED=True,
        CLOUDINARY_API_CONFIGURED=True,
        CLOUDINARY_CLOUD_NAME='test-cloud',
    )
    def test_add_product_saves_cloudinary_public_ids(self):
        response = self.client.post(reverse('add_product_modal'), {
            'name': 'Cloudinary Chicken',
            'price': '275.00',
            'description': 'Freshly cut to order',
            'is_available': 'on',
            'image1_public_id': 'products_images/main-image',
            'image2_public_id': 'products_images/side-image',
        })

        self.assertEqual(response.status_code, 302)
        product = Products.objects.get(name='Cloudinary Chicken')
        self.assertEqual(product.image1.name, 'products_images/main-image')
        self.assertEqual(product.image2.name, 'products_images/side-image')

    @override_settings(
        CLOUDINARY_UPLOAD_CONFIGURED=True,
        CLOUDINARY_API_CONFIGURED=True,
        CLOUDINARY_CLOUD_NAME='test-cloud',
    )
    def test_add_product_rejects_public_ids_outside_product_folder(self):
        response = self.client.post(reverse('add_product_modal'), {
            'name': 'Invalid Cloudinary Image',
            'price': '275.00',
            'description': 'Freshly cut to order',
            'is_available': 'on',
            'image1_public_id': 'other-folder/not-allowed',
        })

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Products.objects.filter(name='Invalid Cloudinary Image').exists())

    @override_settings(
        CLOUDINARY_UPLOAD_CONFIGURED=True,
        CLOUDINARY_API_CONFIGURED=True,
        CLOUDINARY_CLOUD_NAME='test-cloud',
    )
    def test_edit_product_replaces_cloudinary_image(self):
        product = Products.objects.create(
            name='Existing Chicken',
            price='250.00',
            description='Existing description',
            image1='products_images/old-image',
        )

        response = self.client.post(reverse('edit_product_modal', args=[product.id]), {
            'name': 'Updated Chicken',
            'price': '275.00',
            'description': 'Updated description',
            'is_available': 'on',
            'image1_public_id': 'products_images/new-image',
        })

        self.assertEqual(response.status_code, 302)
        product.refresh_from_db()
        self.assertEqual(product.name, 'Updated Chicken')
        self.assertEqual(product.image1.name, 'products_images/new-image')

    @override_settings(CLOUDINARY_UPLOAD_CONFIGURED=False)
    def test_product_upload_is_blocked_until_cloudinary_api_is_configured(self):
        response = self.client.post(reverse('add_product_modal'), {})

        self.assertEqual(response.status_code, 503)
        self.assertContains(response, 'CLOUDINARY_API_SECRET', status_code=503)

    @override_settings(
        CLOUDINARY_UPLOAD_CONFIGURED=True,
        CLOUDINARY_API_CONFIGURED=True,
    )
    @patch('admin_dashboard.views.cloudinary.uploader.upload')
    def test_product_image_upload_uses_signed_cloudinary_api(self, cloudinary_upload):
        cloudinary_upload.side_effect = lambda _file, **options: {
            'public_id': options['public_id'],
            'secure_url': f"https://res.cloudinary.com/test-cloud/image/upload/{options['public_id']}",
        }
        image_data = BytesIO()
        Image.new('RGB', (2, 2), color='red').save(image_data, format='PNG')

        response = self.client.post(reverse('upload_product_image'), {
            'image': SimpleUploadedFile(
                'product.png',
                image_data.getvalue(),
                content_type='image/png',
            ),
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['public_id'].startswith('products_images/'))
        cloudinary_upload.assert_called_once()

    @override_settings(CLOUDINARY_UPLOAD_CONFIGURED=True)
    def test_product_image_upload_rejects_invalid_file(self):
        response = self.client.post(reverse('upload_product_image'), {
            'image': SimpleUploadedFile(
                'not-an-image.png',
                b'not an image',
                content_type='image/png',
            ),
        })

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'The selected file is not a valid image.')

    @override_settings(
        CLOUDINARY_UPLOAD_CONFIGURED=True,
        CLOUDINARY_API_CONFIGURED=True,
        CLOUDINARY_API_KEY='test-api-key',
        CLOUDINARY_API_SECRET='test-api-secret',
    )
    @patch('admin_dashboard.views.cloudinary.uploader.upload')
    def test_cloudinary_upload_error_is_actionable_without_leaking_credentials(self, cloudinary_upload):
        cloudinary_upload.side_effect = CloudinaryError(
            'Invalid Signature for API key test-api-key and secret test-api-secret.'
        )
        image_data = BytesIO()
        Image.new('RGB', (2, 2), color='red').save(image_data, format='PNG')

        response = self.client.post(reverse('upload_product_image'), {
            'image': SimpleUploadedFile('product.png', image_data.getvalue(), content_type='image/png'),
        })

        self.assertEqual(response.status_code, 502)
        self.assertContains(response, 'Invalid Signature', status_code=502)
        self.assertNotContains(response, 'test-api-key', status_code=502)
        self.assertNotContains(response, 'test-api-secret', status_code=502)

    def test_cloudinary_storage_uses_configured_cloud_or_local_fallback(self):
        if settings.CLOUDINARY_CLOUD_NAME:
            self.assertEqual(
                settings.STORAGES['default']['BACKEND'],
                'cloudinary_storage.storage.MediaCloudinaryStorage',
            )
            self.assertIn('CLOUD_NAME', settings.CLOUDINARY_STORAGE)
            self.assertTrue(settings.CLOUDINARY_STORAGE['SECURE'])
        else:
            self.assertEqual(
                settings.STORAGES['default']['BACKEND'],
                'django.core.files.storage.FileSystemStorage',
            )


class SuperuserBootstrapCommandTests(TestCase):
    def test_bootstrap_creates_superuser_from_environment(self):
        from unittest.mock import patch
        from django.core.management import call_command

        with patch.dict("os.environ", {
            "DJANGO_SUPERUSER_USERNAME": "initial-admin",
            "DJANGO_SUPERUSER_EMAIL": "initial-admin@example.com",
            "DJANGO_SUPERUSER_PASSWORD": "Strong-test-password-123!",
        }, clear=False):
            call_command("bootstrap_superuser")

        admin = get_user_model().objects.get(username="initial-admin")
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.check_password("Strong-test-password-123!"))

    def test_bootstrap_is_idempotent_and_does_not_reset_existing_password(self):
        from unittest.mock import patch
        from django.core.management import call_command

        User = get_user_model()
        admin = User.objects.create_superuser(
            "initial-admin", "old@example.com", "original-password"
        )
        with patch.dict("os.environ", {
            "DJANGO_SUPERUSER_USERNAME": "initial-admin",
            "DJANGO_SUPERUSER_EMAIL": "new@example.com",
            "DJANGO_SUPERUSER_PASSWORD": "new-password",
        }, clear=False):
            call_command("bootstrap_superuser")

        admin.refresh_from_db()
        self.assertTrue(admin.check_password("original-password"))
        self.assertEqual(admin.email, "old@example.com")
        self.assertEqual(User.objects.filter(username="initial-admin").count(), 1)

    def test_bootstrap_skips_when_environment_is_incomplete(self):
        from unittest.mock import patch
        from django.core.management import call_command

        with patch.dict("os.environ", {
            "DJANGO_SUPERUSER_USERNAME": "",
            "DJANGO_SUPERUSER_EMAIL": "",
            "DJANGO_SUPERUSER_PASSWORD": "",
        }, clear=False):
            call_command("bootstrap_superuser")

        self.assertFalse(
            get_user_model().objects.filter(username="initial-admin").exists()
        )

from admin_dashboard.models import ExternalServiceControl, ExternalServiceEvent
from admin_dashboard.service_control import ensure_service_controls, reserve_request, ServicePaused


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ApiUsageControlTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser('api-admin', 'api-admin@example.com', 'test-password')
        self.client.force_login(self.admin)
        ensure_service_controls()

    def test_api_control_center_lists_all_external_providers(self):
        response = self.client.get(reverse('admin_api_control'))
        self.assertEqual(response.status_code, 200)
        for name in ('Google Maps Routes API', 'MSG91 SMS API', 'Cloudinary API'):
            self.assertContains(response, name)

    @override_settings(
        GOOGLE_MAPS_API_KEY="test-routes-api-key",
        DELIVERY_SHOP_ADDRESS="Lakshmi Broliers, Railway Station Road, Uchipuli, Ramanathapuram, Tamil Nadu 623534, India",
    )
    @patch("admin_dashboard.views.requests.post")
    def test_google_maps_connection_test_checks_a_real_route(self, post):
        response_mock = post.return_value
        response_mock.json.return_value = {"routes": [{"distanceMeters": 18400}]}
        response_mock.raise_for_status.return_value = None

        response = self.client.post(reverse("admin_api_service_test", args=["google_maps"]))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(post.call_count, 1)
        request_kwargs = post.call_args.kwargs
        self.assertEqual(request_kwargs["json"]["origin"]["address"], "Lakshmi Broliers, Railway Station Road, Uchipuli, Ramanathapuram, Tamil Nadu 623534, India")
        self.assertEqual(request_kwargs["json"]["destination"]["address"], "Ramanathapuram, Tamil Nadu, India")
        self.assertEqual(request_kwargs["json"]["travelMode"], "DRIVE")
        self.assertEqual(request_kwargs["headers"]["X-Goog-FieldMask"], "routes.distanceMeters")
        self.assertEqual(request_kwargs["headers"]["X-Goog-Api-Key"], "test-routes-api-key")
        self.assertTrue(ExternalServiceEvent.objects.filter(
            service="google_maps", action="manual_connection_test", result="success"
        ).exists())

    @override_settings(GOOGLE_MAPS_API_KEY="")
    @patch("admin_dashboard.views.requests.post")
    def test_google_maps_connection_test_reports_missing_key_without_calling_google(self, post):
        response = self.client.post(reverse("admin_api_service_test", args=["google_maps"]))

        self.assertEqual(response.status_code, 302)
        post.assert_not_called()
        self.assertTrue(ExternalServiceEvent.objects.filter(
            service="google_maps", action="manual_connection_test", result="failed"
        ).exists())

    @override_settings(GOOGLE_MAPS_API_KEY="test-routes-api-key")
    @patch("admin_dashboard.views.requests.post")
    def test_google_maps_connection_test_rejects_empty_route_response(self, post):
        response_mock = post.return_value
        response_mock.json.return_value = {"routes": []}
        response_mock.raise_for_status.return_value = None

        response = self.client.post(reverse("admin_api_service_test", args=["google_maps"]))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(ExternalServiceEvent.objects.filter(
            service="google_maps", action="manual_connection_test", result="failed"
        ).exists())

    def test_api_control_center_hides_retired_notification_providers(self):
        response = self.client.get(reverse('admin_api_control'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'WhatsApp Cloud API')
        self.assertNotContains(response, 'Resend Email API')

    def test_retired_provider_connection_test_is_rejected(self):
        response = self.client.post(reverse('admin_api_service_test', args=['whatsapp']))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ExternalServiceEvent.objects.filter(service='whatsapp').exists())

    def test_api_control_center_requires_superuser(self):
        self.client.logout()
        customer = get_user_model().objects.create_user('regular-api-user', password='test-password')
        self.client.force_login(customer)
        response = self.client.get(reverse('admin_api_control'))
        self.assertEqual(response.status_code, 302)

    def test_admin_can_disable_and_resume_provider(self):
        response = self.client.post(reverse('admin_api_control'), {
            'service': 'sms', 'action': 'save', 'monthly_free_limit': '3000',
            'warning_percent': '70', 'pause_percent': '90',
        })
        control = ExternalServiceControl.objects.get(service='sms')
        self.assertFalse(control.enabled)
        self.client.post(reverse('admin_api_control'), {'service': 'sms', 'action': 'resume'})
        control.refresh_from_db()
        self.assertTrue(control.enabled)
        self.assertFalse(control.paused_automatically)

    def test_request_gate_counts_allowed_requests_and_blocks_at_threshold(self):
        control = ExternalServiceControl.objects.get(service='google_maps')
        control.monthly_free_limit = 2
        control.pause_percent = 100
        control.warning_percent = 70
        control.save()
        self.assertEqual(reserve_request('google_maps', 'unit_test_call'), 1)
        with self.assertRaises(ServicePaused):
            reserve_request('google_maps', 'second_test_call')
        control.refresh_from_db()
        self.assertTrue(control.paused_automatically)
        self.assertEqual(control.usage_count, 1)
        self.assertTrue(ExternalServiceEvent.objects.filter(service='google_maps', result='blocked').exists())

    def test_disabled_service_blocks_outbound_requests(self):
        control = ExternalServiceControl.objects.get(service='sms')
        control.enabled = False
        control.save()
        with self.assertRaises(ServicePaused):
            reserve_request('sms', 'test_sms')
        self.assertTrue(ExternalServiceEvent.objects.filter(service='sms', result='blocked').exists())

