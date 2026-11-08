import uuid
from django.db import models


class UnitOrg(models.Model):
    """Daftar baku UO. Dipakai oleh jabatan dan oleh data wakil."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    is_other = models.BooleanField(default=False)          # True untuk opsi "LAINNYA"
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["is_other", "sort_order", "name"]      # LAINNYA selalu di urutan akhir
        verbose_name = "UO"
        verbose_name_plural = "UO"

    def save(self, *args, **kwargs):
        # "mabes   tni " -> "MABES TNI"
        self.name = " ".join(self.name.split()).upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Position(models.Model):
    """Master jabatan. Stabil, tidak berubah meski pemegangnya berganti."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150, unique=True)
    unit_org = models.ForeignKey(UnitOrg, on_delete=models.PROTECT, related_name="positions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Invitation(models.Model):
    """Unit undangan: satu jabatan pada satu acara."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey("events.Event", on_delete=models.CASCADE, related_name="invitations")
    position = models.ForeignKey(Position, on_delete=models.PROTECT, related_name="invitations")

    holder_name = models.CharField(max_length=150, blank=True)
    holder_rank = models.CharField(max_length=50, blank=True)
    holder_matra = models.CharField(max_length=30, blank=True)

    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order"]
        constraints = [
            models.UniqueConstraint(fields=["event", "position"], name="unique_position_per_event"),
        ]

    def __str__(self):
        return f"{self.position.name} @ {self.event}"