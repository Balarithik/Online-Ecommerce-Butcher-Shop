import json
import uuid
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlencode
from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponseBadRequest, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.cache import never_cache
from django.contrib import messages
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.db import transaction
from django.db.models import F
from orders.forms import OrderForm
from home.models import CustomerAddress, CustomerProfile
from home.forms import CustomerFeedbackForm
from store.models import Products, get_common_price
from .models import Order, Cart, CartItem, OrderItem
from .notifications import enqueue_order_event
from .delivery import calculate_delivery_quote
from .delivery_areas import search_delivery_areas, delivery_charge_for_distance


def get_or_create_cart(request, merge_session_key=None):
    """
    Retrieves or creates a user-scoped or session-scoped cart.
    Ensures that authenticated users get a unique Cart tied to their account.
    Merges session cart into user cart if user just logged in.
    """
    current_session_key = request.session.session_key
    if not current_session_key:
        request.session.save()
        current_session_key = request.session.session_key

    if request.user.is_authenticated:
        with transaction.atomic():
            cart, _ = Cart.objects.get_or_create(user=request.user)
            # Django rotates the session key during login.  Include the key that
            # existed before login so a guest basket follows the customer.
            session_keys = {key for key in (current_session_key, merge_session_key) if key}
            session_carts = Cart.objects.select_for_update().filter(
                session_key__in=session_keys,
                user__isnull=True,
            )
            for session_cart in session_carts:
                for item in session_cart.items.select_related('product'):
                    existing_item = CartItem.objects.filter(cart=cart, product=item.product).first()
                    if existing_item:
                        existing_item.quantity = (
                            existing_item.quantity + item.quantity
                        ).quantize(Decimal('0.001'))
                        existing_item.save(update_fields=['quantity'])
                    else:
                        item.cart = cart
                        item.save(update_fields=['cart'])
                session_cart.delete()
        return cart

    cart, _ = Cart.objects.get_or_create(
        session_key=current_session_key,
        user__isnull=True,
    )
    return cart


def _cart_quantity(value):
    try:
        quantity = Decimal(str(value)).quantize(Decimal('0.001'))
    except (ArithmeticError, ValueError, TypeError):
        raise ValueError
    if not quantity.is_finite() or not Decimal('0.250') <= quantity <= Decimal('100.000'):
        raise ValueError
    return quantity


def _login_redirect(request, target_path):
    messages.info(request, "Please sign in or create an account to place your order.")
    return redirect(f"{reverse('customer_login')}?{urlencode({'next': target_path})}")


def _format_cart_response(cart):
    items_data = []
    items = cart.items.select_related('product').all()
    for item in items:
        prod = item.product
        image_url = prod.image1.url if prod.image1 else 'https://images.unsplash.com/photo-1587593810167-a84920ea0781?w=200'
        items_data.append({
            'id': prod.id,
            'cart_item_id': item.id,
            'name': prod.name,
            'price': float(get_common_price()),
            'image': image_url,
            'qty': float(item.quantity),
            'cut_preference': item.cut_preference,
            'delivery_slot': item.delivery_slot,
            'subtotal': float(item.subtotal),
        })

    return {
        'items': items_data,
        'count': len(items_data),
        'total': float(cart.total_price()),
    }


@never_cache
def cart_data_api(request):
    cart = get_or_create_cart(request)
    return JsonResponse(_format_cart_response(cart))


@require_POST
def cart_add_api(request):
    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    product_id = data.get('product_id') or data.get('id')
    if not product_id:
        return JsonResponse({'error': 'Product ID is required.'}, status=400)

    product = get_object_or_404(Products, id=product_id, is_available=True)
    try:
        qty_val = _cart_quantity(data.get('qty', 1))
    except ValueError:
        return JsonResponse({'error': 'Quantity must be between 0.250 and 100 kg.'}, status=400)
    cut_pref = data.get('cut_preference', 'Curry Cut (Medium)').strip()
    del_slot = data.get('delivery_slot', 'Express Delivery (45-60 Mins)').strip()

    cart = get_or_create_cart(request)
    cart_item, created = CartItem.objects.get_or_create(
        cart=cart,
        product=product,
        defaults={
            'quantity': qty_val,
            'cut_preference': cut_pref,
            'delivery_slot': del_slot
        }
    )
    if not created:
        cart_item.quantity = (cart_item.quantity + qty_val).quantize(Decimal('0.001'))
        if cut_pref:
            cart_item.cut_preference = cut_pref
        if del_slot:
            cart_item.delivery_slot = del_slot
        cart_item.save()

    return JsonResponse(_format_cart_response(cart))


