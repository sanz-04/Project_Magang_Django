from django.contrib import admin
from .delivery import deliver_qr
from .models import QRDelivery, Registration
from .qr import qr_eligible


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ("registration_code", "invitation", "attendance_status", "state", "is_attended")
    list_filter = ("attendance_status", "state", "is_attended", "invitation__event", "attendee_unit_org")
    search_fields = ("registration_code", "invitation__position__name", "attendee_name")
    readonly_fields = ("otp_hash", "qr_token")
    actions = ["lepas_klaim", "kirim_ulang_qr"]

    @admin.action(description="Lepas klaim jabatan (jabatan bisa dipilih lagi)")
    def lepas_klaim(self, request, queryset):
        n = queryset.filter(state__in=["pending_otp", "confirmed"]).update(state="released", otp_hash="")
        self.message_user(request, f"{n} klaim dilepas.")

    @admin.action(description="Kirim ulang QR ke email terdaftar (pengisi dan wakil)")
    def kirim_ulang_qr(self, request, queryset):
        terkirim = gagal = dilewati = 0
        for reg in queryset.select_related("invitation__position", "invitation__event"):
            if not (qr_eligible(reg) and reg.qr_token):
                dilewati += 1
                continue
            rows = deliver_qr(reg, QRDelivery.Kind.RESEND, QRDelivery.Requester.ADMIN, request.user)
            if all(r.result == QRDelivery.Result.SENT for r in rows):
                terkirim += 1
            else:
                gagal += 1
        self.message_user(request, f"QR dikirim ulang: {terkirim} berhasil, {gagal} gagal, "
                                   f"{dilewati} dilewati (belum berhak QR).")


@admin.register(QRDelivery)
class QRDeliveryAdmin(admin.ModelAdmin):
    list_display = ("created_at", "registration", "kind", "channel", "destination", "requested_by", "result")
    list_filter = ("kind", "channel", "requested_by", "result")

    # Log audit: hanya bisa dilihat
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False