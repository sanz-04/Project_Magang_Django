from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.text import slugify

from invitations.excel import build_template_bytes, parse_workbook
from invitations.forms import ImportForm
from invitations.importer import apply_import
from .models import Event
from registrations.models import Registration
from registrations.qr import render_qr_png


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_filter = ("status",)
    search_fields = ("event_name", "location")

    def get_list_display(self, request):
        # Scanner diarahkan ke halaman pilih acara scanner saat klik "Buka".
        is_scanner = getattr(request.user, "role", "") == "scanner"

        @admin.display(description="Dashboard")
        def dashboard_link(obj):
            if obj.status == Event.Status.DRAFT:
                return "-"          # dashboard hanya untuk acara yang sudah dipublikasikan
            if is_scanner:
                return format_html('<a href="{}">Buka</a>', reverse("scanner:index"))
            return format_html('<a href="{}">Buka</a>', reverse("dashboard:event", args=[obj.pk]))

        return ("event_name", "start_time", "location", "quota", "status",
                "register_link", "import_link", dashboard_link)

    @admin.display(description="Undangan")
    def import_link(self, obj):
        url = reverse("admin:events_event_import", args=[obj.pk])
        return format_html('<a href="{}">Import dari Excel</a>', url)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Acara molor/diperpanjang: samakan masa berlaku QR yang sudah terbit (QR tidak perlu dikirim ulang)
        if change and {"end_time", "qr_valid_until"} & set(form.changed_data):
            n = (Registration.objects.filter(invitation__event=obj).exclude(qr_token="")
                 .update(qr_expires_at=obj.get_qr_expiry()))
            if n:
                self.message_user(request, f"Masa berlaku {n} QR yang sudah terbit ikut diperbarui.")

    @admin.display(description="QR pendaftaran")
    def register_link(self, obj):
        reg_url = reverse("registrations:register", args=[obj.pk])
        qr_url = reverse("admin:events_event_qr", args=[obj.pk])
        return format_html(
            '<div style="display:flex;flex-direction:column;align-items:flex-start;gap:4px;">'
            '<a href="{0}" target="_blank" title="Buka QR ukuran penuh">'
            '<img src="{0}" alt="QR Pendaftaran" width="84" height="84" '
            'style="background:#fff;border-radius:4px;display:block;" /></a>'
            '<div style="display:flex;gap:8px;white-space:nowrap;font-size:12px;">'
            '<a href="{0}?download=1">Download QR</a>'
            '<span>|</span>'
            '<a href="{1}" target="_blank">Buka link</a>'
            '</div></div>',
            qr_url,
            reg_url,
        )

    def get_urls(self):
        # URL khusus harus di depan agar tidak tertangkap pola bawaan admin
        custom = [
            path("template-undangan/", self.admin_site.admin_view(self.template_view),
                 name="events_event_template"),
            path("<uuid:event_id>/import-undangan/", self.admin_site.admin_view(self.import_view),
                 name="events_event_import"),
            path("<uuid:event_id>/qr/", self.admin_site.admin_view(self.qr_view),
                 name="events_event_qr"),
        ]
        return custom + super().get_urls()

    def qr_view(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        if not self.has_view_or_change_permission(request, event):
            raise PermissionDenied

        reg_url = request.build_absolute_uri(reverse("registrations:register", args=[event.pk]))
        response = HttpResponse(render_qr_png(reg_url), content_type="image/png")
        response["Cache-Control"] = "no-store"
        if request.GET.get("download"):
            filename = slugify(event.event_name) or str(event.pk)
            response["Content-Disposition"] = f'attachment; filename="qr-pendaftaran-{filename}.png"'
        return response

    def template_view(self, request):
        response = HttpResponse(
            build_template_bytes(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="template_undangan.xlsx"'
        return response

    def import_view(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        if not self.has_change_permission(request, event):
            raise PermissionDenied

        context = {
            **self.admin_site.each_context(request),
            "title": f"Import undangan: {event.event_name}",
            "opts": self.model._meta,
            "event": event,
        }
        if request.method == "POST":
            form = ImportForm(request.POST, request.FILES)
            if form.is_valid():
                parsed = parse_workbook(form.cleaned_data["file"])
                context["parsed"] = parsed
                context["dry_run"] = form.cleaned_data["dry_run"]
                if not parsed.errors:
                    with transaction.atomic():
                        context["summary"] = apply_import(event, parsed.rows)
                        if context["dry_run"]:
                            transaction.set_rollback(True)  # mode periksa: batalkan semua
        else:
            form = ImportForm()
        context["form"] = form
        context["current_count"] = event.invitations.count()
        return TemplateResponse(request, "invitations/import.html", context)