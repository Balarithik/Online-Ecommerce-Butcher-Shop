from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("orders", "0019_sms_only_notifications")]

    operations = [
        migrations.AddField(
            model_name="order",
            name="delivery_city",
            field=models.CharField(blank=True, max_length=120),
        ),
    ]
