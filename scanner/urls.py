from django.urls import path
from . import views

app_name = "scanner"

urlpatterns = [
    path("", views.index, name="index"),
    path("login/", views.ScannerLoginView.as_view(), name="login"),
    path("logout/", views.scanner_logout, name="logout"),
    path("<uuid:event_id>/", views.scan_page, name="scan"),
    path("<uuid:event_id>/scan/", views.scan_api, name="scan_api"),
]