from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("admin_dashboard", "0002_remove_email_whatsapp_services"),
    ]

    operations = [
        migrations.RunPython(
            lambda apps, schema_editor: apps.get_model("admin_dashboard", "ExternalServiceEvent").objects.filter(service="google_maps").delete(),
            migrations.RunPython.noop,
        ),
        migrations.RunPython(
            lambda apps, schema_editor: apps.get_model("admin_dashboard", "ExternalServiceControl").objects.filter(service="google_maps").delete(),
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="externalservicecontrol",
            name="service",
            field=models.CharField(
                choices=[
                    ("osrm", "OpenStreetMap / OSRM Routing"),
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
                    ("osrm", "OpenStreetMap / OSRM Routing"),
                    ("sms", "MSG91 SMS API"),
                    ("cloudinary", "Cloudinary API"),
                ],
                db_index=True,
                max_length=20,
            ),
        ),
    ]
