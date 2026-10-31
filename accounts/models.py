import uuid
from django.db import models
from django.contrib.auth.models import AbstractUser
# Create your models here.

class User(AbstractUser):
    class Roles(models.TextChoices):
        SUPER_ADMIN = "super_admin", "Super Admin"
        ADMIN_EVENT = "admin_event", "Admin Event"
        SCANNER = "scanner", "Scanner"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.CharField(max_length=20, choices=Roles.choices, default=Roles.SCANNER)
    