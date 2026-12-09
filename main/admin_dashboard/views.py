# Create your views here.
import logging
import requests
import uuid
from decimal import Decimal, InvalidOperation

import cloudinary.uploader
from cloudinary.exceptions import Error as CloudinaryError
from django.core.files.uploadedfile import UploadedFile
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import JsonResponse
from django.shortcuts import render, redirect, HttpResponse, get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.db.models import Sum, Count, Avg, Q, Case, When, Value, IntegerField
from django.conf import settings
from django.contrib.auth.models import User
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.cache import never_cache
from PIL import Image, UnidentifiedImageError
from store.models import Products, StorePricing
from orders.models import Order, NotificationDelivery
from home.models import CustomerFeedback
from orders.notifications import enqueue_order_event
from .forms import CloudinaryProductForm
from .models import ExternalServiceControl, ExternalServiceEvent
from .service_control import ensure_service_controls, service_snapshot


logger = logging.getLogger(__name__)
MAX_PRODUCT_IMAGE_SIZE = 5 * 1024 * 1024
ALLOWED_PRODUCT_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


def _product_form_context(form, product=None):
    image_uploads = []
    for number in range(1, 5):
        field_name = f"image{number}"
        public_id = form[f"{field_name}_public_id"].value() or ""
        image_url = ""
        if public_id and settings.CLOUDINARY_CLOUD_NAME:
            image_url = (
                f"https://res.cloudinary.com/{settings.CLOUDINARY_CLOUD_NAME}"
                f"/image/upload/{public_id}"
            )
        elif product and getattr(product, field_name):
            image_url = getattr(product, field_name).url
        image_uploads.append({
            "number": number,
            "public_id": public_id,
            "image_url": image_url,
        })

    return {
        "form": form,
        "product": product,
        "cloudinary_cloud_name": settings.CLOUDINARY_CLOUD_NAME,
        "cloudinary_upload_configured": settings.CLOUDINARY_UPLOAD_CONFIGURED,
        "cloudinary_upload_url": reverse("upload_product_image"),
        "image_uploads": image_uploads,
    }


def _assign_cloudinary_images(form, product):
    for number in range(1, 5):
        public_id = form.cleaned_data[f"image{number}_public_id"]
        setattr(product, f"image{number}", public_id or None)


def _validate_product_image(uploaded_file: UploadedFile):
    if uploaded_file.size > MAX_PRODUCT_IMAGE_SIZE:
        return "Choose an image up to 5 MB."

    try:
        with Image.open(uploaded_file) as image:
            if image.format not in ALLOWED_PRODUCT_IMAGE_FORMATS:
                return "Choose a JPG, PNG, or WebP image."
            image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return "The selected file is not a valid image."
    finally:
        uploaded_file.seek(0)

    return None


@login_required(login_url="/admin_login/")
@user_passes_test(lambda user: user.is_superuser, login_url="/admin_login/")
@require_POST
def upload_product_image(request):
    if not settings.CLOUDINARY_UPLOAD_CONFIGURED:
        return JsonResponse(
            {"error": "Cloudinary uploads are not configured. Check the cloud name, API key, and API secret."},
            status=503,
        )

    uploaded_file = request.FILES.get("image")
    if not uploaded_file:
        return JsonResponse({"error": "Choose an image to upload."}, status=400)

    validation_error = _validate_product_image(uploaded_file)
    if validation_error:
        return JsonResponse({"error": validation_error}, status=400)

    public_id = f"products_images/{uuid.uuid4().hex}"
    from .service_control import reserve_request, record_result, ServicePaused
    try:
        reserve_request('cloudinary', 'upload_product_image', essential=False)
        result = cloudinary.uploader.upload(
            uploaded_file,
            public_id=public_id,
            overwrite=False,
            resource_type="image",
            timeout=30,
        )
        record_result('cloudinary', 'upload_product_image', True)
    except (CloudinaryError, ServicePaused) as error:
        record_result('cloudinary', 'upload_product_image', False, str(error)[:255])
        error_message = str(error)
        for sensitive_value in (
            settings.CLOUDINARY_API_KEY,
            settings.CLOUDINARY_API_SECRET,
            settings.CLOUDINARY_URL,
        ):
            if sensitive_value:
                error_message = error_message.replace(sensitive_value, "[redacted]")
        logger.error("Cloudinary failed to upload product image %s: %s", public_id, error_message)
        return JsonResponse(
            {"error": f"Cloudinary rejected the upload: {error_message}"},
            status=502,
        )

    returned_public_id = result.get("public_id")
    secure_url = result.get("secure_url")
    if returned_public_id != public_id or not secure_url:
        logger.error("Cloudinary returned an unexpected product image response.")
        return JsonResponse({"error": "Cloudinary returned an invalid image response."}, status=502)

    return JsonResponse({"public_id": returned_public_id, "secure_url": secure_url})


