from django.contrib import admin
from .models import Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("event_name", "start_time", "location", "quota", "status")
    list_filter = ("status",)
    search_fields = ("event_name", "location")
    