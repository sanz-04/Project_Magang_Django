import json
from functools import wraps

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST

from events.models import Event
from .services import clean_gate, event_stats, process_scan

SCANNER_ROLES = {"scanner", "super_admin"}
ACTIVE_STATUSES = (Event.Status.PUBLISHED, Event.Status.ONGOING)
LOGIN_URL = reverse_lazy("scanner:login")


class ScannerLoginView(LoginView):
    template_name = "scanner/login.html"
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        return reverse("scanner:index")


def _allowed(user):
    return user.is_authenticated and user.is_active and getattr(user, "role", "") in SCANNER_ROLES


def scanner_required(view):
    """Halaman scanner: harus login dengan role scanner (atau super_admin)."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{LOGIN_URL}?next={request.get_full_path()}")
        if not _allowed(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def scanner_api(view):
    """Endpoint scan: JSON 401/403 (bukan redirect) agar halaman scanner bisa menampilkan pesannya."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"result": "auth", "message": "Sesi habis. Login ulang."}, status=401)
        if not _allowed(request.user):
            return JsonResponse({"result": "auth", "message": "Akun ini tidak berhak memindai."}, status=403)
        return view(request, *args, **kwargs)
    return wrapper


@scanner_required
def index(request):
    events = Event.objects.filter(status__in=ACTIVE_STATUSES).order_by("start_time")
    rows = [(e, event_stats(e)) for e in events]
    return render(request, "scanner/index.html", {"rows": rows})


@scanner_required
def scan_page(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    if event.status not in ACTIVE_STATUSES:
        messages.error(request, "Acara ini tidak aktif untuk dipindai.")
        return redirect("scanner:index")
    gate = clean_gate(request.GET.get("gate")) or "Pintu 1"
    return render(request, "scanner/scan.html", {"event": event, "gate": gate, "stats": event_stats(event)})


@scanner_api
@require_POST
def scan_api(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    if event.status not in ACTIVE_STATUSES:
        return JsonResponse({"result": "closed", "message": "Acara ini tidak aktif untuk dipindai."}, status=409)
    try:
        body = json.loads(request.body or b"{}")
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        return JsonResponse({"result": "error", "message": "Permintaan tidak valid."}, status=400)

    outcome = process_scan(event, body.get("token"), request.user, body.get("gate", ""))
    response = JsonResponse(outcome.to_dict())
    response["Cache-Control"] = "no-store"
    return response


@require_POST
def scanner_logout(request):
    logout(request)
    return redirect("scanner:login")