import uuid
from django.db import models


class Participant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    identity_number = models.CharField(max_length=50, unique=True)  # NRP / NIK
    full_name = models.CharField(max_length=100)
    rank = models.CharField(max_length=50, blank=True)              # Pangkat
    position = models.CharField(max_length=100, blank=True)         # Jabatan
    unit_institution = models.CharField(max_length=100, blank=True) # Kesatuan / Instansi
    email = models.EmailField(max_length=100, null=True, blank=True)
    phone_number = models.CharField(max_length=20, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.rank} {self.full_name} ({self.identity_number})".strip()