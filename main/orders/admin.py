from django.contrib import admin

from . import models


@admin.register(models.Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_id", "name", "mobile", "delivery_city", "status",
        "delivery_charge", "created_at",
    )
    list_filter = ("status", "payment_method", "created_at")
    search_fields = ("order_id", "name", "mobile", "location", "delivery_city")
    readonly_fields = ("created_at", "placement_token")
    fieldsets = (
        ("Order", {"fields": ("user", "product_name", "product_id", "name", "mobile", "quantity", "price", "status")}),
        ("Delivery", {"fields": ("location", "delivery_city", "delivery_slot", "delivery_charge", "instructions")}),
        ("Payment", {"fields": ("payment_method", "cut_preference", "sms_opt_in")}),
        ("System", {"fields": ("placement_token", "created_at")}),
    )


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
