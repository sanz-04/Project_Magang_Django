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

from datetime import timedelta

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
            message = "Tiket ini sudah dipakai untuk masuk. Jangan izinkan masuk lagi tanpa konfirmasi panitia."
            if reg.attended_method == "manual":
                last = (ScanLog.objects.filter(registration=reg, scan_status=ScanLog.ScanStatus.MANUAL)
                        .select_related("scanned_by").first())
                oleh = last.scanned_by.username if last and last.scanned_by else "petugas"
                first_gate = "Manual"
                message = (f"Peserta ini sudah dicatat HADIR secara manual oleh {oleh}. "
                           "Jangan izinkan masuk lagi tanpa konfirmasi panitia.")
            else:
                first_gate = (ScanLog.objects.filter(registration=reg, scan_status=ScanLog.ScanStatus.SUCCESS)
                              .order_by("scan_time").values_list("gate_location", flat=True).first() or "")
            log(ScanLog.ScanStatus.ALREADY_SCANNED, reg, "")
            return ScanOutcome(ALREADY, HEADLINES[ALREADY], message,
                               info, fmt_time(reg.attended_at), first_gate, event_stats(event))

        reg.is_attended = True
        reg.attended_at = now
        reg.attended_method = "qr"
        reg.save(update_fields=["is_attended", "attended_at", "attended_method", "updated_at"])
        log(ScanLog.ScanStatus.SUCCESS, reg, "")
        return ScanOutcome(SUCCESS, HEADLINES[SUCCESS],
                           "Perwakilan: periksa identitas wakil." if info["is_representative"] else "",
                           info, fmt_time(now), gate, event_stats(event))

    # ======================= ABSEN MANUAL (MC / petugas ruangan) =======================

MANUAL_REASONS = {
    "absen_ruangan": "Absen di ruangan (MC)",
    "qr_tidak_terbaca": "QR tidak terbaca",
    "tanpa_qr": "Peserta tidak membawa QR / HP mati",
    "lainnya": "Lainnya",
}
MANUAL_GATE = "Manual"
UNDO_WINDOW = timedelta(minutes=10)
ACTIVE_EVENT_STATUSES = ("published", "ongoing")


@dataclass
class ManualResult:
    status: str        # ok | already | not_eligible | not_found | invalid_reason | closed | not_manual | forbidden | window_expired
    message: str
    name: str = ""
    attended_at: str = ""


def manual_checkin(event, registration_id, user, reason):
    """Tandai hadir secara manual. Hanya pendaftaran terkonfirmasi yang akan hadir. Selalu tercatat di ScanLog."""
    if reason not in MANUAL_REASONS:
        return ManualResult("invalid_reason", "Pilih alasan absen manual terlebih dahulu.")
    if event.status not in ACTIVE_EVENT_STATUSES:
        return ManualResult("closed", "Acara ini tidak aktif. Absen manual tidak dapat dilakukan.")
    now = timezone.now()
    with transaction.atomic():
        reg = (Registration.objects.select_for_update(of=("self",))
               .select_related("invitation__position", "invitation__event")
               .filter(pk=registration_id, invitation__event=event).first())
        if reg is None:
            return ManualResult("not_found", "Pendaftaran tidak ditemukan di acara ini.")
        if not qr_eligible(reg):
            return ManualResult("not_eligible", "Hanya peserta terkonfirmasi yang akan hadir yang dapat diabsen.",
                                reg.attendee_name)
        if reg.is_attended:
            cara = "secara manual" if reg.attended_method == "manual" else "lewat scan QR"
            return ManualResult("already", f"{reg.attendee_name} sudah tercatat hadir {cara}.",
                                reg.attendee_name, fmt_time(reg.attended_at))
        reg.is_attended = True
        reg.attended_at = now
        reg.attended_method = "manual"
        reg.save(update_fields=["is_attended", "attended_at", "attended_method", "updated_at"])
        ScanLog.objects.create(registration=reg, event=event, scanned_by=user, gate_location=MANUAL_GATE,
                               scan_status=ScanLog.ScanStatus.MANUAL, detail=f"manual:{reason}")
        return ManualResult("ok", f"{reg.attendee_name} ditandai hadir.", reg.attendee_name, fmt_time(now))


def manual_undo(event, registration_id, user):
    """Batalkan penandaan manual. Petugas yang menandai hanya dalam 10 menit; super_admin kapan saja."""
    now = timezone.now()
    with transaction.atomic():
        reg = (Registration.objects.select_for_update(of=("self",))
               .filter(pk=registration_id, invitation__event=event).first())
        if reg is None:
            return ManualResult("not_found", "Pendaftaran tidak ditemukan di acara ini.")
        if not reg.is_attended or reg.attended_method != "manual":
            return ManualResult("not_manual", "Hanya kehadiran yang dicatat manual yang dapat dibatalkan di sini.",
                                reg.attendee_name)
        last = (ScanLog.objects.filter(registration=reg, scan_status=ScanLog.ScanStatus.MANUAL)
                .order_by("-scan_time").first())
        is_super = getattr(user, "role", "") == "super_admin"
        if not is_super:
            if last is None or last.scanned_by_id != user.id:
                return ManualResult("forbidden", "Hanya petugas yang menandai yang dapat membatalkan.", reg.attendee_name)
            if now - last.scan_time > UNDO_WINDOW:
                return ManualResult("window_expired", "Batas waktu pembatalan (10 menit) sudah lewat. Hubungi admin.",
                                    reg.attendee_name)
        reg.is_attended = False
        reg.attended_at = None
        reg.attended_method = ""
        reg.save(update_fields=["is_attended", "attended_at", "attended_method", "updated_at"])
        ScanLog.objects.create(registration=reg, event=event, scanned_by=user, gate_location=MANUAL_GATE,
                               scan_status=ScanLog.ScanStatus.MANUAL_UNDO, detail="manual_undo")
        return ManualResult("ok", f"Penandaan hadir {reg.attendee_name} dibatalkan.", reg.attendee_name)