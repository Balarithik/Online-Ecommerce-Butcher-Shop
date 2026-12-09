"""SMS-only, database-backed customer order notifications."""
import logging
from datetime import timedelta

import requests
from django.conf import settings
from django.utils import timezone

from .models import NotificationDelivery
from admin_dashboard.service_control import reserve_request, record_result

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 6
BACKOFF_MINUTES = (1, 5, 15, 60, 180, 360)


def enqueue_order_event(order, event):
    """Queue one SMS per order event when SMS updates are enabled."""
    if not order.sms_opt_in or not order.mobile:
        return []
    delivery, created = NotificationDelivery.objects.get_or_create(
        order=order, event=event, channel="sms",
        defaults={"recipient": order.mobile, "status": "pending"},
    )
    return [delivery.pk] if created else []


def _send_sms(delivery):
    """Send a DLT-approved transactional SMS through MSG91 Flow API."""
    if not settings.MSG91_AUTH_KEY or not settings.MSG91_SMS_TEMPLATE_ID:
        raise RuntimeError("MSG91_AUTH_KEY and MSG91_SMS_TEMPLATE_ID must be configured")

    digits = "".join(ch for ch in delivery.recipient if ch.isdigit())
    if len(digits) == 10:
        digits = settings.ORDER_NOTIFICATION_COUNTRY_CODE + digits
    if not 10 <= len(digits) <= 15:
        raise RuntimeError("Customer mobile number is invalid for SMS")

    reserve_request("sms", "send_order_sms", essential=True)
    response = requests.post(
        "https://control.msg91.com/api/v5/flow",
        headers={
            "accept": "application/json",
            "authkey": settings.MSG91_AUTH_KEY,
            "content-type": "application/json",
        },
        json={
            "template_id": settings.MSG91_SMS_TEMPLATE_ID,
            "short_url": "0",
            "recipients": [{
                "mobiles": digits,
                "VAR1": str(delivery.order_id),
                "VAR2": delivery.order.get_status_display(),
                "VAR3": str(delivery.order.price),
            }],
        },
        timeout=15,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("type") != "success" or payload.get("hasError") is True:
        reason = payload.get("message") or payload.get("errors") or "MSG91 rejected the SMS request"
        raise RuntimeError(f"MSG91 SMS error: {reason}")
    delivery.provider_message_id = str(payload.get("message", ""))



def deliver_notification(delivery):
    """Attempt SMS delivery and persist bounded retry state."""
    if delivery.channel != "sms":
        delivery.status = "failed"
        delivery.last_error = "Unsupported notification channel; only SMS is enabled."
        delivery.next_attempt_at = None
        delivery.save(update_fields=["status", "last_error", "next_attempt_at", "updated_at"])
        return False
    try:
        _send_sms(delivery)
    except (requests.RequestException, RuntimeError, ValueError) as exc:
        record_result("sms", "order_notification_sms", False, str(exc)[:255])
        delivery.attempt_count += 1
        delivery.last_error = str(exc)[:1000]
        if delivery.attempt_count >= MAX_ATTEMPTS:
            delivery.status = "failed"
            delivery.next_attempt_at = None
        else:
            delivery.status = "pending"
            delay = BACKOFF_MINUTES[min(delivery.attempt_count - 1, len(BACKOFF_MINUTES) - 1)]
            delivery.next_attempt_at = timezone.now() + timedelta(minutes=delay)
        delivery.save(update_fields=["attempt_count", "last_error", "status", "next_attempt_at", "updated_at"])
        logger.warning("SMS notification %s failed: %s", delivery.pk, delivery.last_error)
        return False
    record_result("sms", "order_notification_sms", True)
    delivery.status = "sent"
    delivery.attempt_count += 1
    delivery.sent_at = timezone.now()
    delivery.last_error = ""
    delivery.next_attempt_at = None
    delivery.save(update_fields=["status", "attempt_count", "sent_at", "last_error", "next_attempt_at", "provider_message_id", "updated_at"])
    return True
