# forms.py
from django import forms
from decimal import Decimal
from .models import Order

CUT_PREFERENCE_CHOICES = [
    ('Curry Cut (Medium)', 'Curry Cut (Medium)'),
    ('Biryani Cut (Large)', 'Biryani Cut (Large)'),
    ('Small Pieces', 'Small Pieces'),
    ('Whole (Cleaned)', 'Whole (Cleaned)'),
    ('Half (Cleaned)', 'Half (Cleaned)'),
]

PAYMENT_METHOD_CHOICES = [
    ('Cash on Delivery', 'Cash on Delivery'),
]


class OrderForm(forms.ModelForm):
    address = forms.CharField(max_length=500, required=False)
    village_city = forms.CharField(max_length=120, required=True, label='Village / City')
    quantity = forms.DecimalField(
        required=True,
        min_value=Decimal('0.250'),
        max_value=Decimal('100.000'),
        decimal_places=3,
        initial=Decimal('1.000')
    )
    cut_preference = forms.ChoiceField(
        choices=CUT_PREFERENCE_CHOICES,
        required=False,
        initial='Curry Cut (Medium)',
    )
    payment_method = forms.ChoiceField(
        choices=PAYMENT_METHOD_CHOICES,
        required=False,
        initial='Cash on Delivery',
    )
    def clean_mobile(self):
        raw_mobile = self.cleaned_data.get('mobile') or ''
        mobile = ''.join(filter(str.isdigit, raw_mobile))
        if len(mobile) == 12 and mobile.startswith('91'):
            mobile = mobile[2:]
        if len(mobile) != 10:
            raise forms.ValidationError('Enter a valid 10-digit mobile number.')
        return mobile

    def clean_address(self):
        address = (self.cleaned_data.get('address') or '').strip()
        if not address:
            return ''
        if len(address) < 10:
            raise forms.ValidationError('Please enter a complete delivery address including house/flat and street details.')
        
        parts = [p.strip() for p in address.split(',') if p.strip()]
        non_default_parts = [
            p for p in parts 
            if not p.lower().startswith('pin:') 
            and not p.lower().startswith('near') 
            and p.lower() not in ['uchipuli', '(home)', '(work)', '(other)']
        ]
        if not non_default_parts:
            raise forms.ValidationError('Please enter your house/flat number and street name for delivery.')
            
        return address

    def clean(self):
        cleaned_data = super().clean()
        address = (cleaned_data.get('address') or '').strip()
        village_city = (cleaned_data.get('village_city') or '').strip()
        if not village_city:
            self.add_error('village_city', 'Enter your village or city.')
        if not address:
            raise forms.ValidationError('Enter your complete delivery address.')
        return cleaned_data

    class Meta:
        model = Order
        fields = [
            'name',
            'mobile',
            'instructions',
            'cut_preference',
            'payment_method',
        ]
