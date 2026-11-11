import uuid
from django.db import models
from django.utils import timezone

class Event(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ONGOING = "ongoing", "Ongoing"
        COMPLETED = "completed", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    location = models.CharField(max_length=150, blank=True)
    quota = models.PositiveIntegerField(default=0)
    registration_deadline = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    qr_valid_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-start_time"]

    def __str__(self):
        return self.event_name
    
    def get_qr_expiry(self):
        """QR berlaku sampai akhir hari acara (WIB), kecuali admin memperpanjang."""
        if self.qr_valid_until:
            return self.qr_valid_until
        end_local = timezone.localtime(self.end_time)
        return end_local.replace(hour=23, minute=59, second=59, microsecond=0)

    def registration_open(self):
        """Form pendaftaran publik hanya aktif untuk acara published/ongoing dan sebelum batas waktu."""
        if self.status not in (self.Status.PUBLISHED, self.Status.ONGOING):
            return False
        return self.registration_deadline is None or timezone.now() <= self.registration_deadline