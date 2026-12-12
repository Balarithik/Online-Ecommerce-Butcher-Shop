import re

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import BaseBackend

from .models import CustomerProfile


def normalize_indian_mobile(value):
    digits = "".join(character for character in str(value or "") if character.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) != 10:
        return ""
    return digits


class PhoneNumberBackend(BaseBackend):
    """Authenticate customer accounts by their unique Indian mobile number."""

    def authenticate(self, request, username=None, password=None, phone_number=None, **kwargs):
        raw_phone = phone_number if phone_number is not None else username
        mobile = normalize_indian_mobile(raw_phone)
        if not mobile or not password:
            return None

        User = get_user_model()
        profile = (
            CustomerProfile.objects.select_related("user")
            .filter(mobile=mobile)
            .first()
        )
        if profile is None:
            return None
        user = profile.user
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

    def user_can_authenticate(self, user):
        return getattr(user, "is_active", True)

    def get_user(self, user_id):
        User = get_user_model()
        try:
            return User.objects.get(pk=user_id, is_active=True)
        except User.DoesNotExist:
            return None
