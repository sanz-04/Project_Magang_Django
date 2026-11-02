from django.contrib import admin
from .models import Position, Invitation

@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ("name", "unit_org")
    search_fields = ("name",)


@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ("sort_order", "event", "position", "holder_name", "holder_rank", "holder_matra")
    list_filter = ("event", "holder_matra")
    search_fields = ("position__name", "holder_name")