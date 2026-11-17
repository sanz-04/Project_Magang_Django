"""Token QR (JWT HS256) dan gambar QR."""
from datetime import timedelta
from io import BytesIO

import jwt
import qrcode
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from qrcode.constants import ERROR_CORRECT_M

from .models import Registration

JWT_ALGORITHM = "HS256"
EXP_CUSHION = timedelta(days=30)   # sabuk pengaman; batas sebenarnya adalah qr_expires_at di database
REQUIRED_CLAIMS = ["registration_id", "event_id", "iat", "exp"]


class QrNotAvailable(Exception):
    """Pendaftaran ini tidak berhak punya QR (belum terkonfirmasi, tidak hadir, atau dilepas)."""


def qr_eligible(reg):
    return (reg.state == Registration.State.CONFIRMED
            and reg.attendance_status != Registration.Attendance.TIDAK_HADIR)


def make_qr_token(reg, issued_at, expires_at):
    payload = {
        "registration_id": str(reg.id),
        "event_id": str(reg.invitation.event_id),
        "iat": int(issued_at.timestamp()),
        "exp": int((expires_at + EXP_CUSHION).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_qr_token(token):
    """Verifikasi tanda tangan dan masa berlaku token. Gagal -> jwt.InvalidTokenError."""
    return jwt.decode(
        token, settings.JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM],
        options={"require": REQUIRED_CLAIMS}, leeway=60,
    )


@transaction.atomic
def ensure_qr(registration_id):
    """Terbitkan QR bila belum ada. Idempotent: QR yang sudah terbit tidak pernah diganti."""
    reg = Registration.objects.select_for_update().get(pk=registration_id)
    if not qr_eligible(reg):
        raise QrNotAvailable
    if not reg.qr_token:
        now = timezone.now()
        expires_at = reg.invitation.event.get_qr_expiry()
        reg.qr_token = make_qr_token(reg, now, expires_at)
        reg.qr_issued_at = now
        reg.qr_expires_at = expires_at
        reg.save()
    return reg


def render_qr_png(token, box_size=10, border=4):
    qr = qrcode.QRCode(version=None, error_correction=ERROR_CORRECT_M, box_size=box_size, border=border)
    qr.add_data(token)
    qr.make(fit=True)
    buf = BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buf)
    return buf.getvalue()