from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError

from .backends import normalize_indian_mobile
from .models import CustomerAddress, CustomerProfile, CustomerFeedback

INPUT_CLASS = (
    "mt-1 block w-full rounded-xl border border-outline-variant bg-white "
    "px-3 py-2.5 text-sm text-on-surface focus:border-primary "
    "focus:ring-2 focus:ring-primary/20"
)


class CustomerSignupForm(forms.Form):
    mobile = forms.CharField(
        max_length=14, label="Mobile number",
        widget=forms.TelInput(attrs={"autocomplete": "tel", "inputmode": "numeric", "placeholder": "10-digit mobile number", "class": INPUT_CLASS}),
    )
    first_name = forms.CharField(
        max_length=150, required=False, label="Full name",
        widget=forms.TextInput(attrs={"autocomplete": "name", "placeholder": "Your full name", "class": INPUT_CLASS}),
    )
    email = forms.EmailField(
        required=False, label="Email address (optional)",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "Email address (optional)", "class": INPUT_CLASS}),
    )
    password1 = forms.CharField(
        label="Password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": INPUT_CLASS}),
    )
    password2 = forms.CharField(
        label="Confirm password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "class": INPUT_CLASS}),
    )

    def clean_mobile(self):
        mobile = normalize_indian_mobile(self.cleaned_data.get("mobile"))
        if not mobile:
            raise ValidationError("Enter a valid 10-digit Indian mobile number.")
        if CustomerProfile.objects.filter(mobile=mobile).exists():
            raise ValidationError("An account already exists with this mobile number. Please sign in.")
        return mobile

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password1") and cleaned.get("password2") and cleaned["password1"] != cleaned["password2"]:
            self.add_error("password2", "The passwords do not match.")
        if cleaned.get("password1"):
            try:
                password_validation.validate_password(cleaned["password1"])
            except ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned


class PhoneLoginForm(forms.Form):
    mobile = forms.CharField(
        max_length=14, label="Mobile number",
        widget=forms.TelInput(attrs={"autocomplete": "tel", "inputmode": "numeric", "placeholder": "Enter your registered mobile number", "class": INPUT_CLASS}),
    )
    password = forms.CharField(
        strip=False, label="Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "class": INPUT_CLASS}),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("mobile") and cleaned.get("password"):
            from django.contrib.auth import authenticate
            self.user = authenticate(
                self.request,
                phone_number=cleaned["mobile"],
                password=cleaned["password"],
            )
            if self.user is None:
                raise ValidationError("The mobile number or password is incorrect.")
        return cleaned

    def get_user(self):
        return self.user


class CustomerProfileForm(forms.ModelForm):
    first_name = forms.CharField(max_length=150, required=False, widget=forms.TextInput(attrs={"class": INPUT_CLASS}))
    last_name = forms.CharField(max_length=150, required=False, widget=forms.TextInput(attrs={"class": INPUT_CLASS}))
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={"class": INPUT_CLASS}))

    class Meta:
        model = CustomerProfile
        fields = ("mobile",)
        widgets = {
            "mobile": forms.TelInput(attrs={"class": INPUT_CLASS, "maxlength": "10", "placeholder": "10-digit mobile number"}),
        }

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["mobile"].required = True
        self.fields["first_name"].initial = user.first_name
        self.fields["last_name"].initial = user.last_name
        self.fields["email"].initial = user.email

    def clean_mobile(self):
        mobile = normalize_indian_mobile(self.cleaned_data.get("mobile"))
        if not mobile:
            raise ValidationError("Enter a valid 10-digit Indian mobile number.")
        if CustomerProfile.objects.filter(mobile=mobile).exclude(pk=self.instance.pk).exists():
            raise ValidationError("That mobile number is already linked to another account.")
        return mobile

    def save(self, commit=True):
        profile = super().save(commit=False)
        self.user.first_name = self.cleaned_data["first_name"].strip()
        self.user.last_name = self.cleaned_data["last_name"].strip()
        self.user.email = self.cleaned_data["email"].strip()
        if commit:
            self.user.save()
            profile.save()
        return profile


class CustomerAddressForm(forms.ModelForm):
    class Meta:
        model = CustomerAddress
        fields = ("label", "recipient_name", "mobile", "address", "village_city")
        widgets = {
            "label": forms.Select(attrs={"class": INPUT_CLASS}),
            "recipient_name": forms.TextInput(attrs={"class": INPUT_CLASS}),
            "mobile": forms.TelInput(attrs={"class": INPUT_CLASS, "maxlength": "10"}),
            "village_city": forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "Start typing your village / city", "autocomplete": "off", "aria-autocomplete": "list", "aria-controls": "account-village-suggestions"}),
            "address": forms.Textarea(attrs={"class": INPUT_CLASS, "rows": 3, "placeholder": "House / flat, street, area, city and PIN code"}),
        }

    def clean_mobile(self):
        mobile = normalize_indian_mobile(self.cleaned_data.get("mobile"))
        if not mobile:
            raise ValidationError("Enter a valid 10-digit mobile number.")
        return mobile

    def clean_address(self):
        address = self.cleaned_data.get("address", "").strip()
        if not address or len(address) < 10:
            raise ValidationError("Please enter a complete delivery address with door/house number and street name.")
        return address


class CustomerFeedbackForm(forms.ModelForm):
    class Meta:
        model = CustomerFeedback
        fields = ("category", "rating", "message", "contact_email")
        widgets = {
            "category": forms.Select(attrs={"class": "w-full rounded-lg border border-amber-200 px-3 py-2 text-sm"}),
            "rating": forms.Select(attrs={"class": "w-full rounded-lg border border-amber-200 px-3 py-2 text-sm"}),
            "message": forms.Textarea(attrs={"rows": 3, "maxlength": 1500, "placeholder": "Tell us what worked well or what we should improve…", "class": "w-full rounded-lg border border-amber-200 px-3 py-2 text-sm"}),
            "contact_email": forms.EmailInput(attrs={"placeholder": "Email (optional)", "class": "w-full rounded-lg border border-amber-200 px-3 py-2 text-sm"}),
        }
