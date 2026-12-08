from django.contrib import admin

from . import models


class DeliveryRateSlabInline(admin.TabularInline):
    model = models.DeliveryRateSlab
    extra = 0
    ordering = ("min_distance_km",)


@admin.register(models.Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_id", "name", "mobile", "status", "delivery_distance_km",
        "delivery_charge", "delivery_pricing_status", "created_at",
    )
    list_filter = ("status", "delivery_pricing_status", "payment_method", "created_at")
    search_fields = ("order_id", "name", "mobile", "location")
    readonly_fields = ("delivery_distance_km", "created_at", "placement_token")
    fieldsets = (
        ("Order", {"fields": ("user", "product_name", "product_id", "name", "mobile", "quantity", "price", "status")}),
        ("Delivery", {"fields": ("location", "latitude", "longitude", "delivery_slot", "delivery_distance_km", "delivery_charge", "delivery_pricing_status", "delivery_review_note", "instructions")}),
        ("Payment and preferences", {"fields": ("payment_method", "cut_preference", "whatsapp_opt_in", "sms_opt_in")}),
        ("System", {"fields": ("placement_token", "created_at")}),
    )


@admin.register(models.DeliveryPricingConfig)
class DeliveryPricingConfigAdmin(admin.ModelAdmin):
    inlines = (DeliveryRateSlabInline,)
    list_display = ("free_delivery_enabled", "free_delivery_minimum_order", "manual_review_distance_km")

    def has_add_permission(self, request):
        return not models.DeliveryPricingConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.DeliveryRateSlab)
class DeliveryRateSlabAdmin(admin.ModelAdmin):
    list_display = ("min_distance_km", "max_distance_km", "delivery_charge")
    ordering = ("min_distance_km",)


@admin.register(models.NotificationDelivery)
class NotificationDeliveryAdmin(admin.ModelAdmin):
    list_display = ("id", "order", "channel", "event", "recipient", "status", "attempt_count", "sent_at")
    list_filter = ("channel", "event", "status")
    search_fields = ("recipient", "order__order_id", "provider_message_id")
    readonly_fields = (
        "order", "channel", "event", "recipient", "status", "attempt_count",
        "provider_message_id", "last_error", "next_attempt_at", "sent_at",
        "created_at", "updated_at",
    )
    ordering = ("-created_at",)
