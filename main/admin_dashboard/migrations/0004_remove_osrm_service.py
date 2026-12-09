from django.db import migrations, models


def remove_osrm_records(apps, schema_editor):
    apps.get_model("admin_dashboard", "ExternalServiceEvent").objects.filter(service="osrm").delete()
    apps.get_model("admin_dashboard", "ExternalServiceControl").objects.filter(service="osrm").delete()


class Migration(migrations.Migration):
    dependencies = [("admin_dashboard", "0003_osm_routing_service")]

    operations = [
        migrations.RunPython(remove_osrm_records, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="externalservicecontrol",
            name="service",
            field=models.CharField(
                choices=[("sms", "MSG91 SMS API"), ("cloudinary", "Cloudinary API")],
                max_length=20,
                unique=True,
            ),
        ),
        migrations.AlterField(
            model_name="externalserviceevent",
            name="service",
            field=models.CharField(
                choices=[("sms", "MSG91 SMS API"), ("cloudinary", "Cloudinary API")],
                db_index=True,
                max_length=20,
            ),
        ),
    ]
