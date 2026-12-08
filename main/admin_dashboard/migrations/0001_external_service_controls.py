from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name="ExternalServiceControl",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("service", models.CharField(choices=[("google_maps", "Google Maps Routes API"), ("whatsapp", "WhatsApp Cloud API"), ("sms", "MSG91 SMS API"), ("cloudinary", "Cloudinary API"), ("resend", "Resend Email API")], max_length=20, unique=True)),
                ("enabled", models.BooleanField(default=True)),
                ("monthly_free_limit", models.PositiveIntegerField(default=0, help_text="Set 0 when the provider has no fixed free allowance.")),
                ("warning_percent", models.PositiveSmallIntegerField(default=70)),
                ("pause_percent", models.PositiveSmallIntegerField(default=90)),
                ("usage_count", models.PositiveIntegerField(default=0)),
                ("usage_period", models.DateField(default=django.utils.timezone.localdate)),
                ("paused_automatically", models.BooleanField(default=False)),
                ("pause_reason", models.CharField(blank=True, max_length=255)),
                ("last_alert_level", models.PositiveSmallIntegerField(default=0)),
                ("allow_essential", models.BooleanField(default=False, help_text="Allow essential transactional operations while optional operations are paused.")),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ("service",)},
        ),
        migrations.CreateModel(
            name="ExternalServiceEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("service", models.CharField(choices=[("google_maps", "Google Maps Routes API"), ("whatsapp", "WhatsApp Cloud API"), ("sms", "MSG91 SMS API"), ("cloudinary", "Cloudinary API"), ("resend", "Resend Email API")], db_index=True, max_length=20)),
                ("action", models.CharField(max_length=80)),
                ("result", models.CharField(choices=[("allowed", "Allowed"), ("blocked", "Blocked"), ("success", "Success"), ("failed", "Failed")], default="allowed", max_length=12)),
                ("essential", models.BooleanField(default=False)),
                ("detail", models.CharField(blank=True, max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={"ordering": ("-created_at",)},
        ),
        migrations.AddIndex(model_name="externalserviceevent", index=models.Index(fields=["service", "created_at"], name="admin_service_event_idx")),
    ]
