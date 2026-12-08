"""Central request gate and usage accounting for external providers."""
from datetime import date
from django.db import transaction
from django.utils import timezone
from .models import ExternalServiceControl, ExternalServiceEvent

DEFAULTS = {
    "google_maps": (70000, 70, 90),
    "whatsapp": (1000, 70, 90),
    "sms": (0, 70, 90),
    "cloudinary": (25, 70, 90),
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
                control.save()
                ExternalServiceEvent.objects.create(
                    service=service, action=action, result="blocked", essential=False,
                    detail=control.pause_reason,
                )
                raise ServicePaused(f"{control.get_service_display()} reached its automatic pause threshold.")
        control.usage_count += 1
        control.save()
        ExternalServiceEvent.objects.create(
            service=service, action=action, result="allowed", essential=essential,
        )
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
