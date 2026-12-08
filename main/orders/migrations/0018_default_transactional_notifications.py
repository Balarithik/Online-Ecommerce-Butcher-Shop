from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0017_delivery_pricing"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="email_opt_in",
            field=models.BooleanField(default=True),
        ),
        migrations.AlterField(
            model_name="order",
            name="sms_opt_in",
            field=models.BooleanField(default=True),
        ),
    ]
