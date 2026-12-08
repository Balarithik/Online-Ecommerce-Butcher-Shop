from . import views
from django.urls import path

urlpatterns = [
    path('', views.admin_dashboard, name='admin_dashboard'),
    path('admin_products/', views.admin_product, name='admin_products'),
    path('admin_orders/', views.admin_orders, name='admin_orders'),
    path('admin_customers/', views.admin_customers, name='admin_customers'),
    path('admin_notifications/', views.admin_notifications, name='admin_notifications'),
    path('admin_feedback/', views.admin_feedback, name='admin_feedback'),
    path('api_control/', views.admin_api_control, name='admin_api_control'),
    path('api_control/test/<str:service>/', views.admin_api_service_test, name='admin_api_service_test'),
    path('toggle_product_availability/<int:product_id>/', views.toggle_product_availability, name='toggle_product_availability'),
    path('upload_product_image/', views.upload_product_image, name='upload_product_image'),
    path('add_product_modal/', views.add_product_modal, name='add_product_modal'),
    path('edit_product_modal/<int:product_id>/', views.edit_product_modal, name='edit_product_modal'),
    path('delete_product/<int:product_id>/', views.delete_product, name='delete_product'),
    path('update_order/<int:order_id>/', views.update_order, name='update_order')
]
 
