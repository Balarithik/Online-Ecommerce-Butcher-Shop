from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.db.models.expressions


def create_default_delivery_slabs(apps, schema_editor):
    DeliveryPricingConfig = apps.get_model("orders", "DeliveryPricingConfig")
    DeliveryPricingConfig.objects.get_or_create(pk=1)
    # Historical orders were previously charged no delivery fee.
    Order = apps.get_model("orders", "Order")
    Order.objects.filter(delivery_charge__isnull=True).update(
        delivery_charge=Decimal("0.00"), delivery_pricing_status="quoted"
    )
    DeliveryRateSlab = apps.get_model("orders", "DeliveryRateSlab")
    slabs = [
        (Decimal("0.00"), Decimal("2.00"), Decimal("20.00")),
        (Decimal("2.00"), Decimal("5.00"), Decimal("30.00")),
        (Decimal("5.00"), Decimal("8.00"), Decimal("45.00")),
        (Decimal("8.00"), Decimal("12.00"), Decimal("60.00")),
    ]
    for minimum, maximum, charge in slabs:
        DeliveryRateSlab.objects.get_or_create(
            min_distance_km=minimum,
            defaults={"max_distance_km": maximum, "delivery_charge": charge},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0016_sms_notification_channel"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="delivery_distance_km",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=7, null=True),
        ),
        migrations.AddField(
            model_name="order",
            name="delivery_charge",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True),
        ),
        migrations.AddField(
            model_name="order",
            name="delivery_pricing_status",
            field=models.CharField(
                choices=[("pending", "Pending"), ("quoted", "Quoted"), ("manual_review", "Manual review")],
                default="pending",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="order",
            name="delivery_review_note",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.CreateModel(
            name="DeliveryPricingConfig",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("free_delivery_enabled", models.BooleanField(default=False, help_text="Enable free delivery when the order subtotal reaches the configured minimum.")),
                ("free_delivery_minimum_order", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=10, validators=[MinValueValidator(Decimal("0.00"))], help_text="Minimum product subtotal for free delivery. Used only when free delivery is enabled.")),
                ("manual_review_distance_km", models.DecimalField(decimal_places=2, default=Decimal("20.00"), max_digits=6, validators=[MinValueValidator(Decimal("0.01"))], help_text="Distances above this limit are flagged as outside the standard delivery zone.")),
            ],
            options={"verbose_name": "Delivery pricing settings", "verbose_name_plural": "Delivery pricing settings"},
        ),
        migrations.CreateModel(
            name="DeliveryRateSlab",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("min_distance_km", models.DecimalField(decimal_places=2, max_digits=6, validators=[MinValueValidator(Decimal("0.00"))])),
                ("max_distance_km", models.DecimalField(decimal_places=2, max_digits=6, validators=[MinValueValidator(Decimal("0.01"))])),
                ("delivery_charge", models.DecimalField(decimal_places=2, max_digits=8, validators=[MinValueValidator(Decimal("0.00"))])),
            ],
            options={"ordering": ("min_distance_km",), "verbose_name": "Delivery distance slab", "verbose_name_plural": "Delivery distance slabs"},
        ),
        migrations.AddConstraint(
            model_name="deliveryrateslab",
            constraint=models.CheckConstraint(condition=models.Q(("max_distance_km__gt", django.db.models.expressions.F("min_distance_km"))), name="delivery_slab_max_gt_min"),
        ),
        migrations.AddConstraint(
            model_name="deliveryrateslab",
            constraint=models.UniqueConstraint(fields=("min_distance_km",), name="unique_delivery_slab_start"),
        ),
        migrations.RunPython(create_default_delivery_slabs, migrations.RunPython.noop),
    ]