@require_POST
def cart_update_api(request):
    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    product_id = data.get('product_id') or data.get('id')
    if not product_id:
        return JsonResponse({'error': 'Product ID is required.'}, status=400)
    delta = data.get('delta')
    qty = data.get('qty')

    cart = get_or_create_cart(request)
    cart_item = CartItem.objects.filter(cart=cart, product_id=product_id).first()

    if cart_item:
        try:
            if delta is not None:
                new_qty = cart_item.quantity + Decimal(str(delta))
            elif qty is not None:
                new_qty = Decimal(str(qty))
            else:
                new_qty = cart_item.quantity
        except (ArithmeticError, ValueError, TypeError):
            return JsonResponse({'error': 'Quantity must be a valid number.'}, status=400)

        if not new_qty.is_finite():
            return JsonResponse({'error': 'Quantity must be a finite number.'}, status=400)

        if new_qty < Decimal('0.250'):
            cart_item.delete()
        else:
            try:
                cart_item.quantity = _cart_quantity(new_qty)
            except ValueError:
                return JsonResponse({'error': 'Quantity must be between 0.250 and 100 kg.'}, status=400)
            cart_item.save()

    return JsonResponse(_format_cart_response(cart))


@require_POST
def cart_remove_api(request):
    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    product_id = data.get('product_id') or data.get('id')
    cart = get_or_create_cart(request)
    CartItem.objects.filter(cart=cart, product_id=product_id).delete()
    return JsonResponse(_format_cart_response(cart))


@require_POST
def cart_clear_api(request):
    cart = get_or_create_cart(request)
    cart.items.all().delete()
    return JsonResponse(_format_cart_response(cart))


def cart_view(request):
    cart = get_or_create_cart(request)
    cart_items = cart.items.select_related('product').all()
    products = Products.objects.filter(is_available=True)
    return render(request, 'orders/cart.html', {
        'cart': cart,
        'cart_items': cart_items,
        'products': products,
        'delivery_area_suggestions_url': reverse('delivery_area_suggestions_api'),
    })


def is_first_order_customer(user):
    """Return whether this customer has never successfully placed an order."""
    if not user or not user.is_authenticated:
        return False
    profile = CustomerProfile.objects.filter(user=user).only("number_of_orders").first()
    if profile and profile.number_of_orders > 0:
        return False
    # The order query also covers accounts created before the profile counter existed.
    return not Order.objects.filter(user=user).exists()


