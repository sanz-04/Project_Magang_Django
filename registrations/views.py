from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from events.models import Event
from invitations.models import Invitation, UnitOrg
from .delivery import QrResendCooldown, QrResendLimit, check_resend_allowed, deliver_qr
from .forms import OtpForm, RegistrationForm
from .models import QRDelivery, Registration
from .otp_sender import dispatch_otp
from .qr import ensure_qr, qr_eligible, render_qr_png
from .services import (
    JabatanTidakTersedia, OtpCooldown, OtpLimitReached, RegistrationNotPending,
    available_invitations, cooldown_remaining, mask_email,
    resend_otp, start_registration, verify_otp,
)

SESSION_KEY = "reg_ids"   # daftar pendaftaran yang dimulai dari browser ini
MAX_SESSION_REGS = 20


def _open_event_or_none(event_id):
    event = get_object_or_404(Event, pk=event_id)
    return event, event.registration_open()


def register(request, event_id):
    event, is_open = _open_event_or_none(event_id)
    if not is_open:
        return render(request, "registrations/closed.html", {"event": event})

    form = RegistrationForm(request.POST or None, event=event)
    if request.method == "POST" and form.is_valid():
        try:
            reg, code = start_registration(event, form.cleaned_data)
        except JabatanTidakTersedia:
            form.add_error("invitation", "Jabatan ini baru saja dipilih orang lain. Silakan pilih jabatan lain.")
        else:
            dispatch_otp(reg, code)
            ids = request.session.get(SESSION_KEY, []) + [str(reg.id)]
            request.session[SESSION_KEY] = ids[-MAX_SESSION_REGS:]
            return redirect("registrations:verify", registration_id=reg.id)

    selected = None  # tampilkan kembali jabatan terpilih setelah validasi gagal
    raw = request.POST.get("invitation")
    if raw:
        try:
            selected = Invitation.objects.select_related("position").get(pk=raw, event=event)
        except (Invitation.DoesNotExist, ValidationError, ValueError):
            pass
    other = UnitOrg.objects.filter(is_other=True).first()
    return render(request, "registrations/register.html", {
        "event": event, "form": form, "selected": selected,
        "uo_other_id": str(other.id) if other else "",
    })


@require_GET
def jabatan_search(request, event_id):
    event, is_open = _open_event_or_none(event_id)
    if not is_open:
        return JsonResponse({"results": []})
    q = request.GET.get("q", "").strip()
    qs = available_invitations(event)
    if q:
        qs = qs.filter(Q(position__name__icontains=q) | Q(position__unit_org__name__icontains=q))
    return JsonResponse({"results": [
        {"id": str(i.id), "name": i.position.name, "uo": i.position.unit_org.name} for i in qs[:50]
    ]})


@require_GET
def jabatan_detail(request, event_id, invitation_id):
    """Data pemegang jabatan resmi untuk pengisian otomatis (hanya untuk jabatan yang masih tersedia)."""
    event, is_open = _open_event_or_none(event_id)
    if not is_open:
        raise Http404
    inv = get_object_or_404(available_invitations(event), pk=invitation_id)
    return JsonResponse({"name": inv.holder_name, "rank": inv.holder_rank, "matra": inv.holder_matra})


def _own_registration(request, registration_id):
    """Halaman OTP/selesai/QR hanya bisa dibuka dari browser yang memulai pendaftaran."""
    if str(registration_id) not in request.session.get(SESSION_KEY, []):
        raise Http404
    return get_object_or_404(
        Registration.objects.select_related("invitation__position", "invitation__event"),
        pk=registration_id,
    )


def _issue_and_send_qr(request, registration_id):
    """Setelah OTP valid: terbitkan QR (bila berhak) dan kirim ke email pengisi (+ email wakil)."""
    reg = Registration.objects.select_related("invitation__event", "invitation__position").get(pk=registration_id)
    if not qr_eligible(reg):
        return
    reg = ensure_qr(reg.id)
    rows = deliver_qr(reg, QRDelivery.Kind.INITIAL, QRDelivery.Requester.PARTICIPANT)
    if any(r.result == QRDelivery.Result.FAILED for r in rows):
        messages.warning(request, "QR belum berhasil dikirim ke semua email. "
                                  "Anda tetap dapat mengunduh QR di halaman ini.")


