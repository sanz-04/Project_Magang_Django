from django.contrib import messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST

from events.models import Event
from scanner.services import ACTIVE_EVENT_STATUSES, MANUAL_REASONS, manual_checkin, manual_undo
from .exports import build_pdf, build_xlsx
from .permissions import EXPORT_ROLES, MARK_ROLES, VIEW_ROLES, has_role, role_required
from .services import FILTERS, build_rows, event_mini, event_summary, filter_counts, filter_rows

VISIBLE_STATUSES = (Event.Status.PUBLISHED, Event.Status.ONGOING, Event.Status.COMPLETED)
PAGE_SIZE = 100


def _event(event_id):
    return get_object_or_404(Event, pk=event_id, status__in=VISIBLE_STATUSES)


@role_required(VIEW_ROLES)
def index(request):
    if getattr(request.user, "role", "") == "scanner":
        return redirect("scanner:index")
    events = Event.objects.filter(status__in=VISIBLE_STATUSES).order_by("-start_time")
    return render(request, "dashboard/index.html", {"rows": [(e, event_mini(e)) for e in events]})


@role_required(VIEW_ROLES)
def event_detail(request, event_id):
    event = _event(event_id)
    rows = build_rows(event, request.user)
    flt = request.GET.get("f", "belum")
    flt = flt if flt in FILTERS else "belum"
    q = request.GET.get("q", "").strip()[:100]
    page = Paginator(filter_rows(rows, flt, q), PAGE_SIZE).get_page(request.GET.get("page"))
    counts = filter_counts(rows)
    return render(request, "dashboard/event.html", {
        "event": event, "s": event_summary(event, rows), "page": page, "flt": flt, "q": q,
        "tabs": [(k, label, counts[k]) for k, label in FILTERS.items()],
        "can_mark": has_role(request.user, MARK_ROLES) and event.status in ACTIVE_EVENT_STATUSES,
        "can_export": has_role(request.user, EXPORT_ROLES),
        "reasons": MANUAL_REASONS, "here": request.get_full_path(),
    })


@role_required(VIEW_ROLES, api=True)
@require_GET
def summary_partial(request, event_id):
    """Potongan HTML ringkasan (hanya angka agregat) untuk pembaruan otomatis."""
    event = _event(event_id)
    html = render_to_string("dashboard/_summary.html", {"event": event, "s": event_summary(event)}, request)
    response = HttpResponse(html)
    response["Cache-Control"] = "no-store"
    return response


def _back(request, event):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(target)
    return redirect("dashboard:event", event_id=event.id)


def _flash(request, result):
    level = {"ok": messages.SUCCESS, "already": messages.WARNING}.get(result.status, messages.ERROR)
    text = result.message + (f" ({result.attended_at})" if result.status == "already" and result.attended_at else "")
    messages.add_message(request, level, text)


@role_required(MARK_ROLES)
@require_POST
def mark(request, event_id, registration_id):
    event = _event(event_id)
    _flash(request, manual_checkin(event, registration_id, request.user, request.POST.get("reason", "")))
    return _back(request, event)


@role_required(MARK_ROLES)
@require_POST
def undo(request, event_id, registration_id):
    event = _event(event_id)
    _flash(request, manual_undo(event, registration_id, request.user))
    return _back(request, event)


def _download(request, event, kind):
    rows = build_rows(event)
    summary = event_summary(event, rows)
    if kind == "xlsx":
        data, ctype = build_xlsx(event, summary, rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        data, ctype = build_pdf(event, summary, rows), "application/pdf"
    # Jejak audit: siapa yang mengunduh laporan berisi data personel (tercatat di riwayat admin)
    LogEntry.objects.log_actions(request.user.pk, [event], CHANGE, f"Export laporan kehadiran ({kind})", single_object=True)
    name = f"laporan-kehadiran-{slugify(event.event_name) or 'acara'}-{timezone.localdate():%Y%m%d}.{kind}"
    response = HttpResponse(data, content_type=ctype)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "no-store"
    return response


@role_required(EXPORT_ROLES)
@require_GET
def export_xlsx(request, event_id):
    return _download(request, _event(event_id), "xlsx")


@role_required(EXPORT_ROLES)
@require_GET
def export_pdf(request, event_id):
    return _download(request, _event(event_id), "pdf")