def _checkout_subtotal(request, product_id=None, quantity=Decimal("1.000")):
    cart = get_or_create_cart(request)
    cart_items = list(cart.items.select_related("product").filter(product__is_available=True))
    if cart_items:
        subtotal = sum((item.subtotal for item in cart_items), Decimal("0.00"))
    else:
        product = get_object_or_404(Products, id=product_id, is_available=True)
        subtotal = (get_common_price() * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return cart, cart_items, subtotal


@require_POST
def delivery_quote_api(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Please sign in to calculate delivery."}, status=401)
    try:
        try:
            data = json.loads(request.body or "{}")
        except (TypeError, ValueError):
            data = request.POST
        village_city = str(data.get("village_city", "")).strip()
        if not village_city:
            return JsonResponse({"error": "Enter your village or city."}, status=400)
        quantity = _cart_quantity(data.get("quantity", "1"))
        product_id = data.get("product_id")
        _, _, subtotal = _checkout_subtotal(request, product_id, quantity)
        quote = calculate_delivery_quote(village_city, subtotal)
        if is_first_order_customer(request.user):
            quote["delivery_charge"] = Decimal("0.00")
            quote["message"] = "Welcome! Free delivery is applied to your first order."
    except ValueError as exc:
        return JsonResponse({"error": str(exc) or "Invalid quantity."}, status=400)

    charge = quote["delivery_charge"]
    total = (subtotal + charge).quantize(Decimal("0.01"))
    return JsonResponse({
        "distance_km": str(quote["distance_km"]) if quote.get("distance_km") is not None else None,
        "village": quote.get("village", village_city),
        "delivery_charge": str(charge),
        "subtotal": str(subtotal),
        "total": str(total),
        "status": "quoted",
        "review_note": "",
        "message": quote["message"],
    })



@require_GET
@never_cache
def delivery_area_suggestions_api(request):
    """Return matching serviceable villages for checkout autocomplete."""
    query = request.GET.get("q", "")
    results = []
    for area in search_delivery_areas(query, limit=12):
        charge = delivery_charge_for_distance(area["distance_km"])
        results.append({
            "name": area["name"],
            "distance_km": str(area["distance_km"].normalize()),
            "delivery_charge": str(charge),
            "label": f'~{area["distance_km"].normalize()} km · ₹{charge:.0f}',
        })
    return JsonResponse({"results": results})


def Checkout(request, product_id=None, qty='1'):
    # REQUIRE SIGN IN TO ORDER (Requirement 4)
    if not request.user.is_authenticated:
        return _login_redirect(request, request.get_full_path())

    cart = get_or_create_cart(request)

    if product_id is None:
        cart_items = cart.items.select_related('product').filter(product__is_available=True)
        if cart_items.exists():
            first_item = cart_items.first()
            product = first_item.product
            qty = str(first_item.quantity)
        else:
            first_product = Products.objects.filter(is_available=True).first()
            if not first_product:
                messages.info(request, "No products are currently available.")
                return redirect('products')
            return redirect('Checkout', product_id=first_product.id, qty='1')
    else:
        product = get_object_or_404(Products, id=product_id, is_available=True)

    initial_data = {'quantity': qty}
    saved_addresses = request.user.saved_addresses.all()
    selected_address = None
    
    profile = CustomerProfile.objects.filter(user=request.user).first()
    initial_data['name'] = request.user.get_full_name() or (profile.mobile if profile else '')
    if profile and profile.mobile:
        initial_data['mobile'] = profile.mobile

    requested_address_id = request.GET.get('address_id')
    if requested_address_id:
        selected_address = saved_addresses.filter(pk=requested_address_id).first()
    if selected_address is None:
        selected_address = saved_addresses.filter(is_default=True).first() or saved_addresses.first()
    if selected_address:
        initial_data['name'] = selected_address.recipient_name
        initial_data['mobile'] = selected_address.mobile
        initial_data['address'] = selected_address.formatted_address
        initial_data['village_city'] = selected_address.village_city
    else:
        last_order = Order.objects.filter(user=request.user).order_by('-order_id').first()
        if last_order:
            initial_data['mobile'] = initial_data.get('mobile') or last_order.mobile
            initial_data['address'] = last_order.location
            initial_data['cut_preference'] = last_order.cut_preference
            initial_data['delivery_slot'] = last_order.delivery_slot

    form = OrderForm(initial=initial_data)
    available_products = Products.objects.filter(is_available=True).exclude(id=product.id)[:4]

    return render(request, 'orders/checkout.html', {
        'product': product,
        'form': form,
        'qty': qty,
        'available_products': available_products,
        'saved_addresses': saved_addresses,
        'selected_address': selected_address,
        'cart': cart,
        'order_token': uuid.uuid4(),
        'delivery_quote_url': reverse('delivery_quote_api'),
                'delivery_area_suggestions_url': reverse('delivery_area_suggestions_api'),
    })


@require_POST
def Orders(request, product_id):
    # REQUIRE SIGN IN TO ORDER (Requirement 4)
    if not request.user.is_authenticated:
        target_path = reverse('Checkout_direct', kwargs={'product_id': product_id, 'qty': request.POST.get('quantity', '1')})
        return _login_redirect(request, target_path)

    selected_address = None
    order_data = request.POST.copy()
    saved_address_id = order_data.get('saved_address_id')
    if saved_address_id:
        selected_address = get_object_or_404(
            request.user.saved_addresses,
            pk=saved_address_id,
        )
        order_data['name'] = selected_address.recipient_name
        order_data['mobile'] = selected_address.mobile
        order_data['address'] = selected_address.formatted_address
        order_data['village_city'] = selected_address.village_city
    elif request.user.saved_addresses.exists() and not order_data.get('address'):
        return HttpResponseBadRequest("Choose a saved address or enter a manual delivery address.")

    form = OrderForm(order_data)
    if form.is_valid():
        name = form.cleaned_data.get('name', '').strip()
        mobile = form.cleaned_data.get('mobile', '').strip()
        location = form.cleaned_data.get('address', '').strip()
        village_city = form.cleaned_data.get('village_city', '').strip()
        instructions = form.cleaned_data.get('instructions', '').strip()
        quantity = form.cleaned_data.get('quantity', Decimal('1.000'))
        delivery_slot = form.cleaned_data.get('delivery_slot', 'Express Delivery (45-60 Mins)')
        cut_preference = form.cleaned_data.get('cut_preference') or 'Curry Cut (Medium)'
        payment_method = form.cleaned_data.get('payment_method', 'Cash on Delivery')
        
        product = Products.objects.filter(id=product_id, is_available=True).first()
        if product is None:
            return HttpResponseBadRequest("This product is no longer available.")
        
        product_name = product.name
        price = (get_common_price() * quantity).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        cart, cart_items, delivery_subtotal = _checkout_subtotal(request, product_id, quantity)
        try:
            delivery_quote = calculate_delivery_quote(village_city, delivery_subtotal)
        except ValueError as exc:
            messages.error(request, str(exc))
            saved_addresses = request.user.saved_addresses.all()
            if saved_address_id:
                selected_address = saved_addresses.filter(pk=saved_address_id).first()
            return render(request, 'orders/checkout.html', {
                'product': product,
                'form': form,
                'qty': request.POST.get('quantity', '1'),
                'saved_addresses': saved_addresses,
                'selected_address': selected_address,
                'order_token': request.POST.get('order_token', uuid.uuid4()),
                'delivery_quote_url': reverse('delivery_quote_api'),
                'delivery_area_suggestions_url': reverse('delivery_area_suggestions_api'),
            }, status=400)

        raw_token = request.POST.get('order_token', '')
        try:
            order_token = uuid.UUID(raw_token) if raw_token else None
        except (TypeError, ValueError, AttributeError):
            return HttpResponseBadRequest("The checkout session is invalid. Please try again.")

        order_defaults = {
            'user': request.user,
            'product_name': product_name,
            'name': name,
            'mobile': mobile,
            'location': location,
            'delivery_city': village_city,
            'instructions': instructions,
            'delivery_slot': delivery_slot,
            'cut_preference': cut_preference,
            'payment_method': payment_method,
            'product_id': product_id,
            'quantity': quantity,
            'price': price,
            'delivery_distance_km': delivery_quote['distance_km'],
            'delivery_charge': delivery_quote['delivery_charge'],
            'delivery_pricing_status': delivery_quote['status'],
            'delivery_review_note': delivery_quote['review_note'],
            'status': 'pending',
            'sms_opt_in': True,
        }
        with transaction.atomic():
            # Lock the customer's order counter so simultaneous first checkouts
            # cannot both receive the one-time free-delivery benefit.
            profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
            profile = CustomerProfile.objects.select_for_update().get(pk=profile.pk)
            is_first_order = (
                profile.number_of_orders == 0
                and not Order.objects.filter(user=request.user).exists()
            )
            if is_first_order:
                order_defaults["delivery_charge"] = Decimal("0.00")
                order_defaults["delivery_pricing_status"] = "quoted"
                order_defaults["delivery_review_note"] = ""

            if order_token:
                order, created = Order.objects.get_or_create(
                    placement_token=order_token,
                    defaults=order_defaults,
                )
                if order.user_id != request.user.id:
                    return HttpResponseBadRequest("The checkout session is invalid. Please try again.")
            else:
                order = Order.objects.create(**order_defaults)
                created = True

            if created:
                # Update the aggregate at the point the order is committed, not
                # when the confirmation page is viewed/refreshed.
                CustomerProfile.objects.filter(pk=profile.pk).update(
                    number_of_orders=F('number_of_orders') + 1
                )
                if cart_items:
                    for c_item in cart_items:
                        OrderItem.objects.create(
                            order=order,
                            product=c_item.product,
                            product_name=c_item.product.name,
                            quantity=c_item.quantity,
                            price=c_item.subtotal,
                            cut_preference=c_item.cut_preference,
                        )
                    total_p = sum((ci.subtotal for ci in cart_items), Decimal('0.00'))
                    order.price = total_p
                    order.save(update_fields=['price'])
                else:
                    OrderItem.objects.create(
                        order=order,
                        product=product,
                        product_name=product_name,
                        quantity=quantity,
                        price=price,
                        cut_preference=cut_preference,
                    )

                # A successful checkout consumes the cart. Clear it even if it
                # contained only unavailable products, which are excluded from
                # the order snapshot above.
                cart.items.all().delete()

                # Save the customer's first manually entered delivery address for future checkouts.
                if not selected_address and location and not request.user.saved_addresses.exists():
                    CustomerAddress.objects.create(
                        user=request.user,
                        label='Home',
                        recipient_name=name,
                        mobile=mobile,
                        address=location,
                        village_city=village_city,
                        is_default=True,
                    )

                enqueue_order_event(order, 'order_placed')

        # Save session data for reference
        request.session['customer_name'] = name
        request.session['customer_phone'] = mobile
        request.session['customer_address'] = location
        request.session['last_order_id'] = order.order_id

        return redirect('order_confirmation', order_id=order.order_id)

    product = get_object_or_404(Products, id=product_id, is_available=True)
    saved_addresses = request.user.saved_addresses.all()
    if saved_address_id:
        selected_address = saved_addresses.filter(pk=saved_address_id).first()
    return render(request, 'orders/checkout.html', {
        'product': product,
        'form': form,
        'qty': request.POST.get('quantity', '1'),
        'saved_addresses': saved_addresses,
        'selected_address': selected_address,
        'order_token': request.POST.get('order_token', uuid.uuid4()),
        'delivery_quote_url': reverse('delivery_quote_api'),
                'delivery_area_suggestions_url': reverse('delivery_area_suggestions_api'),
    }, status=400)


def my_orders(request):
    if not request.user.is_authenticated:
        messages.info(request, "Please sign in to view your orders.")
        return redirect(f"{reverse('customer_login')}?next={reverse('my_orders')}")

    orders = Order.objects.filter(user=request.user).order_by('-order_id')
    user = CustomerProfile.objects.filter(user=request.user).first()
    return render(request, 'orders/my_orders.html', {
        'orders': orders,
        'user': user,
    })


def order_confirmation_view(request, order_id):
    if not request.user.is_authenticated:
        messages.info(request, "Please sign in to view order details.")
        return redirect(f"{reverse('customer_login')}?next={reverse('order_confirmation', kwargs={'order_id': order_id})}")

    order = get_object_or_404(Order, order_id=order_id, user=request.user)
    user = CustomerProfile.objects.filter(user=request.user).first()
    items = order.get_items()
    return render(request, 'orders/order_confirmation.html', {
        'order': order,
        'order_id': order.order_id,
        'name': order.name,
        'mobile': order.mobile,
        'location': order.location,
        'instructions': order.instructions,
        'delivery_slot': order.delivery_slot,
        'cut_preference': order.cut_preference,
        'payment_method': order.payment_method,
        'quantity': order.quantity,
        'price': order.price,
        'items': items,
        'feedback_form': CustomerFeedbackForm(initial={'category': 'ordering'}),
        'feedback_next': reverse('order_confirmation', kwargs={'order_id': order.order_id}),
        'feedback_heading': 'How was your ordering experience?',
        'feedback_description': 'Your feedback helps us make ordering from Lakshmi Broliers easier and better.',
    })
