import uuid

from django.conf import settings
from django.db import migrations, models


def backfill_customer_ids(apps, schema_editor):
    CustomerProfile = apps.get_model("home", "CustomerProfile")
    user_app, user_model = settings.AUTH_USER_MODEL.split(".")
    User = apps.get_model(user_app, user_model)
    database = schema_editor.connection.alias

    for user in User.objects.using(database).all().iterator():
        profile, _ = CustomerProfile.objects.using(database).get_or_create(
            user_id=user.pk,
            defaults={"customer_id": f"LBC-{uuid.uuid4().hex[:12].upper()}"},
        )
        if not profile.customer_id:
            profile.customer_id = f"LBC-{uuid.uuid4().hex[:12].upper()}"
            profile.save(using=database, update_fields=["customer_id"])


class Migration(migrations.Migration):
    dependencies = [
        ("home", "0004_customeraddress_village_city"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="customerprofile",
            name="customer_id",
            field=models.CharField(blank=True, editable=False, max_length=16, null=True, unique=True),
        ),
        migrations.RunPython(backfill_customer_ids, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="customerprofile",
            name="customer_id",
            field=models.CharField(editable=False, max_length=16, unique=True),
        ),
    ]
