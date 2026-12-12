from django.db import migrations, models
from django.db.models import Q


def _digits(value):
    return "".join(character for character in str(value or "") if character.isdigit())


def normalize_and_deduplicate_mobile_numbers(apps, schema_editor):
    Profile = apps.get_model("home", "CustomerProfile")
    Address = apps.get_model("home", "CustomerAddress")
    Order = apps.get_model("orders", "Order")
    db = schema_editor.connection.alias
    seen = set()

    for profile in Profile.objects.using(db).order_by("pk").iterator():
        digits = _digits(profile.mobile)
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) != 10 or digits in seen:
            digits = ""

        if not digits:
            address = Address.objects.using(db).filter(
                user_id=profile.user_id
            ).order_by("-is_default", "-created_at", "-pk").first()
            candidate = address.mobile if address else ""
            if not candidate:
                order = Order.objects.using(db).filter(
                    user_id=profile.user_id
                ).order_by("-order_id").first()
                candidate = order.mobile if order else ""
            candidate_digits = _digits(candidate)
            if len(candidate_digits) == 12 and candidate_digits.startswith("91"):
                candidate_digits = candidate_digits[2:]
            if len(candidate_digits) == 10 and candidate_digits not in seen:
                digits = candidate_digits

        if digits:
            seen.add(digits)
        if profile.mobile != digits:
            Profile.objects.using(db).filter(pk=profile.pk).update(mobile=digits)


class Migration(migrations.Migration):
    dependencies = [
        ("home", "0005_customerprofile_customer_id"),
        ("orders", "0020_order_delivery_city"),
    ]

    operations = [
        migrations.RunPython(
            normalize_and_deduplicate_mobile_numbers,
            migrations.RunPython.noop,
        ),
        migrations.AddConstraint(
            model_name="customerprofile",
            constraint=models.UniqueConstraint(
                condition=~Q(mobile=""),
                fields=("mobile",),
                name="unique_nonempty_customer_mobile",
            ),
        ),
    ]
