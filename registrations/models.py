import uuid
from django.db import models
from django.db.models import Q
from django.conf import settings
from django.core.exceptions import ValidationError

def generate_registration_code():
    return "REG-" + uuid.uuid4().hex[:12].upper()


class Registration(models.Model):
    class Attendance(models.TextChoices):
        HADIR = "hadir", "Hadir"
        TIDAK_HADIR = "tidak_hadir", "Tidak hadir"
        DIWAKILKAN = "diwakilkan", "Diwakilkan"

    class State(models.TextChoices):
        PENDING_OTP = "pending_otp", "Menunggu OTP"
        CONFIRMED = "confirmed", "Terkonfirmasi"
        RELEASED = "released", "Dilepas"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invitation = models.ForeignKey("invitations.Invitation", on_delete=models.PROTECT, related_name="registrations")
    registration_code = models.CharField(max_length=30, unique=True, default=generate_registration_code)

    attendance_status = models.CharField(max_length=20, choices=Attendance.choices)
    state = models.CharField(max_length=20, choices=State.choices, default=State.PENDING_OTP)

    # Orang yang akan datang: pemegang jabatan (hadir) atau wakil (diwakilkan)
    attendee_name = models.CharField(max_length=150, blank=True)
    attendee_rank = models.CharField(max_length=50, blank=True)
    attendee_position = models.CharField(max_length=150, blank=True)  # jabatan si wakil
    attendee_matra = models.CharField(max_length=30, blank=True)
    attendee_unit_org = models.ForeignKey("invitations.UnitOrg", on_delete=models.PROTECT,null=True, blank=True, related_name="registrations",)
    attendee_unit_other = models.CharField(max_length=100, blank=True)  # diisi bila UO = LAINNYA
    attendee_email = models.EmailField(max_length=100, blank=True)
    absence_reason = models.TextField(blank=True)  # alasan pejabat tidak hadir

    # Kontak (menjadi terverifikasi setelah OTP valid)
    contact_phone = models.CharField(max_length=20)
    contact_email = models.EmailField(max_length=100)
    contact_verified_at = models.DateTimeField(null=True, blank=True)

    # OTP
    otp_hash = models.CharField(max_length=128, blank=True)
    otp_sent_at = models.DateTimeField(null=True, blank=True)
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    otp_attempts = models.PositiveSmallIntegerField(default=0)  # salah input, maks 5
    otp_send_count = models.PositiveSmallIntegerField(default=0) #batasan OTP agar g spam

    # QR (kosong untuk "tidak hadir")
    qr_token = models.TextField(blank=True)
    qr_issued_at = models.DateTimeField(null=True, blank=True)
    qr_expires_at = models.DateTimeField(null=True, blank=True)

    # Presensi
    is_attended = models.BooleanField(default=False)
    attended_at = models.DateTimeField(null=True, blank=True)
    attended_method = models.CharField(max_length=10, blank=True, choices=[("qr", "QR"), ("manual", "Manual")])
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # Satu jabatan hanya boleh punya satu klaim aktif
            models.UniqueConstraint(
                fields=["invitation"],
                condition=Q(state__in=["pending_otp", "confirmed"]),
                name="one_active_registration_per_invitation",
            ),
            # "Diwakilkan" wajib punya data wakil lengkap, termasuk UO, dan alasan
                       models.CheckConstraint(
                condition=~Q(attendance_status="diwakilkan")
                | (
                    ~Q(attendee_name="")
                    & ~Q(attendee_rank="")
                    & ~Q(attendee_position="")
                    & ~Q(attendee_matra="")
                    & Q(attendee_unit_org__isnull=False)
                    & ~Q(attendee_email="")
                    & ~Q(absence_reason="")
                ),
                name="diwakilkan_requires_complete_data",
            ),
            # "Tidak hadir" tidak boleh punya QR
            models.CheckConstraint(
                condition=~Q(attendance_status="tidak_hadir") | Q(qr_token=""),
                name="tidak_hadir_has_no_qr",
            ),
            # Terkonfirmasi berarti kontak sudah lolos OTP
            models.CheckConstraint(
                condition=~Q(state="confirmed") | Q(contact_verified_at__isnull=False),
                name="confirmed_requires_verified_contact",
            ),
        ]

    def __str__(self):
        return f"{self.registration_code} - {self.invitation.position.name}"

    def clean(self):
        # Aturan "LAINNYA": nama satuan wajib diketik
        if self.attendee_unit_org_id and self.attendee_unit_org.is_other:
            if not self.attendee_unit_other.strip():
                raise ValidationError(
                    {"attendee_unit_other": "Isi nama satuan bila memilih LAINNYA."}
                )

class QRDelivery(models.Model):
    class Kind(models.TextChoices):
        INITIAL = "initial", "Pengiriman awal"
        RESEND = "resend", "Kirim ulang"

    class Channel(models.TextChoices):
        WHATSAPP = "whatsapp", "WhatsApp"
        EMAIL = "email", "Email"

    class Requester(models.TextChoices):
        PARTICIPANT = "participant", "Peserta (via OTP)"
        ADMIN = "admin", "Admin"

    class Result(models.TextChoices):
        SENT = "sent", "Terkirim"
        FAILED = "failed", "Gagal"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    registration = models.ForeignKey(Registration, on_delete=models.CASCADE, related_name="qr_deliveries")
    batch_id = models.UUIDField(default=uuid.uuid4, db_index=True)  # satu aksi kirim = satu batch
    kind = models.CharField(max_length=10, choices=Kind.choices)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    destination = models.CharField(max_length=100)  # nomor/email tujuan saat itu
    requested_by = models.CharField(max_length=15, choices=Requester.choices)
    requested_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    result = models.CharField(max_length=10, choices=Result.choices)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["registration", "created_at"])]