"""Pengiriman OTP. OTP hanya lewat email (keputusan: aturan WhatsApp terlalu banyak)."""
import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def send_email(email, subject, message):
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)


def dispatch_otp(registration, code):
    """Kirim OTP ke email pengisi form. Kegagalan dicatat di log; peserta bisa meminta kirim ulang."""
    event_name = registration.invitation.event.event_name
    text = (f"Kode OTP pendaftaran {event_name}: {code}\n\n"
            f"Berlaku {settings.OTP_EXPIRE_MINUTES} menit. Jangan bagikan kode ini kepada siapa pun.")
    try:
        send_email(registration.contact_email, "Kode OTP Pendaftaran", text)
    except Exception:
        logger.exception("Gagal mengirim OTP lewat email untuk registrasi %s", registration.id)