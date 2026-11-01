from django.contrib import admin
from .models import Participant


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = ("identity_number", "full_name", "rank", "position", "unit_institution")
    search_fields = ("identity_number", "full_name", "unit_institution")
    