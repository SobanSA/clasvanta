from django.urls import path
from . import views

app_name = 'external_portal'
urlpatterns = [
    path('', views.portal, name='portal'),
    path('settings/', views.settings_page, name='settings'),
]
