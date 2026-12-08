from django.db import models
from django.utils import timezone


class ExternalServiceControl(models.Model):
    SERVICE_CHOICES = [
        ("google_maps", "Google Maps Routes API"),
        ("whatsapp", "WhatsApp Cloud API"),
        ("sms", "MSG91 SMS API"),
        ("cloudinary", "Cloudinary API"),
        ("resend", "Resend Email API"),
    ]
    service = models.CharField(max_length=20, choices=SERVICE_CHOICES, unique=True)
    enabled = models.BooleanField(default=True)
    monthly_free_limit = models.PositiveIntegerField(default=0, help_text="Set 0 when the provider has no fixed free allowance.")
    warning_percent = models.PositiveSmallIntegerField(default=70)
    pause_percent = models.PositiveSmallIntegerField(default=90)
    usage_count = models.PositiveIntegerField(default=0)
    usage_period = models.DateField(default=timezone.localdate)
    paused_automatically = models.BooleanField(default=False)
    pause_reason = models.CharField(max_length=255, blank=True)
    last_alert_level = models.PositiveSmallIntegerField(default=0)
    allow_essential = models.BooleanField(default=False, help_text="Allow essential transactional operations while optional operations are paused.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("service",)

    def __str__(self):
        return self.get_service_display()


class ExternalServiceEvent(models.Model):
    RESULT_CHOICES = [("allowed", "Allowed"), ("blocked", "Blocked"), ("success", "Success"), ("failed", "Failed")]
    service = models.CharField(max_length=20, choices=ExternalServiceControl.SERVICE_CHOICES, db_index=True)
    action = models.CharField(max_length=80)
    result = models.CharField(max_length=12, choices=RESULT_CHOICES, default="allowed")
    essential = models.BooleanField(default=False)
    detail = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("service", "created_at"), name="admin_service_event_idx")]

    def __str__(self):
        return f"{self.service}: {self.action} ({self.result})"
