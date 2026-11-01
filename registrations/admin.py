from django.contrib import admin
from .models import Registration


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ("registration_code", "event", "participant", "otp_verified", "status", "is_attended")
    list_filter = ("event", "status", "otp_verified", "is_attended")
    search_fields = ("registration_code", "participant__full_name", "participant__identity_number")
    readonly_fields = ("otp_hash", "qr_token")
    