import re
import json
from unittest.mock import patch

from django.test import TestCase, Client, override_settings
from django.core.cache import cache
from django.urls import reverse
from django.contrib.auth.models import User
from store.models import Products, StorePricing
from orders.models import Cart, CartItem, Order
from orders.forms import OrderForm
from orders.notifications import enqueue_order_event, deliver_notification
from orders.models import NotificationDelivery, DeliveryPricingConfig, DeliveryRateSlab
from orders.delivery import calculate_delivery_quote, city_level_destination, get_google_road_distance_km
from home.models import CustomerAddress
from decimal import Decimal

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OrderTestCase(TestCase):
    def setUp(self):
        # Keep legacy tamper tests explicit about the configured shop-wide rate.
        StorePricing.objects.update_or_create(pk=1, defaults={"common_price": Decimal("200.00")})
        # Create a test product
        self.product = Products.objects.create(
            name="Test Chicken",
            price=200.0,
            description="Fresh test poultry",
            image1="products_images/test.png"
        )
        
        # Create users
        self.superuser = User.objects.create_superuser(
            username="admin",
            password="adminpassword",
            email="admin@test.com"
        )
        self.normal_user = User.objects.create_user(
            username="normal",
            password="userpassword",
            email="user@test.com"
        )
        self.delivery_quote_patcher = patch(
            "orders.views.calculate_delivery_quote",
            return_value={
                "distance_km": Decimal("1.50"),
                "delivery_charge": Decimal("20.00"),
                "status": "quoted",
                "review_note": "",
                "message": "Delivery charge calculated from Google Maps road distance.",
            },
        )
        self.delivery_quote_patcher.start()
        self.addCleanup(self.delivery_quote_patcher.stop)

    def test_delivery_destination_uses_locality_and_city_not_house_address(self):
        address = "12/4, Railway Station Road, Uchipuli, Ramanathapuram, Tamil Nadu 623534, India"
        self.assertEqual(city_level_destination(address), "Uchipuli, Ramanathapuram, Tamil Nadu, India")

    def test_delivery_destination_strips_pincode_and_landmark(self):
        address = "Flat 2B, Main Road, Near Bus Stand, Uchipuli, Ramanathapuram 623534"
        self.assertEqual(city_level_destination(address), "Uchipuli, Ramanathapuram, India")

    @override_settings(GOOGLE_MAPS_API_KEY="test-routes-key", DELIVERY_SHOP_ADDRESS="Lakshmi Broliers, Uchipuli, Ramanathapuram, Tamil Nadu, India")
    @patch("orders.delivery.record_result")
    @patch("orders.delivery.reserve_request")
    @patch("orders.delivery.requests.post")
    def test_google_routes_receives_city_level_destination(self, mocked_post, mocked_reserve, mocked_record):
        cache.clear()
        mocked_post.return_value.json.return_value = {"routes": [{"distanceMeters": 4200}]}
        mocked_post.return_value.raise_for_status.return_value = None
        try:
            distance = get_google_road_distance_km(
                "12/4, Railway Station Road, Uchipuli, Ramanathapuram, Tamil Nadu 623534, India"
            )
            self.assertEqual(distance, Decimal("4.20"))
            payload = mocked_post.call_args.kwargs["json"]
            self.assertEqual(payload["destination"]["address"], "Uchipuli, Ramanathapuram, Tamil Nadu, India")
        finally:
            cache.clear()

    def test_checkout_enables_sms_updates_by_default_and_email_is_automatic(self):
        CustomerAddress.objects.create(
            user=self.normal_user, label="Home", recipient_name="Normal",
            mobile="9876543210", address="12/4, Main Road, Uchipuli, Ramanathapuram",
            is_default=True,
        )
        self.client.force_login(self.normal_user)
        response = self.client.get(reverse("Checkout_direct", args=[self.product.id, "1"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="sms_opt_in" value="yes" checked')
        self.assertContains(response, "automatically sent to your account email")

    def test_order_form_valid(self):
        # Test OrderForm validation
        data = {
            'name': 'Test User',
            'mobile': '9876543210',
            'address': '123 Test Street, Test City',
            'instructions': 'Leave at door',
            'quantity': 2.5
        }
        form = OrderForm(data=data)
        self.assertTrue(form.is_valid())

    def test_order_form_invalid(self):
        # Test form validation with missing required fields
        data = {
            'name': '',
            'mobile': '',
            'address': '',
            'quantity': ''
        }
        form = OrderForm(data=data)
        self.assertFalse(form.is_valid())

    def test_authenticated_customer_can_view_orders(self):
        self.client.force_login(self.normal_user)

        response = self.client.get(reverse('my_orders'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Lakshmi Broliers Order Center')

    def test_my_orders_displays_each_persisted_order_id_not_customer_order_count(self):
        first = Order.objects.create(
            user=self.normal_user, product_name=self.product.name,
            product_id=self.product.id, name='Normal', mobile='9876543210',
            location='First address', quantity='1', price='200.00',
        )
        second = Order.objects.create(
            user=self.normal_user, product_name=self.product.name,
            product_id=self.product.id, name='Normal', mobile='9876543210',
            location='Second address', quantity='2', price='400.00',
        )

        self.client.force_login(self.normal_user)
        response = self.client.get(reverse('my_orders'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'Order #{first.order_id}')
        self.assertContains(response, f'Order #{second.order_id}')
        self.assertNotContains(response, 'Order #0')

    def test_checkout_uses_saved_account_address_without_manual_entry(self):
        self.normal_user.first_name = 'Normal Customer'
        self.normal_user.save()
        address = CustomerAddress.objects.create(
            user=self.normal_user,
            label='Home',
            recipient_name='Delivery Recipient',
            mobile='9876543210',
            address='12/4, Main Road, ',
            is_default=True,
        )
        self.client.force_login(self.normal_user)

        response = self.client.get(reverse('Checkout_direct', args=[self.product.id, '1']))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Choose a saved delivery address')
        self.assertContains(response, 'Delivery Recipient')
        self.assertContains(response, address.formatted_address)
        self.assertNotContains(response, 'id="addr_house"')

    def test_order_uses_selected_saved_address_instead_of_forged_checkout_values(self):
        address = CustomerAddress.objects.create(
            user=self.normal_user,
            label='Home',
            recipient_name='Saved Recipient',
            mobile='9876543210',
            address='12/4, Saved Street, ',
            is_default=True,
        )
        self.client.force_login(self.normal_user)

        response = self.client.post(reverse('Orders', kwargs={'product_id': self.product.id}), {
            'saved_address_id': address.pk,
            'name': 'Forged Name',
            'mobile': '1111111111',
            'address': 'Forged Address',
            'quantity': '1',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        order = Order.objects.get()
        self.assertEqual(order.user, self.normal_user)
        self.assertEqual(order.name, 'Saved Recipient')
        self.assertEqual(order.mobile, '9876543210')
        self.assertEqual(order.location, address.formatted_address.strip())

    def test_order_price_tamper_prevention(self):
        # Test server-side price calculation and tamper prevention
        client = Client()
        client.force_login(self.normal_user)
        post_data = {
            'name': 'Test',
            'mobile': '0987654321',
            'address': '9837 unknown city',
            'instructions': 'None',
            'quantity': '2.5',
            'price': '10.0',  # Try to set a fake low price of ₹10
            'delivery_charge': '0.00',  # Browser-submitted delivery fees must also be ignored.
        }
        url = reverse('Orders', kwargs={'product_id': self.product.id})
        response = client.post(url, post_data, follow=True)
        
        self.assertEqual(response.status_code, 200) # Order placement successful
        # Verify the saved price is calculated server-side: 200.0 * 2.5 = 500.0 (not 10.0)
        order = Order.objects.latest('order_id')
        self.assertEqual(order.price, Decimal('500.00'))
        self.assertEqual(order.product_name, "Test Chicken")
        self.assertEqual(order.delivery_distance_km, Decimal('1.50'))
        self.assertEqual(order.delivery_charge, Decimal('20.00'))
        self.assertEqual(order.total_payable, Decimal('520.00'))
        self.assertTrue(NotificationDelivery.objects.filter(
            order=order, channel='email', event='order_placed', status='pending'
        ).exists())

    def test_admin_permissions_superuser_only(self):
        # Test that administrative views are restricted to superusers only
        client = Client()
        dashboard_url = reverse('admin_dashboard')
        add_product_url = reverse('add_product_modal')
        
        # 1. Anonymous user redirected
        response = client.get(dashboard_url)
        self.assertRedirects(response, f"/admin_login/?next={dashboard_url}")
        
        # 2. Normal logged-in user redirected
        client.login(username="normal", password="userpassword")
        response = client.get(dashboard_url)
        self.assertRedirects(response, f"/admin_login/?next={dashboard_url}")
        
        response = client.get(add_product_url)
        self.assertRedirects(response, f"/admin_login/?next={add_product_url}")
        
        # 3. Superuser is allowed
        client.login(username="admin", password="adminpassword")
        response = client.get(dashboard_url)
        self.assertEqual(response.status_code, 200)

    def test_negative_quantity_is_rejected(self):
        client = Client()
        client.force_login(self.normal_user)
        response = client.post(reverse('Orders', kwargs={'product_id': self.product.id}), {
            'name': 'Bala Test', 'mobile': '7397511387', 'address': 'Test address', 'quantity': '-1',
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.exists())

    def test_unavailable_product_cannot_be_ordered(self):
        self.product.is_available = False
        self.product.save()
        client = Client()
        client.force_login(self.normal_user)
        response = client.post(reverse('Orders', kwargs={'product_id': self.product.id}), {
            'name': 'Bala Test', 'mobile': '0987654321', 'address': 'Test address', 'quantity': '1',
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.exists())

    def test_order_total_remains_historical_after_price_change(self):
        client = Client()
        client.force_login(self.normal_user)
        client.post(reverse('Orders', kwargs={'product_id': self.product.id}), {
            'name': 'Test', 'mobile': '0987654321', 'address': 'Test address', 'quantity': '1',
        })
        StorePricing.objects.update_or_create(pk=1, defaults={"common_price": Decimal("300.00")})
        self.assertEqual(Order.objects.get().price, Decimal('200.00'))

    def test_order_routes_require_sign_in_and_preserve_checkout_destination(self):
        checkout_url = reverse('Checkout_direct', args=[self.product.id, '1'])

        checkout_response = self.client.get(checkout_url)
        order_response = self.client.post(reverse('Orders', args=[self.product.id]), {
            'quantity': '1',
        })

        self.assertRedirects(checkout_response, f"{reverse('customer_login')}?next={checkout_url}")
        self.assertRedirects(order_response, f"{reverse('customer_login')}?next={checkout_url}")
        self.assertFalse(Order.objects.exists())

    def test_cart_is_isolated_between_authenticated_customers(self):
        other_user = User.objects.create_user('other', password='userpassword')
        other_client = Client()
        self.client.force_login(self.normal_user)
        other_client.force_login(other_user)

        self.client.post(reverse('cart_add_api'), {'product_id': self.product.id, 'qty': '1'})
        other_cart = other_client.get(reverse('cart_data_api')).json()

        self.assertEqual(Cart.objects.filter(user=self.normal_user).count(), 1)
        self.assertEqual(Cart.objects.filter(user=other_user).count(), 1)
        self.assertEqual(other_cart['items'], [])

    def test_guest_cart_merges_into_account_cart_after_login(self):
        guest_client = Client()
        guest_client.post(reverse('cart_add_api'), {'product_id': self.product.id, 'qty': '0.500'})
        guest_cart = Cart.objects.get(user__isnull=True)

        response = guest_client.post(reverse('customer_login'), {
            'username': 'normal',
            'password': 'userpassword',
            'next': reverse('cart'),
        })

        self.assertRedirects(response, reverse('cart'))
        customer_cart = Cart.objects.get(user=self.normal_user)
        self.assertEqual(CartItem.objects.get(cart=customer_cart, product=self.product).quantity, Decimal('0.500'))
        self.assertFalse(Cart.objects.filter(pk=guest_cart.pk).exists())

    def test_checkout_token_prevents_duplicate_orders(self):
        self.client.force_login(self.normal_user)
        checkout = self.client.get(reverse('Checkout_direct', args=[self.product.id, '1']))
        token_match = re.search(r'name="order_token" value="([^"]+)"', checkout.content.decode())
        self.assertIsNotNone(token_match)
        order_data = {
            'order_token': token_match.group(1),
            'name': 'Test User',
            'mobile': '9876543210',
            'address': '1 Test Street,',
            'quantity': '1',
        }

        first = self.client.post(reverse('Orders', args=[self.product.id]), order_data, follow=True)
        second = self.client.post(reverse('Orders', args=[self.product.id]), order_data, follow=True)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(Order.objects.filter(user=self.normal_user).count(), 1)

    def test_admin_status_update_changes_the_existing_order_only(self):
        order = Order.objects.create(
            user=self.normal_user,
            product_name=self.product.name,
            product_id=self.product.id,
            name='Test User',
            mobile='9876543210',
            location='1 Test Street, ',
            quantity='1',
            price='200.00',
        )
        self.client.force_login(self.superuser)

        response = self.client.post(reverse('update_order', args=[order.order_id]), {'status': 'delivered'})

        self.assertRedirects(response, reverse('admin_orders'))
        order.refresh_from_db()
        self.assertEqual(order.status, 'delivered')
        self.assertEqual(Order.objects.count(), 1)
        status_delivery = NotificationDelivery.objects.get(
            order=order, channel='email', event='delivered'
        )
        self.assertEqual(status_delivery.status, 'pending')

    def test_notification_enqueue_is_idempotent_and_respects_whatsapp_consent(self):
        order = Order.objects.create(
            user=self.normal_user, product_name=self.product.name, product_id=self.product.id,
            name='Test User', mobile='9876543210', location='1 Test Street',
            quantity='1', price='200.00', whatsapp_opt_in=False,
        )
        first = enqueue_order_event(order, 'order_placed')
        second = enqueue_order_event(order, 'order_placed')
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        self.assertEqual(NotificationDelivery.objects.count(), 1)
        self.assertEqual(NotificationDelivery.objects.get().channel, 'email')

    def test_whatsapp_delivery_is_queued_only_after_explicit_consent(self):
        order = Order.objects.create(
            user=self.normal_user, product_name=self.product.name, product_id=self.product.id,
            name='Test User', mobile='9876543210', location='1 Test Street',
            quantity='1', price='200.00', whatsapp_opt_in=True,
        )
        enqueue_order_event(order, 'order_placed')
        self.assertSetEqual(
            set(NotificationDelivery.objects.values_list('channel', flat=True)),
            {'email', 'whatsapp'},
        )

    @override_settings(RESEND_API_KEY='re_test', RESEND_FROM_EMAIL='orders@example.com',
                       NOTIFICATION_SITE_URL='https://example.com')
    @patch('orders.notifications.requests.post')
    def test_email_notification_marks_delivery_sent(self, post):
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {'id': 'email-test-id'}
        order = Order.objects.create(
            user=self.normal_user, product_name=self.product.name, product_id=self.product.id,
            name='Test User', mobile='9876543210', location='1 Test Street',
            quantity='1', price='200.00',
        )
        enqueue_order_event(order, 'order_placed')
        delivery = NotificationDelivery.objects.get(channel='email')
        self.assertTrue(deliver_notification(delivery))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, 'sent')
        self.assertEqual(delivery.provider_message_id, 'email-test-id')
        self.assertEqual(post.call_args.kwargs['json']['to'], ['user@test.com'])

    @override_settings(
        WHATSAPP_CLOUD_ACCESS_TOKEN='meta-test-token',
        WHATSAPP_PHONE_NUMBER_ID='123456789',
        WHATSAPP_ORDER_TEMPLATE='order_update',
        WHATSAPP_TEMPLATE_LANGUAGE='en',
        WHATSAPP_GRAPH_API_VERSION='v22.0',
        ORDER_NOTIFICATION_COUNTRY_CODE='91',
        NOTIFICATION_SITE_URL='https://example.com',
    )
    @patch('orders.notifications.requests.post')
    def test_whatsapp_delivery_uses_opted_in_number_and_template_parameters(self, post):
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {'messages': [{'id': 'wamid-test'}]}
        order = Order.objects.create(
            user=self.normal_user, product_name=self.product.name, product_id=self.product.id,
            name='Test User', mobile='9876543210', location='1 Test Street',
            quantity='1', price='200.00', whatsapp_opt_in=True,
        )
        enqueue_order_event(order, 'order_placed')
        delivery = NotificationDelivery.objects.get(channel='whatsapp')
        self.assertTrue(deliver_notification(delivery))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, 'sent')
        self.assertEqual(delivery.provider_message_id, 'wamid-test')
        self.assertEqual(post.call_args.args[0], 'https://graph.facebook.com/v22.0/123456789/messages')
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['to'], '919876543210')
        self.assertEqual(payload['template']['name'], 'order_update')
        self.assertEqual(
            [item['text'] for item in payload['template']['components'][0]['parameters']],
            [str(order.order_id), 'Pending', '200.00',
             f'https://example.com/orders/confirmation/{order.order_id}/'],
        )

    def test_sms_notification_is_queued_only_after_explicit_consent(self):
        order = Order.objects.create(
            user=self.normal_user, product_name=self.product.name, product_id=self.product.id,
            name='Test User', mobile='9876543210', location='1 Test Street',
            quantity='1', price='200.00', sms_opt_in=True,
        )
        enqueue_order_event(order, 'order_placed')
        self.assertSetEqual(
            set(NotificationDelivery.objects.values_list('channel', flat=True)),
            {'email', 'sms'},
        )

    @override_settings(
        MSG91_AUTH_KEY='msg91-test-key',
        MSG91_SMS_TEMPLATE_ID='approved-template-id',
        ORDER_NOTIFICATION_COUNTRY_CODE='91',
        NOTIFICATION_SITE_URL='https://example.com',
    )
    @patch('orders.notifications.requests.post')
    def test_msg91_sms_delivery_uses_approved_template_variables(self, post):
        post.return_value.raise_for_status.return_value = None
        post.return_value.json.return_value = {'type': 'success', 'message': 'msg91-request-id'}
        order = Order.objects.create(
            user=self.normal_user, product_name=self.product.name, product_id=self.product.id,
            name='Test User', mobile='9876543210', location='1 Test Street',
            quantity='1', price='200.00', sms_opt_in=True,
        )
        enqueue_order_event(order, 'order_placed')
        delivery = NotificationDelivery.objects.get(channel='sms')
        self.assertTrue(deliver_notification(delivery))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, 'sent')
        self.assertEqual(delivery.provider_message_id, 'msg91-request-id')
        self.assertEqual(post.call_args.args[0], 'https://control.msg91.com/api/v5/flow')
        self.assertEqual(post.call_args.kwargs['headers']['authkey'], 'msg91-test-key')
        self.assertEqual(post.call_args.kwargs['json'], {
            'template_id': 'approved-template-id',
            'short_url': '0',
            'recipients': [{
                'mobiles': '919876543210',
                'VAR1': str(order.order_id),
                'VAR2': 'Pending',
                'VAR3': '200.00',
            }],
        })

    @patch('orders.notifications.requests.post')
    def test_failed_notification_is_scheduled_for_retry(self, post):
        import requests
        post.side_effect = requests.Timeout('provider timeout')
        order = Order.objects.create(
            user=self.normal_user, product_name=self.product.name, product_id=self.product.id,
            name='Test User', mobile='9876543210', location='1 Test Street',
            quantity='1', price='200.00',
        )
        enqueue_order_event(order, 'order_placed')
        delivery = NotificationDelivery.objects.get(channel='email')
        self.assertFalse(deliver_notification(delivery))
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, 'pending')
        self.assertEqual(delivery.attempt_count, 1)
        self.assertIsNotNone(delivery.next_attempt_at)

    def test_checkout_renders_manual_address_without_location_sharing(self):
        CustomerAddress.objects.create(
            user=self.normal_user, label='Home', recipient_name='Normal',
            mobile='9876543210', address='12 Main Road', is_default=True,
        )
        self.client.force_login(self.normal_user)
        response = self.client.get(reverse('Checkout_direct', args=[self.product.id, '1']))
        self.assertContains(response, 'manual_address_override')
        self.assertNotContains(response, 'Share my current location')
        self.assertNotContains(response, 'navigator.geolocation')
        self.assertNotContains(response, 'location_latitude')

    def test_checkout_rejects_gps_only_order_payload(self):
        self.client.force_login(self.normal_user)
        response = self.client.post(reverse('Orders', args=[self.product.id]), {
            'name': 'Normal', 'mobile': '9876543210', 'quantity': '1',
            'latitude': '9.310044', 'longitude': '78.994671',
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.filter(user=self.normal_user).exists())

    def test_first_manual_order_saves_default_address_for_future_checkout(self):
        self.client.force_login(self.normal_user)
        response = self.client.post(reverse('Orders', args=[self.product.id]), {
            'name': 'First Order Customer',
            'mobile': '9876543210',
            'address': '12/4 Main Road, Uchipuli, PIN: 623534',
            'quantity': '1',
            'payment_method': 'Cash on Delivery',
            'sms_opt_in': 'yes',
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        saved_order = Order.objects.get(user=self.normal_user)
        self.assertTrue(saved_order.sms_opt_in)
        self.assertTrue(NotificationDelivery.objects.filter(
            order=saved_order, channel='sms', event='order_placed'
        ).exists())
        saved = CustomerAddress.objects.get(user=self.normal_user)
        self.assertTrue(saved.is_default)
        self.assertEqual(saved.recipient_name, 'First Order Customer')
        self.assertEqual(saved.mobile, '9876543210')
        self.assertEqual(saved.address, '12/4 Main Road, Uchipuli, PIN: 623534')

        checkout = self.client.get(reverse('Checkout_direct', args=[self.product.id, '1']))
        self.assertContains(checkout, '12/4 Main Road, Uchipuli, PIN: 623534')
        self.assertContains(checkout, 'Choose a saved delivery address')

    def test_upi_payment_is_rejected_until_it_is_launched(self):
        form = OrderForm(data={
            'name': 'Test Customer',
            'mobile': '9876543210',
            'address': '12 Main Road, Uchipuli',
            'quantity': '1',
            'payment_method': 'UPI / QR Code on Delivery',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('payment_method', form.errors)

    def test_checkout_removes_cut_style_and_displays_delivery_quote(self):
        self.client.force_login(self.normal_user)
        response = self.client.get(reverse('Checkout_direct', args=[self.product.id, '1']))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'delivery_quote_message')
        self.assertNotContains(response, 'Butchery & Cut Style')
        self.assertNotContains(response, 'cutSelector')

    def test_delivery_quote_endpoint_returns_server_calculated_charge(self):
        self.client.force_login(self.normal_user)
        response = self.client.post(
            reverse('delivery_quote_api'),
            data=json.dumps({
                'address': '12/4 Main Road, Uchipuli, Ramanathapuram 623534',
                'quantity': '1.000',
                'product_id': self.product.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['delivery_charge'], '20.00')
        self.assertEqual(response.json()['distance_km'], '1.50')
        self.assertEqual(response.json()['total'], '220.00')

    def test_delivery_quote_endpoint_requires_authentication(self):
        response = self.client.post(
            reverse('delivery_quote_api'),
            data=json.dumps({'address': '12/4 Main Road, Uchipuli'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 401)

    def test_checkout_marks_upi_as_coming_soon_and_posts_cod_field(self):
        self.client.force_login(self.normal_user)
        response = self.client.get(reverse('Checkout_direct', args=[self.product.id, '1']))
        self.assertContains(response, 'name="payment_method"')
        self.assertContains(response, 'Coming soon')
        self.assertContains(response, 'disabled')



@override_settings(
    GOOGLE_MAPS_API_KEY="test-google-maps-key",
    DELIVERY_SHOP_ADDRESS="Lakshmi Broliers, Railway Station Road, Uchipuli, Ramanathapuram, Tamil Nadu 623534, India",
)
class DeliveryPricingServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.config = DeliveryPricingConfig.objects.get_or_create(pk=1)[0]

    def tearDown(self):
        cache.clear()

    @patch("orders.delivery.requests.post")
    def test_google_routes_distance_is_cached_and_uses_minimal_field_mask(self, post):
        response = post.return_value
        response.json.return_value = {"routes": [{"distanceMeters": 1500}]}
        response.raise_for_status.return_value = None

        first = calculate_delivery_quote("12/4 Main Road, Uchipuli, Ramanathapuram 623534", Decimal("200.00"))
        second = calculate_delivery_quote("12/4 Main Road, Uchipuli, Ramanathapuram 623534", Decimal("200.00"))

        self.assertEqual(first["distance_km"], Decimal("1.50"))
        self.assertEqual(first["delivery_charge"], Decimal("20.00"))
        self.assertEqual(second, first)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.kwargs["headers"]["X-Goog-FieldMask"], "routes.distanceMeters")
        self.assertEqual(post.call_args.kwargs["json"]["travelMode"], "DRIVE")

    @patch("orders.delivery.requests.post")
    def test_distance_slab_boundary_uses_next_slab_after_two_km(self, post):
        response = post.return_value
        response.json.return_value = {"routes": [{"distanceMeters": 2001}]}
        response.raise_for_status.return_value = None

        quote = calculate_delivery_quote("Address just over two km", Decimal("200.00"))

        self.assertEqual(quote["distance_km"], Decimal("2.01"))
        self.assertEqual(quote["delivery_charge"], Decimal("30.00"))

    @patch("orders.delivery.requests.post")
    def test_distance_between_twelve_and_twenty_km_requires_manual_fee_confirmation(self, post):
        response = post.return_value
        response.json.return_value = {"routes": [{"distanceMeters": 15000}]}
        response.raise_for_status.return_value = None

        quote = calculate_delivery_quote("Address 15 km away", Decimal("200.00"))

        self.assertEqual(quote["status"], "manual_review")
        self.assertIsNone(quote["delivery_charge"])
        self.assertIn("No automatic delivery rate", quote["review_note"])

    @patch("orders.delivery.requests.post")
    def test_distance_beyond_twenty_km_is_flagged_outside_standard_delivery_radius(self, post):
        response = post.return_value
        response.json.return_value = {"routes": [{"distanceMeters": 21000}]}
        response.raise_for_status.return_value = None

        quote = calculate_delivery_quote("Address 21 km away", Decimal("200.00"))

        self.assertEqual(quote["status"], "manual_review")
        self.assertIsNone(quote["delivery_charge"])
        self.assertIn("beyond the standard 20.00 km", quote["review_note"])

    @patch("orders.delivery.requests.post")
    def test_admin_enabled_free_delivery_respects_minimum_order_value(self, post):
        self.config.free_delivery_enabled = True
        self.config.free_delivery_minimum_order = Decimal("500.00")
        self.config.save()
        response = post.return_value
        response.json.return_value = {"routes": [{"distanceMeters": 3000}]}
        response.raise_for_status.return_value = None

        quote = calculate_delivery_quote("Address 3 km away", Decimal("600.00"))

        self.assertEqual(quote["delivery_charge"], Decimal("0.00"))
        self.assertEqual(quote["status"], "quoted")

    def test_missing_google_maps_key_fails_closed(self):
        from django.test import override_settings
        with override_settings(GOOGLE_MAPS_API_KEY=""):
            with self.assertRaises(Exception):
                calculate_delivery_quote("12 Main Road, Uchipuli", Decimal("200.00"))
