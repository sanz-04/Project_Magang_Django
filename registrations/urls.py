from django.urls import path
from . import views

app_name = "registrations"

urlpatterns = [
    path("daftar/<uuid:event_id>/", views.register, name="register"),
    path("daftar/<uuid:event_id>/jabatan/", views.jabatan_search, name="jabatan_search"),
    path("daftar/<uuid:event_id>/jabatan/<uuid:invitation_id>/", views.jabatan_detail, name="jabatan_detail"),
    path("verifikasi/<uuid:registration_id>/", views.verify, name="verify"),
    path("verifikasi/<uuid:registration_id>/kirim-ulang/", views.resend, name="resend"),
    path("selesai/<uuid:registration_id>/", views.done, name="done"),
        path("selesai/<uuid:registration_id>/qr.png", views.qr_png, name="qr_png"),
    path("selesai/<uuid:registration_id>/kirim-ulang-qr/", views.resend_qr, name="resend_qr"),
]