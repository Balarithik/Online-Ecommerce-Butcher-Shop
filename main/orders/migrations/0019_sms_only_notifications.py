from django.db import migrations, models


def remove_retired_notification_rows(apps, schema_editor):
    NotificationDelivery = apps.get_model("orders", "NotificationDelivery")
    NotificationDelivery.objects.exclude(channel="sms").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0018_default_transactional_notifications"),
    ]

    operations = [
        migrations.RunPython(remove_retired_notification_rows, migrations.RunPython.noop),
        migrations.RemoveField(model_name="order", name="email_opt_in"),
        migrations.RemoveField(model_name="order", name="whatsapp_opt_in"),
        migrations.AlterField(
            model_name="notificationdelivery",
            name="channel",
            field=models.CharField(choices=[("sms", "SMS")], max_length=12),
        ),
    ]
