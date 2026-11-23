import uuid
from django.conf import settings
from django.db import models


class ScanLog(models.Model):
    class ScanStatus(models.TextChoices):
        SUCCESS = "success", "Success"
        ALREADY_SCANNED = "already_scanned_error", "Already Scanned"
        INVALID_TOKEN = "invalid_token_error", "Invalid Token"
        EXPIRED = "expired_error", "Expired"
        MANUAL = "manual_checkin", "Manual Check-in"
        MANUAL_UNDO = "manual_checkin_undone", "Manual Check-in Dibatalkan"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    registration = models.ForeignKey(
        "registrations.Registration", on_delete=models.SET_NULL, null=True, blank=True, related_name="scan_logs",
    )
    event = models.ForeignKey(
        "events.Event", on_delete=models.SET_NULL, null=True, blank=True, related_name="scan_logs"
    )
    scanned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="scan_logs",
    )
    scan_time = models.DateTimeField(auto_now_add=True)
    gate_location = models.CharField(max_length=50, blank=True)
    scan_status = models.CharField(max_length=30, choices=ScanStatus.choices)
    detail = models.CharField(max_length=100, blank=True)  # alasan singkat penolakan (untuk audit)

    class Meta:
        ordering = ["-scan_time"]
        indexes = [models.Index(fields=["event", "scan_time"])]

    def __str__(self):
        return f"{self.scan_status} @ {self.scan_time:%Y-%m-%d %H:%M:%S}"