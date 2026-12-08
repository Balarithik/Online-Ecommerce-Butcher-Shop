"""Central request gate and usage accounting for external providers."""
from datetime import date
from django.db import transaction
from django.utils import timezone
from django.conf import settings
import requests
from .models import ExternalServiceControl, ExternalServiceEvent

DEFAULTS = {
    "google_maps": (70000, 70, 90),
    "whatsapp": (1000, 70, 90),
    "sms": (0, 70, 90),
    "cloudinary": (0, 70, 90),
    "resend": (3000, 70, 90),
}


class ServicePaused(RuntimeError):
    pass


def ensure_service_controls():
    for service, (limit, warning, pause) in DEFAULTS.items():
        ExternalServiceControl.objects.get_or_create(
            service=service,
            defaults={"monthly_free_limit": limit, "warning_percent": warning, "pause_percent": pause},
        )


def _send_admin_alert(service, service_name, percent, count, limit, paused=False):
    phone = getattr(settings, 'API_ALERT_PHONE', '')
    message = 'AramCuts API alert: {} usage {}% ({}/{}). {}'.format(service_name, percent, count, limit, 'Service paused.' if paused else 'Please review.')
    sent = False
    if phone and getattr(settings, 'API_ALERT_WHATSAPP_TEMPLATE', '') and settings.WHATSAPP_CLOUD_ACCESS_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID:
        try:
            response = requests.post('https://graph.facebook.com/{}/{}/messages'.format(settings.WHATSAPP_GRAPH_API_VERSION, settings.WHATSAPP_PHONE_NUMBER_ID),
                headers={'Authorization': 'Bearer ' + settings.WHATSAPP_CLOUD_ACCESS_TOKEN},
                json={'messaging_product': 'whatsapp', 'to': phone, 'type': 'template', 'template': {'name': settings.API_ALERT_WHATSAPP_TEMPLATE, 'language': {'code': settings.WHATSAPP_TEMPLATE_LANGUAGE}, 'components': [{'type': 'body', 'parameters': [{'type': 'text', 'text': message[:900]}]}]}}, timeout=10)
            response.raise_for_status()
            sent = True
        except requests.RequestException:
            pass
    if not sent and phone and getattr(settings, 'API_ALERT_SMS_TEMPLATE_ID', '') and settings.MSG91_AUTH_KEY:
        try:
            digits = ''.join(ch for ch in phone if ch.isdigit())
            response = requests.post('https://control.msg91.com/api/v5/flow', headers={'accept': 'application/json', 'authkey': settings.MSG91_AUTH_KEY, 'content-type': 'application/json'}, json={'template_id': settings.API_ALERT_SMS_TEMPLATE_ID, 'short_url': '0', 'recipients': [{'mobiles': digits, 'VAR1': service_name[:30], 'VAR2': str(percent) + '%', 'VAR3': str(count) + '/' + str(limit)}]}, timeout=10)
            response.raise_for_status()
            sent = response.json().get('type') == 'success'
        except (requests.RequestException, ValueError):
            pass
    ExternalServiceEvent.objects.create(service=service, action='admin_usage_alert', result='success' if sent else 'failed', detail='Administrator alert sent.' if sent else 'Configure API_ALERT_PHONE and an approved alert template.')

def reserve_request(service, action, *, essential=False):
    """Count one billable request before calling a provider; fail closed when paused."""
    ensure_service_controls()
    with transaction.atomic():
        control = ExternalServiceControl.objects.select_for_update().get(service=service)
        today = timezone.localdate()
        if control.usage_period.year != today.year or control.usage_period.month != today.month:
            control.usage_count = 0
            control.usage_period = today.replace(day=1)
            control.paused_automatically = False
            control.pause_reason = ""
            control.last_alert_level = 0
        if not control.enabled or (control.paused_automatically and not (essential and control.allow_essential)):
            ExternalServiceEvent.objects.create(
                service=service, action=action, result="blocked", essential=essential,
                detail=control.pause_reason or "Service disabled by administrator.",
            )
            raise ServicePaused(f"{control.get_service_display()} is paused by API usage controls.")
        if control.monthly_free_limit:
            projected = control.usage_count + 1
            percent = projected * 100 / control.monthly_free_limit
            if percent >= control.pause_percent and not essential:
                control.paused_automatically = True
                control.pause_reason = f"Automatic pause at {control.usage_count}/{control.monthly_free_limit} requests."
                control.last_alert_level = 100
                control.save()
                transaction.on_commit(lambda: _send_admin_alert(service, control.get_service_display(), int(control.usage_count * 100 / control.monthly_free_limit), control.usage_count, control.monthly_free_limit, True))
                ExternalServiceEvent.objects.create(
                    service=service, action=action, result="blocked", essential=False,
                    detail=control.pause_reason,
                )
                raise ServicePaused(f"{control.get_service_display()} reached its automatic pause threshold.")
        control.usage_count += 1
        control.save()
        ExternalServiceEvent.objects.create(service=service, action=action, result="allowed", essential=essential)
        if control.monthly_free_limit:
            percent = int(control.usage_count * 100 / control.monthly_free_limit)
            if percent >= control.warning_percent and control.last_alert_level < control.warning_percent:
                control.last_alert_level = control.warning_percent
                control.save(update_fields=["last_alert_level", "updated_at"])
                transaction.on_commit(lambda: _send_admin_alert(service, control.get_service_display(), percent, control.usage_count, control.monthly_free_limit, False))
        return control.usage_count


def record_result(service, action, success, detail=""):
    ExternalServiceEvent.objects.create(
        service=service, action=action, result="success" if success else "failed",
        detail=(detail or "")[:255],
    )


def service_snapshot():
    ensure_service_controls()
    today = timezone.localdate()
    controls = list(ExternalServiceControl.objects.all())
    for item in controls:
        if item.usage_period.year != today.year or item.usage_period.month != today.month:
            item.usage_count = 0
    return controls
