from django.contrib import admin
from .models import ScanLog


@admin.register(ScanLog)
class ScanLogAdmin(admin.ModelAdmin):
    list_display = ("scan_time", "registration", "scanned_by", "gate_location", "scan_status")
    list_filter = ("scan_status", "gate_location")
    