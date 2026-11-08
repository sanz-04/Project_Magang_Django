from django.contrib import admin
from .models import UnitOrg, Position, Invitation


@admin.register(UnitOrg)
class UnitOrgAdmin(admin.ModelAdmin):
    list_display = ("name", "is_other", "sort_order")
    search_fields = ("name",)


@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ("name", "unit_org")
    list_filter = ("unit_org",)
    search_fields = ("name",)


@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ("sort_order", "position", "holder_name", "holder_rank", "holder_matra", "event")
    list_filter = ("event", "holder_matra")
    search_fields = ("position__name", "holder_name")