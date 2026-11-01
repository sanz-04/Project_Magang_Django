import uuid
from django.db import models


def generate_registration_code():
    return "REG-" + uuid.uuid4().hex[:12].upper()


class Registration(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey("events.Event", on_delete=models.CASCADE, related_name="registrations")
    participant = models.ForeignKey("participants.Participant", on_delete=models.CASCADE, related_name="registrations")
    registration_code = models.CharField(max_length=30, unique=True, default=generate_registration_code)

    # OTP
    otp_hash = models.CharField(max_length=128, blank=True)
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    otp_sent_at = models.DateTimeField(null=True, blank=True)
    otp_attempts = models.PositiveSmallIntegerField(default=0)
    otp_verified = models.BooleanField(default=False)

    # Tiket
    qr_token = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    # Presensi
    is_attended = models.BooleanField(default=False)
    attended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "participant"], name="unique_participant_per_event"),
        ]

    def __str__(self):
        return f"{self.registration_code} - {self.participant.full_name}"
    