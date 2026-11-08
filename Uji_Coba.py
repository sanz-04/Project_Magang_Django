from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from events.models import Event
from invitations.models import Invitation
from registrations.models import Registration

event = Event.objects.first()
inv1, inv2 = list(Invitation.objects.all()[:2])
KONTAK = dict(contact_phone="081234567890", contact_email="uji@example.com")
hasil = []


def cek(nama, harus_berhasil, **kwargs):
    """Coba buat Registration; bandingkan hasilnya dengan yang diharapkan."""
    reg = None
    try:
        with transaction.atomic():
            reg = Registration.objects.create(**KONTAK, **kwargs)
        berhasil, info = True, f"dibuat, kode {reg.registration_code}"
    except IntegrityError as e:
        berhasil, info = False, "ditolak database: " + str(e).splitlines()[0]
    lulus = berhasil == harus_berhasil
    hasil.append(lulus)
    print(f"[{'LULUS' if lulus else 'GAGAL'}] {nama}")
    print(f"         -> {info}")
    return reg


print("=== UJI REGISTRATION ===")
reg1 = cek("1. Registrasi normal (hadir) di jabatan 1", True,
           invitation=inv1, attendance_status="hadir", attendee_name="Pemegang Uji 1")

cek("2. Klaim aktif kedua di jabatan yang sama", False,
    invitation=inv1, attendance_status="hadir")

cek("3. Diwakilkan tanpa alasan", False,
    invitation=inv2, attendance_status="diwakilkan",
    attendee_name="Wakil Uji", absence_reason="")

cek("4. Tidak hadir tetapi punya QR", False,
    invitation=inv2, attendance_status="tidak_hadir", qr_token="token-palsu")

cek("5. Terkonfirmasi tanpa kontak terverifikasi", False,
    invitation=inv2, attendance_status="hadir", state="confirmed")

cek("6. Diwakilkan lengkap (wakil + alasan) di jabatan 2", True,
    invitation=inv2, attendance_status="diwakilkan",
    attendee_name="Wakil Uji", absence_reason="Dinas luar")

if reg1:
    reg1.state = "released"
    reg1.save()
    cek("7. Setelah dilepas, jabatan 1 bisa diklaim lagi", True,
        invitation=inv1, attendance_status="hadir")


print("\n=== UJI MASA BERLAKU QR ===")
event.qr_valid_until = None  # hanya di memori, tidak disimpan

akhir = timezone.localtime(event.end_time)
exp = timezone.localtime(event.get_qr_expiry())
lulus = exp.date() == akhir.date() and (exp.hour, exp.minute, exp.second) == (23, 59, 59)
hasil.append(lulus)
print(f"[{'LULUS' if lulus else 'GAGAL'}] 8. Kedaluwarsa = 23:59:59 WIB di hari end_time")
print(f"         -> end_time {akhir:%d %b %Y %H:%M}, QR berlaku sampai {exp:%d %b %Y %H:%M:%S}")

event.end_time = datetime(2026, 11, 10, 1, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
exp = timezone.localtime(event.get_qr_expiry())
lulus = (exp.year, exp.month, exp.day, exp.hour, exp.minute, exp.second) == (2026, 11, 10, 23, 59, 59)
hasil.append(lulus)
print(f"[{'LULUS' if lulus else 'GAGAL'}] 9. Acara selesai 01:00 WIB tetap dihitung di tanggal WIB yang sama")
print(f"         -> QR berlaku sampai {exp:%d %b %Y %H:%M:%S}")

perpanjang = datetime(2026, 11, 11, 12, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
event.qr_valid_until = perpanjang
lulus = event.get_qr_expiry() == perpanjang
hasil.append(lulus)
print(f"[{'LULUS' if lulus else 'GAGAL'}] 10. Perpanjangan admin (qr_valid_until) dipakai")

print(f"\nHASIL: {sum(hasil)} dari {len(hasil)} uji lulus")