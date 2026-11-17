"""Aturan bisnis pendaftaran: klaim jabatan, OTP, verifikasi."""
import hashlib
import hmac
import math
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from invitations.models import Invitation
from .models import Registration

PENDING = Registration.State.PENDING_OTP
CONFIRMED = Registration.State.CONFIRMED
RELEASED = Registration.State.RELEASED


class JabatanTidakTersedia(Exception):
    """Jabatan sudah dipilih orang lain."""


class RegistrationNotPending(Exception):
    """Pendaftaran tidak lagi menunggu OTP (sudah selesai atau dilepas)."""


class OtpCooldown(Exception):
    def __init__(self, wait_seconds):
        self.wait_seconds = wait_seconds


class OtpLimitReached(Exception):
    """Batas jumlah pengiriman OTP tercapai."""


@dataclass
class OtpResult:
    status: str          # ok | wrong | expired | locked
    remaining: int = 0   # sisa percobaan (untuk status wrong)


# ---------- utilitas kontak ----------

def normalize_phone(raw):
    """081234567890 / +6281234567890 / 6281234567890 -> 6281234567890. Tidak valid -> ''."""
    digits = re.sub(r"[\s\-().]", "", raw or "")
    if digits.startswith("+"):
        digits = digits[1:]
    if not digits.isdigit():
        return ""
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    return digits if re.fullmatch(r"628\d{8,11}", digits) else ""


def mask_phone(phone):
    return phone[:4] + "*" * max(len(phone) - 8, 0) + phone[-4:]


def mask_email(email):
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


# ---------- ketersediaan jabatan ----------

def available_invitations(event, now=None):
    """Jabatan yang belum diklaim: tanpa registrasi terkonfirmasi dan tanpa klaim OTP yang masih berlaku."""
    now = now or timezone.now()
    busy = Registration.objects.filter(invitation__event=event).filter(
        Q(state=CONFIRMED) | Q(state=PENDING, otp_expires_at__gt=now)
    )
    return (Invitation.objects.filter(event=event)
            .exclude(id__in=busy.values("invitation_id"))
            .select_related("position__unit_org"))


# ---------- OTP ----------

def hash_otp(registration, code):
    msg = f"{registration.id}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()


def issue_otp(registration, now=None):
    """Siapkan OTP baru pada objek registrasi (belum disimpan). Mengembalikan kode polos."""
    now = now or timezone.now()
    code = f"{secrets.randbelow(10 ** 6):06d}"
    registration.otp_hash = hash_otp(registration, code)
    registration.otp_sent_at = now
    registration.otp_expires_at = now + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)
    registration.otp_send_count += 1
    return code


def cooldown_remaining(registration, now=None):
    now = now or timezone.now()
    if not registration.otp_sent_at:
        return 0
    elapsed = (now - registration.otp_sent_at).total_seconds()
    return max(0, math.ceil(settings.OTP_RESEND_COOLDOWN_SECONDS - elapsed))


# ---------- alur utama ----------

@transaction.atomic
def start_registration(event, data):
    """Klaim sementara satu jabatan (menunggu OTP). Aman terhadap dua orang yang submit bersamaan."""
    # Kunci baris undangan: permintaan lain untuk jabatan yang sama menunggu di sini
    invitation = Invitation.objects.select_for_update().get(pk=data["invitation"].pk, event=event)
    now = timezone.now()

    # Lepas klaim OTP yang sudah kedaluwarsa agar jabatan bisa diklaim ulang
    Registration.objects.filter(invitation=invitation, state=PENDING, otp_expires_at__lt=now) \
        .update(state=RELEASED, otp_hash="")
    if Registration.objects.filter(invitation=invitation, state__in=[PENDING, CONFIRMED]).exists():
        raise JabatanTidakTersedia

    reg = Registration(
        invitation=invitation,
        attendance_status=data["attendance_status"],
        attendee_name=data.get("attendee_name", ""),
        attendee_rank=data.get("attendee_rank", ""),
        attendee_position=data.get("attendee_position", ""),
        attendee_matra=data.get("attendee_matra", ""),
        attendee_unit_org=data.get("attendee_unit_org"),
        attendee_unit_other=data.get("attendee_unit_other", ""),
        attendee_email=data.get("attendee_email", ""),
        absence_reason=data.get("absence_reason", ""),
        contact_phone=data["contact_phone"],
        contact_email=data["contact_email"],
    )
    code = issue_otp(reg, now)
    try:
        with transaction.atomic():
            reg.save()
    except IntegrityError:  # pengaman terakhir: constraint unik di database
        raise JabatanTidakTersedia
    return reg, code


@transaction.atomic
def resend_otp(registration_id):
    reg = Registration.objects.select_for_update().get(pk=registration_id)
    if reg.state != PENDING:
        raise RegistrationNotPending
    if reg.otp_send_count >= settings.OTP_MAX_SENDS:
        raise OtpLimitReached
    wait = cooldown_remaining(reg)
    if wait > 0:
        raise OtpCooldown(wait)
    code = issue_otp(reg)
    reg.save()
    return reg, code


@transaction.atomic
def verify_otp(registration_id, code):
    reg = Registration.objects.select_for_update().get(pk=registration_id)
    if reg.state != PENDING:
        raise RegistrationNotPending
    now = timezone.now()
    if reg.otp_expires_at is None or reg.otp_expires_at < now:
        return OtpResult("expired")

    if hmac.compare_digest(reg.otp_hash, hash_otp(reg, code)):
        reg.state = CONFIRMED
        reg.contact_verified_at = now
        reg.otp_hash = ""
        reg.save()
        return OtpResult("ok")

    reg.otp_attempts += 1
    if reg.otp_attempts >= settings.OTP_MAX_ATTEMPTS:
        reg.state = RELEASED       # terlalu banyak salah: jabatan dilepas
        reg.otp_hash = ""
        reg.save()
        return OtpResult("locked")
    reg.save()
    return OtpResult("wrong", remaining=settings.OTP_MAX_ATTEMPTS - reg.otp_attempts)