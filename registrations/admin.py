from django.contrib import admin
from .models import Registration, QRDelivery


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ("registration_code", "invitation", "attendance_status", "state", "is_attended")
    list_filter = ("attendance_status", "state", "is_attended", "invitation__event", "attendee_unit_org")
    search_fields = ("registration_code", "invitation__position__name", "attendee_name")
    readonly_fields = ("otp_hash", "qr_token")
    actions = ["lepas_kalim"]

@admin.register(QRDelivery)
class QRDeliveryAdmin(admin.ModelAdmin):
    list_display = ("registration", "kind", "channel", "requested_by", "created_at", "result", "destination")
    list_filter = ("kind", "channel", "requested_by", "result")

    def has_add_permission(self, request):
        return False  # Disable adding new QRDelivery entries from the admin interface
    def has_change_permission(self, request, obj=None):
        return False  # Disable changing existing QRDelivery entries from the admin interface
    def has_delete_permission(self, request, obj=None):
        return False  # Disable deleting QRDelivery entries from the admin interface


@admin.action(description="Lepas klaim jabatan (jabatan bisa dipilih lagi)")
def lepas_klaim(self, request, queryset):
        n = queryset.filter(state__in=["pending_otp", "confirmed"]).update(state="released", otp_hash="")
        self.message_user(request, f"{n} klaim dilepas.")