from django.db import migrations, models


def remove_retired_service_records(apps, schema_editor):
    ServiceControl = apps.get_model("admin_dashboard", "ExternalServiceControl")
    ServiceEvent = apps.get_model("admin_dashboard", "ExternalServiceEvent")
    ServiceEvent.objects.filter(service__in=["whatsapp", "resend"]).delete()
    ServiceControl.objects.filter(service__in=["whatsapp", "resend"]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("admin_dashboard", "0001_external_service_controls"),
    ]

    operations = [
        migrations.RunPython(remove_retired_service_records, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="externalservicecontrol",
            name="service",
            field=models.CharField(
                choices=[
                    ("google_maps", "Google Maps Routes API"),
                    ("sms", "MSG91 SMS API"),
                    ("cloudinary", "Cloudinary API"),
                ],
                max_length=20,
                unique=True,
            ),
        ),
        migrations.AlterField(
            model_name="externalserviceevent",
            name="service",
            field=models.CharField(
                choices=[
                    ("google_maps", "Google Maps Routes API"),
                    ("sms", "MSG91 SMS API"),
                    ("cloudinary", "Cloudinary API"),
                ],
                db_index=True,
                max_length=20,
            ),
        ),
    ]