@never_cache
@ensure_csrf_cookie
def admin_login(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        user = authenticate(request, username=username, password=password)
        if user is not None and user.is_superuser:
            login(request, user)
            next_url = request.POST.get("next") or request.GET.get("next")
            if not next_url or not next_url.startswith('/') or next_url.startswith('//'):
                next_url = "admin_dashboard"
            return redirect(next_url)
        else:
            messages.error(request, "Invalid credentials or not an administrator.")
    return render(request, "admin/admin_login.html", {
        "next_url": request.POST.get("next") or request.GET.get("next", ""),
    })


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def admin_dashboard(request):
    products = Products.objects.all()
    orders = Order.objects.all().order_by('-order_id')
    total_products = products.count()
    total_orders = orders.count()
    orders_delivered = orders.filter(status='delivered').count()
    orders_pending = orders.filter(status__in=['pending', 'preparing', 'out_for_delivery']).count()
    orders_cancelled = orders.filter(status='cancelled').count()
    delivered_revenue = orders.filter(status='delivered').aggregate(total=Sum('price'))['total'] or 0
    total_order_value = orders.exclude(status='cancelled').aggregate(total=Sum('price'))['total'] or 0
    total_customers = User.objects.filter(is_superuser=False).count()

    # Express vs Regular count
    express_orders = orders.filter(delivery_slot__icontains='Express').count()

    return render(request, "admin/admin_dashboard.html", {
        'total_products': total_products,
        'available_products': products.filter(is_available=True).count(),
        'unavailable_products': products.filter(is_available=False).count(),
        'total_orders': total_orders,
        'orders_delivered': orders_delivered,
        'orders_pending': orders_pending,
        'orders_cancelled': orders_cancelled,
        'delivered_revenue': delivered_revenue,
        'total_order_value': total_order_value,
        'total_customers': total_customers,
        'express_orders': express_orders,
        'recent_orders': orders[:10],
    })


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def admin_product(request):
    if request.method == "POST":
        raw_price = (request.POST.get("common_price") or "").strip()
        try:
            common_price = Decimal(raw_price)
            if not common_price.is_finite() or common_price <= 0 or common_price > Decimal("1000000"):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            messages.error(request, "Enter a valid common price greater than ₹0 and not above ₹10,00,000.")
            return redirect("admin_products")
        StorePricing.objects.update_or_create(pk=1, defaults={"common_price": common_price.quantize(Decimal("0.01"))})
        messages.success(request, f"Common product price updated to ₹{common_price:,.2f} per kg.")
        return redirect("admin_products")

    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()

    products = Products.objects.all().order_by('name')

    if query:
        products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
    if status_filter == 'available':
        products = products.filter(is_available=True)
    elif status_filter == 'unavailable':
        products = products.filter(is_available=False)

    return render(request, "admin/products.html", {
        'products': products,
        'total_products': Products.objects.count(),
        'available_products': Products.objects.filter(is_available=True).count(),
        'unavailable_products': Products.objects.filter(is_available=False).count(),
        'query': query,
        'status_filter': status_filter,
        'common_price': StorePricing.get_common_price(),
    })


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
@require_POST
def toggle_product_availability(request, product_id):
    product = get_object_or_404(Products, id=product_id)
    requested_state = request.POST.get("is_available")
    if requested_state in {"true", "false"}:
        product.is_available = requested_state == "true"
    else:
        product.is_available = not product.is_available
    product.save(update_fields=["is_available"])
    messages.success(request, f"Updated stock status for '{product.name}'.")
    return redirect('admin_products')


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def admin_orders(request):
    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()

    orders = Order.objects.all().order_by(
        Case(
            When(status='pending', then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        ),
        '-order_id',
    )

    if query:
        orders = orders.filter(
            Q(name__icontains=query) |
            Q(mobile__icontains=query) |
            Q(location__icontains=query) |
            Q(product_name__icontains=query) |
            Q(order_id__icontains=query)
        )

    if status_filter:
        orders = orders.filter(status=status_filter)

    all_orders = Order.objects.all()

    return render(request, "admin/orders.html", {
        'orders': orders,
        'total_orders': all_orders.count(),
        'pending_orders': all_orders.filter(status__in=['pending', 'preparing']).count(),
        'out_for_delivery_orders': all_orders.filter(status='out_for_delivery').count(),
        'delivered_orders': all_orders.filter(status='delivered').count(),
        'cancelled_orders': all_orders.filter(status='cancelled').count(),
        'query': query,
        'status_filter': status_filter,
    })


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def admin_notifications(request):
    deliveries = NotificationDelivery.objects.select_related("order").all()
    channel = request.GET.get("channel", "").strip()
    status = request.GET.get("status", "").strip()
    event = request.GET.get("event", "").strip()
    query = request.GET.get("q", "").strip()

    valid_channels = {choice[0] for choice in NotificationDelivery.CHANNEL_CHOICES}
    valid_statuses = {choice[0] for choice in NotificationDelivery.STATUS_CHOICES}
    valid_events = {choice[0] for choice in NotificationDelivery.EVENT_CHOICES}
    if channel in valid_channels:
        deliveries = deliveries.filter(channel=channel)
    if status in valid_statuses:
        deliveries = deliveries.filter(status=status)
    if event in valid_events:
        deliveries = deliveries.filter(event=event)
    if query:
        deliveries = deliveries.filter(
            Q(recipient__icontains=query) |
            Q(order__order_id__icontains=query) |
            Q(provider_message_id__icontains=query)
        )

    return render(request, "admin/notifications.html", {
        "deliveries": deliveries[:250],
        "total_deliveries": NotificationDelivery.objects.count(),
        "pending_count": NotificationDelivery.objects.filter(status="pending").count(),
        "failed_count": NotificationDelivery.objects.filter(status="failed").count(),
        "sent_count": NotificationDelivery.objects.filter(status="sent").count(),
        "channel": channel,
        "status": status,
        "event": event,
        "query": query,
        "channel_choices": NotificationDelivery.CHANNEL_CHOICES,
        "status_choices": NotificationDelivery.STATUS_CHOICES,
        "event_choices": NotificationDelivery.EVENT_CHOICES,
    })


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def admin_feedback(request):
    feedback = CustomerFeedback.objects.select_related("user").all()
    category = request.GET.get("category", "").strip()
    rating = request.GET.get("rating", "").strip()
    query = request.GET.get("q", "").strip()

    valid_categories = {choice[0] for choice in CustomerFeedback.CATEGORY_CHOICES}
    if category in valid_categories:
        feedback = feedback.filter(category=category)
    if rating in {"1", "2", "3", "4", "5"}:
        feedback = feedback.filter(rating=int(rating))
    if query:
        feedback = feedback.filter(
            Q(message__icontains=query)
            | Q(contact_email__icontains=query)
            | Q(user__username__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
        )

    total_feedback = CustomerFeedback.objects.count()
    average_rating = CustomerFeedback.objects.aggregate(value=Avg("rating"))["value"]
    positive_feedback = CustomerFeedback.objects.filter(rating__gte=4).count()
    category_counts = {
        value: CustomerFeedback.objects.filter(category=value).count()
        for value, _label in CustomerFeedback.CATEGORY_CHOICES
    }

    from django.core.paginator import Paginator
    page_obj = Paginator(feedback, 25).get_page(request.GET.get("page"))

    return render(request, "admin/feedback.html", {
        "feedback_page": page_obj,
        "total_feedback": total_feedback,
        "average_rating": average_rating,
        "positive_feedback": positive_feedback,
        "category_counts": category_counts,
        "category_choices": CustomerFeedback.CATEGORY_CHOICES,
        "category": category,
        "rating": rating,
        "query": query,
    })


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def admin_customers(request):
    query = request.GET.get('q', '').strip()
    customers = User.objects.filter(is_superuser=False).annotate(order_count=Count('orders')).order_by('-date_joined')

    if query:
        customers = customers.filter(
            Q(username__icontains=query) |
            Q(first_name__icontains=query) |
            Q(email__icontains=query)
        )

    return render(request, "admin/customers.html", {
        'customers': customers,
        'total_customers': customers.count(),
        'query': query,
    })


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def add_product_modal(request):
    if request.method == "POST":
        if not settings.CLOUDINARY_UPLOAD_CONFIGURED:
            return HttpResponse(
                "Configure CLOUDINARY_URL or CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET before uploading product images.",
                status=503,
            )

        form = CloudinaryProductForm(request.POST)
        if form.is_valid():
            product = form.save(commit=False)
            _assign_cloudinary_images(form, product)
            product.save()
            messages.success(request, f"Product '{product.name}' added successfully.")
            return redirect("admin_products")
        return render(
            request,
            "admin/addnewproductpopup.html",
            _product_form_context(form),
            status=400,
        )

    if request.method == "GET":
        return render(
            request,
            "admin/addnewproductpopup.html",
            _product_form_context(CloudinaryProductForm(initial={"is_available": True})),
        )

    return HttpResponse(f"Invalid request method ({request.method})", status=405)


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def edit_product_modal(request, product_id):
    product = get_object_or_404(Products, id=product_id)

    if request.method == "POST":
        if not settings.CLOUDINARY_UPLOAD_CONFIGURED:
            return HttpResponse(
                "Configure CLOUDINARY_URL or CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET before uploading product images.",
                status=503,
            )

        form = CloudinaryProductForm(request.POST, instance=product)
        if form.is_valid():
            product = form.save(commit=False)
            _assign_cloudinary_images(form, product)
            product.save()
            messages.success(request, f"Product '{product.name}' updated.")
            return redirect('admin_products')
        return render(
            request,
            "admin/editproductpopup.html",
            _product_form_context(form, product),
            status=400,
        )
    else:
        form = CloudinaryProductForm(instance=product)

    return render(
        request,
        "admin/editproductpopup.html",
        _product_form_context(form, product),
    )


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
@require_POST
def delete_product(request, product_id):
    product = get_object_or_404(Products, id=product_id)
    name = product.name
    product.delete()
    messages.success(request, f"Product '{name}' deleted.")
    
    if request.headers.get('HX-Request'):
        return HttpResponse(status=204)
    return redirect('admin_products')


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def update_order(request, order_id):
    order = get_object_or_404(Order, pk=order_id)
    product = None
    if order.product_id:
        try:
            product = Products.objects.get(id=order.product_id)
        except Products.DoesNotExist:
            pass

    if request.method == "POST":
        new_status = request.POST.get("status")
        valid_choices = [choice[0] for choice in Order.status_choices]
        if new_status in valid_choices:
            if order.status != new_status:
                order.status = new_status
                order.save(update_fields=['status'])
                enqueue_order_event(order, new_status)
            messages.success(request, f"Order #{order_id} status updated to {new_status}.")

            redirect_url = request.META.get('HTTP_REFERER') or reverse('admin_orders')
            if request.headers.get('HX-Request'):
                response = HttpResponse(status=204)
                response['HX-Redirect'] = redirect_url
                return response

            return redirect(redirect_url)

    return render(
        request,
        "admin/order_updation.html",
        {
            "order": order,
            "product": product,
            "status_choices": Order.status_choices,
        }
    )


@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
def admin_api_control(request):
    from django.core.paginator import Paginator
    from django.utils import timezone
    ensure_service_controls()
    if request.method == 'POST':
        service = request.POST.get('service', '')
        control = get_object_or_404(ExternalServiceControl, service=service)
        action = request.POST.get('action')
        if action == 'save':
            control.enabled = request.POST.get('enabled') == 'on'
            try:
                control.monthly_free_limit = max(0, min(int(request.POST.get('monthly_free_limit', control.monthly_free_limit)), 100000000))
                control.warning_percent = max(1, min(int(request.POST.get('warning_percent', 70)), 99))
                control.pause_percent = max(control.warning_percent + 1, min(int(request.POST.get('pause_percent', 90)), 100))
            except (TypeError, ValueError):
                messages.error(request, 'Enter valid numeric usage limits and percentages.')
                return redirect('admin_api_control')
            control.allow_essential = request.POST.get('allow_essential') == 'on'
            control.save()
            messages.success(request, f'{control.get_service_display()} settings saved.')
        elif action == 'resume':
            control.enabled = True
            control.paused_automatically = False
            control.pause_reason = ''
            control.last_alert_level = 0
            control.save()
            messages.success(request, f'{control.get_service_display()} resumed by administrator.')
        return redirect('admin_api_control')
    controls = service_snapshot()
    events = ExternalServiceEvent.objects.all()[:100]
    today = timezone.localdate()
    return render(request, 'admin/api_control.html', {
        'controls': controls, 'events': events, 'today': today,
        'total_requests': sum(item.usage_count for item in controls),
        'blocked_requests': ExternalServiceEvent.objects.filter(result='blocked').count(),
    })

@login_required(login_url='/admin_login/')
@user_passes_test(lambda u: u.is_superuser, login_url='/admin_login/')
@require_POST
def admin_api_service_test(request, service):
    import requests
    from admin_dashboard.service_control import reserve_request, record_result, ServicePaused, DEFAULTS
    ensure_service_controls()
    if service not in DEFAULTS:
        messages.error(request, 'This integration has been removed.')
        return redirect('admin_api_control')
    try:
        if service == 'google_maps':
            if not settings.GOOGLE_MAPS_API_KEY:
                raise RuntimeError('GOOGLE_MAPS_API_KEY is not configured.')
            if not settings.DELIVERY_SHOP_ADDRESS:
                raise RuntimeError('DELIVERY_SHOP_ADDRESS is not configured.')
            # Use a real, nearby destination rather than routing the shop to itself.
            # This verifies that Routes API can calculate a useful driving distance.
            payload = {
                'origin': {'address': settings.DELIVERY_SHOP_ADDRESS},
                'destination': {'address': 'Ramanathapuram, Tamil Nadu, India'},
                'travelMode': 'DRIVE',
                'routingPreference': 'TRAFFIC_UNAWARE',
                'regionCode': 'IN',
                'languageCode': 'en-IN',
                'units': 'METRIC',
            }
            response = None
            reserve_request(service, 'manual_connection_test', essential=False)
            response = requests.post(
                'https://routes.googleapis.com/directions/v2:computeRoutes',
                json=payload,
                headers={
                    'Content-Type': 'application/json',
                    'X-Goog-Api-Key': settings.GOOGLE_MAPS_API_KEY,
                    'X-Goog-FieldMask': 'routes.distanceMeters',
                },
                timeout=(3.05, 12),
            )
            response.raise_for_status()
            routes = response.json().get('routes') or []
            distance_meters = routes[0].get('distanceMeters') if routes else None
            healthy = isinstance(distance_meters, (int, float)) and distance_meters > 0
            if not healthy:
                raise RuntimeError('Google Routes API returned no usable driving distance.')
            record_result(service, 'manual_connection_test', True, 'Routes API returned a driving distance to Ramanathapuram.')
            messages.success(request, 'Google Maps Routes API test passed. Driving distance to Ramanathapuram: {:.2f} km.'.format(distance_meters / 1000))
            return redirect('admin_api_control')
        reserve_request(service, 'manual_connection_test', essential=False)
        if service == 'cloudinary':
            import cloudinary.api
            healthy = cloudinary.api.ping().get('status') == 'ok'
        elif service == 'sms':
            if not settings.MSG91_AUTH_KEY:
                raise RuntimeError('MSG91_AUTH_KEY is not configured')
            response = requests.get('https://control.msg91.com/api/balance.php', params={'authkey': settings.MSG91_AUTH_KEY, 'type': 4}, timeout=10)
            response.raise_for_status()
            healthy = response.status_code == 200
        else:
            raise RuntimeError('Unknown service')
        record_result(service, 'manual_connection_test', healthy, 'Provider connection verified.' if healthy else 'Unexpected provider response.')
        messages.success(request, 'Provider connection test passed.' if healthy else 'Provider returned an unexpected response.')
    except (requests.RequestException, RuntimeError, ValueError, ServicePaused) as exc:
        record_result(service, 'manual_connection_test', False, str(exc)[:255])
        messages.error(request, 'Provider test failed: {}'.format(str(exc)[:180]))
    return redirect('admin_api_control')

def admin_api_service_test(request, service):
    import requests
    from admin_dashboard.service_control import reserve_request, record_result, ServicePaused, DEFAULTS
    ensure_service_controls()
    if service not in DEFAULTS:
        messages.error(request, 'This integration has been removed.')
        return redirect('admin_api_control')
    try:
        reserve_request(service, 'manual_connection_test', essential=False)
        if service == 'google_maps':
            response = requests.post('https://routes.googleapis.com/directions/v2:computeRoutes',
                json={'origin': {'address': settings.DELIVERY_SHOP_ADDRESS}, 'destination': {'address': settings.DELIVERY_SHOP_ADDRESS}, 'travelMode': 'DRIVE', 'regionCode': 'IN'},
                headers={'Content-Type': 'application/json', 'X-Goog-Api-Key': settings.GOOGLE_MAPS_API_KEY, 'X-Goog-FieldMask': 'routes.distanceMeters'}, timeout=12)
            response.raise_for_status()
            healthy = bool(response.json().get('routes'))
        elif service == 'cloudinary':
            import cloudinary.api
            healthy = cloudinary.api.ping().get('status') == 'ok'
        elif service == 'sms':
            if not settings.MSG91_AUTH_KEY:
                raise RuntimeError('MSG91_AUTH_KEY is not configured')
            response = requests.get('https://control.msg91.com/api/balance.php', params={'authkey': settings.MSG91_AUTH_KEY, 'type': 4}, timeout=10)
            response.raise_for_status()
            healthy = response.status_code == 200
        else:
            raise RuntimeError('Unknown service')
        record_result(service, 'manual_connection_test', healthy, 'Provider connection verified.' if healthy else 'Unexpected provider response.')
        messages.success(request, 'Provider connection test passed.' if healthy else 'Provider returned an unexpected response.')
    except (requests.RequestException, RuntimeError, ValueError, ServicePaused) as exc:
        record_result(service, 'manual_connection_test', False, str(exc)[:255])
        messages.error(request, 'Provider test failed: {}'.format(str(exc)[:180]))
    return redirect('admin_api_control')
