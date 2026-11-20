"""Aturan bisnis scanner: verifikasi QR, tandai hadir, catat log."""
import hmac
import re
from dataclasses import asdict, dataclass, field

import jwt
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format

from registrations.models import Registration
from registrations.qr import decode_qr_token, qr_eligible
from .models import ScanLog

MAX_TOKEN_LENGTH = 1000
SUCCESS, ALREADY, INVALID, EXPIRED = "success", "already_used", "invalid", "expired"

HEADLINES = {
    SUCCESS: "AKSES DITERIMA",
    ALREADY: "TIKET SUDAH DIGUNAKAN",
    INVALID: "QR CODE TIDAK VALID / PALSU",
    EXPIRED: "QR KEDALUWARSA",
}


@dataclass
class ScanOutcome:
    result: str
    headline: str
    message: str = ""
    participant: dict | None = None
    attended_at: str = ""      # waktu hadir (untuk success / already_used)
    first_gate: str = ""       # pintu tempat tiket pertama kali dipindai
    stats: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def clean_gate(value):
    """Nama pintu: tanpa karakter kontrol, spasi dirapikan, maksimal 50 karakter."""
    value = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))
    return " ".join(value.split())[:50]


def fmt_time(dt):
    return date_format(timezone.localtime(dt), "j F Y, H:i:s") if dt else ""


def event_stats(event):
    expected = (Registration.objects.filter(invitation__event=event, state=Registration.State.CONFIRMED)
                .exclude(attendance_status=Registration.Attendance.TIDAK_HADIR))
    return {"expected": expected.count(), "attended": expected.filter(is_attended=True).count()}


def participant_info(reg):
    """Profil yang ditampilkan ke petugas. Untuk Diwakilkan: data wakil + jabatan yang diwakili."""
    inv = reg.invitation
    if reg.attendance_status == Registration.Attendance.DIWAKILKAN:
        uo = reg.attendee_unit_other if (reg.attendee_unit_org and reg.attendee_unit_org.is_other) \
            else (reg.attendee_unit_org.name if reg.attendee_unit_org else "")
        return {"is_representative": True, "name": reg.attendee_name, "rank": reg.attendee_rank,
                "position": reg.attendee_position, "unit_org": uo, "matra": reg.attendee_matra,
                "represents": inv.position.name, "registration_code": reg.registration_code}
    return {"is_representative": False, "name": reg.attendee_name, "rank": reg.attendee_rank,
            "position": inv.position.name, "unit_org": inv.position.unit_org.name,
            "matra": reg.attendee_matra, "represents": "", "registration_code": reg.registration_code}


def process_scan(event, raw_token, user, gate=""):
    """Verifikasi satu QR untuk acara tertentu. Aman terhadap scan ganda yang masuk bersamaan."""
    gate = clean_gate(gate)
    token = (raw_token or "").strip() if isinstance(raw_token, str) else ""

    def log(status, registration=None, detail=""):
        ScanLog.objects.create(registration=registration, event=event, scanned_by=user,
                               gate_location=gate, scan_status=status, detail=detail)

    def reject(result, status, detail, message, registration=None):
        log(status, registration, detail)
        return ScanOutcome(result, HEADLINES[result], message, stats=event_stats(event))

    if not token or len(token) > MAX_TOKEN_LENGTH:
        return reject(INVALID, ScanLog.ScanStatus.INVALID_TOKEN, "empty_or_too_long",
                      "QR tidak dikenali atau tidak dapat diverifikasi.")
    try:
        payload = decode_qr_token(token)
    except jwt.ExpiredSignatureError:
        return reject(EXPIRED, ScanLog.ScanStatus.EXPIRED, "jwt_expired",
                      "Masa berlaku QR telah habis. Hubungi panitia.")
    except jwt.InvalidTokenError:
        return reject(INVALID, ScanLog.ScanStatus.INVALID_TOKEN, "bad_signature_or_format",
                      "QR tidak dikenali atau tidak dapat diverifikasi.")

    now = timezone.now()
    with transaction.atomic():
        # Kunci baris pendaftaran: dua scan bersamaan untuk QR yang sama diproses satu per satu
        reg = (Registration.objects.select_for_update(of=("self",))
               .select_related("invitation__position__unit_org", "invitation__event", "attendee_unit_org")
               .filter(pk=payload["registration_id"]).first())

        if reg is None:
            return reject(INVALID, ScanLog.ScanStatus.INVALID_TOKEN, "registration_not_found",
                          "QR tidak dikenali atau tidak dapat diverifikasi.")
        if not hmac.compare_digest(reg.qr_token or "", token):
            return reject(INVALID, ScanLog.ScanStatus.INVALID_TOKEN, "token_mismatch",
                          "QR tidak dikenali atau tidak dapat diverifikasi.", reg)
        if reg.invitation.event_id != event.id:
            return reject(INVALID, ScanLog.ScanStatus.INVALID_TOKEN, "wrong_event",
                          "QR ini milik acara lain.", reg)
        if not qr_eligible(reg):
            return reject(INVALID, ScanLog.ScanStatus.INVALID_TOKEN, f"registration_{reg.state}",
                          "Pendaftaran ini sudah dibatalkan. Hubungi panitia.", reg)
        if reg.qr_expires_at is None or reg.qr_expires_at < now:
            return reject(EXPIRED, ScanLog.ScanStatus.EXPIRED, "qr_expired",
                          "Masa berlaku QR telah habis. Hubungi panitia.", reg)

        info = participant_info(reg)
        if reg.is_attended:
            first_gate = (ScanLog.objects.filter(registration=reg, scan_status=ScanLog.ScanStatus.SUCCESS)
                          .order_by("scan_time").values_list("gate_location", flat=True).first() or "")
            log(ScanLog.ScanStatus.ALREADY_SCANNED, reg, "")
            return ScanOutcome(ALREADY, HEADLINES[ALREADY],
                               "Tiket ini sudah dipakai untuk masuk. Jangan izinkan masuk lagi tanpa konfirmasi panitia.",
                               info, fmt_time(reg.attended_at), first_gate, event_stats(event))

        reg.is_attended = True
        reg.attended_at = now
        reg.save(update_fields=["is_attended", "attended_at", "updated_at"])
        log(ScanLog.ScanStatus.SUCCESS, reg, "")
        return ScanOutcome(SUCCESS, HEADLINES[SUCCESS],
                           "Perwakilan: periksa identitas wakil." if info["is_representative"] else "",
                           info, fmt_time(now), gate, event_stats(event))