def verify(request, registration_id):
    reg = _own_registration(request, registration_id)
    if reg.state == Registration.State.CONFIRMED:
        return redirect("registrations:done", registration_id=reg.id)
    if reg.state != Registration.State.PENDING_OTP:
        return render(request, "registrations/released.html", {"event": reg.invitation.event})

    form = OtpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            result = verify_otp(reg.id, form.cleaned_data["code"])
        except RegistrationNotPending:
            return redirect("registrations:verify", registration_id=reg.id)
        if result.status == "ok":
            _issue_and_send_qr(request, reg.id)
            return redirect("registrations:done", registration_id=reg.id)
        if result.status == "locked":
            return render(request, "registrations/released.html", {"event": reg.invitation.event})
        if result.status == "expired":
            form.add_error("code", "Kode sudah kedaluwarsa. Minta kode baru.")
        else:
            form.add_error("code", f"Kode salah. Sisa percobaan: {result.remaining}.")
        reg.refresh_from_db()

    return render(request, "registrations/verify.html", {
        "reg": reg, "form": form, "masked_email": mask_email(reg.contact_email),
        "cooldown": cooldown_remaining(reg), "otp_minutes": settings.OTP_EXPIRE_MINUTES,
    })


@require_POST
def resend(request, registration_id):
    reg = _own_registration(request, registration_id)
    try:
        reg, code = resend_otp(reg.id)
    except RegistrationNotPending:
        return redirect("registrations:verify", registration_id=reg.id)
    except OtpCooldown as e:
        messages.error(request, f"Tunggu {e.wait_seconds} detik sebelum meminta kode baru.")
    except OtpLimitReached:
        messages.error(request, "Batas pengiriman kode tercapai. Hubungi panitia untuk bantuan.")
    else:
        dispatch_otp(reg, code)
        messages.success(request, "Kode baru telah dikirim.")
    return redirect("registrations:verify", registration_id=reg.id)


def done(request, registration_id):
    reg = _own_registration(request, registration_id)
    if reg.state != Registration.State.CONFIRMED:
        return redirect("registrations:verify", registration_id=reg.id)

    qr_ready = qr_eligible(reg) and bool(reg.qr_token)
    latest = []  # hasil pengiriman terakhir, satu baris per alamat
    if qr_ready:
        last = reg.qr_deliveries.first()
        if last:
            for d in reg.qr_deliveries.filter(batch_id=last.batch_id).order_by("created_at"):
                peran = "Anda" if d.destination.lower() == reg.contact_email.lower() else "Wakil"
                latest.append({"peran": peran, "email": mask_email(d.destination),
                               "sent": d.result == QRDelivery.Result.SENT})
    return render(request, "registrations/done.html", {"reg": reg, "qr_ready": qr_ready, "latest": latest})


@require_GET
def qr_png(request, registration_id):
    reg = _own_registration(request, registration_id)
    if not (qr_eligible(reg) and reg.qr_token):
        raise Http404
    response = HttpResponse(render_qr_png(reg.qr_token), content_type="image/png")
    response["Cache-Control"] = "no-store"
    if request.GET.get("download"):
        response["Content-Disposition"] = f'attachment; filename="tiket-qr-{reg.registration_code}.png"'
    return response


@require_POST
def resend_qr(request, registration_id):
    reg = _own_registration(request, registration_id)
    if not (qr_eligible(reg) and reg.qr_token):
        raise Http404
    try:
        check_resend_allowed(reg)
    except QrResendCooldown as e:
        messages.error(request, f"Tunggu {e.wait_seconds} detik sebelum mengirim ulang QR.")
    except QrResendLimit:
        messages.error(request, "Batas kirim ulang QR per jam tercapai. Coba lagi nanti atau hubungi panitia.")
    else:
        rows = deliver_qr(reg, QRDelivery.Kind.RESEND, QRDelivery.Requester.PARTICIPANT)
        if all(r.result == QRDelivery.Result.SENT for r in rows):
            messages.success(request, "QR telah dikirim ulang ke email terdaftar.")
        else:
            messages.warning(request, "QR belum berhasil dikirim ke semua email. Coba lagi atau hubungi panitia.")
    return redirect("registrations:done", registration_id=reg.id)