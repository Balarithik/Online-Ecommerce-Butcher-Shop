from django.shortcuts import render

from home.forms import CustomerFeedbackForm


def aboutus(request):
    return render(request, 'aboutus/aboutus.html', {
        'feedback_form': CustomerFeedbackForm(initial={'category': 'website'}),
        'feedback_next': request.path,
        'feedback_heading': 'Help us serve you better',
        'feedback_description': 'Share your thoughts about our products, service or website. We read every response.',
    })
