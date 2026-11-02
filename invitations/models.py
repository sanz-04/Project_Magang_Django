import uuid
from django.db import models

class Position(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150, unique=True)
    unit_org = models.CharField(max_length=150, blank=True)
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

    # Pemegang jabatan resmi menurut daftar Excel (snapshot per acara)
    holder_name = models.CharField(max_length=150, blank=True)
    holder_rank = models.CharField(max_length=50, blank=True)    # kolom PANGKAT
    holder_matra = models.CharField(max_length=30, blank=True)   # kolom MATRA

    sort_order = models.PositiveIntegerField(default=0)          # kolom NO URUT
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order"]
        constraints = [
            models.UniqueConstraint(fields=["event", "position"], name="unique_position_per_event"),
        ]

    def __str__(self):
        return f"{self.position.name} @ {self.event}"