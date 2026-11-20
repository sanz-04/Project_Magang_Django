from django.contrib import admin
from .models import ScanLog


@admin.register(ScanLog)
class ScanLogAdmin(admin.ModelAdmin):
    list_display = ("scan_time", "registration", "scanned_by", "gate_location", "scan_status", "event", "detail")
    list_filter = ("scan_status", "gate_location", "event")
    search_fields = ("registration__registration__code", "scanned_by__username", "detail")
    list_select_related = ("registration", "scanned_by", "event")
    date_hierarchy = "scan_time"

    # Log audit hanya bisa dilihat
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False