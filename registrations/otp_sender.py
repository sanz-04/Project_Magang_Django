"""Pengiriman OTP. Saat pengembangan, WhatsApp dicetak ke terminal (pengirim tiruan)."""
import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def send_whatsapp(phone, message):
    """PENGIRIM TIRUAN. Ganti isi fungsi ini dengan panggilan API Fonnte/Wablas saat produksi."""
    print(f"\n[WA -> {phone}] {message}\n")


def send_email(email, subject, message):
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)


def dispatch_otp(registration, code):
    """Kirim OTP ke WhatsApp dan email. Kegagalan satu kanal tidak menghentikan kanal lain."""
    event_name = registration.invitation.event.event_name
    text = (f"Kode OTP pendaftaran {event_name}: {code}. "
            f"Berlaku {settings.OTP_EXPIRE_MINUTES} menit. Jangan bagikan kode ini kepada siapa pun.")
    for channel, send in (
        ("whatsapp", lambda: send_whatsapp(registration.contact_phone, text)),
        ("email", lambda: send_email(registration.contact_email, "Kode OTP Pendaftaran", text)),
    ):
        try:
            send()
        except Exception:
            logger.exception("Gagal mengirim OTP lewat %s untuk registrasi %s", channel, registration.id)