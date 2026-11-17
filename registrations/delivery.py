"""Pengiriman QR ke email dan pencatatannya (jejak audit)."""
import logging
import math
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone
from django.utils.formats import date_format

from .models import QRDelivery, Registration
from .qr import QrNotAvailable, qr_eligible, render_qr_png

logger = logging.getLogger(__name__)


class QrResendCooldown(Exception):
    def __init__(self, wait_seconds):
        self.wait_seconds = wait_seconds


class QrResendLimit(Exception):
    """Batas kirim ulang per jam tercapai."""


def qr_recipients(reg):
    """Penerima QR: email pengisi, ditambah email wakil bila status Diwakilkan (tanpa duplikat)."""
    recipients = [("pengisi", reg.contact_email)]
    if (reg.attendance_status == Registration.Attendance.DIWAKILKAN and reg.attendee_email
            and reg.attendee_email.lower() != reg.contact_email.lower()):
        recipients.append(("wakil", reg.attendee_email))
    return recipients


def check_resend_allowed(reg, now=None):
    """Batas kirim ulang oleh peserta: jeda antar pengiriman dan maksimal per jam."""
    now = now or timezone.now()
    last = reg.qr_deliveries.first()  # urutan terbaru lebih dulu
    if last:
        wait = math.ceil(settings.QR_RESEND_COOLDOWN_SECONDS - (now - last.created_at).total_seconds())
        if wait > 0:
            raise QrResendCooldown(wait)
    resends = (reg.qr_deliveries
               .filter(kind=QRDelivery.Kind.RESEND, requested_by=QRDelivery.Requester.PARTICIPANT,
                       created_at__gte=now - timedelta(hours=1))
               .values("batch_id").distinct().count())
    if resends >= settings.QR_RESEND_MAX_PER_HOUR:
        raise QrResendLimit


def _build_message(reg, role, address, png):
    event = reg.invitation.event
    berlaku = date_format(timezone.localtime(reg.qr_expires_at), "j F Y, H:i") + " WIB"
    if role == "wakil":
        intro = (f"Anda terdaftar sebagai WAKIL untuk jabatan {reg.invitation.position.name} "
                 f"pada acara {event.event_name}.")
    elif reg.attendance_status == Registration.Attendance.DIWAKILKAN:
        intro = (f"Jabatan {reg.invitation.position.name} pada acara {event.event_name} diwakilkan oleh "
                 f"{reg.attendee_name}. QR yang sama juga dikirim ke email wakil.")
    else:
        intro = f"Pendaftaran untuk jabatan {reg.invitation.position.name} pada acara {event.event_name} berhasil."
    body = (f"{intro}\n\n"
            f"Peserta: {reg.attendee_name}\n"
            f"Kode pendaftaran: {reg.registration_code}\n"
            f"QR berlaku sampai: {berlaku}\n\n"
            "Tunjukkan QR terlampir kepada petugas di pintu masuk. "
            "Satu QR hanya dapat dipakai satu kali dan jangan dibagikan kepada orang lain.")
    msg = EmailMessage(f"Tiket QR - {event.event_name}", body, settings.DEFAULT_FROM_EMAIL, [address])
    msg.attach(f"tiket-qr-{reg.registration_code}.png", png, "image/png")
    return msg


def deliver_qr(reg, kind, requested_by, requested_by_user=None):
    """Kirim QR yang SAMA ke semua penerima. Setiap penerima dicatat sebagai satu baris QRDelivery."""
    if not (qr_eligible(reg) and reg.qr_token):
        raise QrNotAvailable
    png = render_qr_png(reg.qr_token)
    batch = uuid.uuid4()
    rows = []
    for role, address in qr_recipients(reg):
        try:
            _build_message(reg, role, address, png).send(fail_silently=False)
            result, error = QRDelivery.Result.SENT, ""
        except Exception as exc:  # satu alamat gagal tidak menghentikan alamat lain
            logger.exception("Gagal mengirim QR ke %s (registrasi %s)", role, reg.id)
            result, error = QRDelivery.Result.FAILED, f"{type(exc).__name__}: {exc}"[:500]
        rows.append(QRDelivery.objects.create(
            registration=reg, batch_id=batch, kind=kind, channel=QRDelivery.Channel.EMAIL,
            destination=address, requested_by=requested_by, requested_by_user=requested_by_user,
            result=result, error_message=error,
        ))
    return rows