import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import CustomerProfile


@receiver(post_save, sender=get_user_model())
def ensure_customer_profile(sender, instance, created, **kwargs):
    """Give every newly created account its permanent customer identifier."""
    if created:
        CustomerProfile.objects.get_or_create(user=instance)
