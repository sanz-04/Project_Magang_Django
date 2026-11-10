from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from events.models import Event
from invitations.models import Invitation, UnitOrg
from registrations.models import Registration

event = Event.objects.first()
inv1, inv2 = list(Invitation.objects.all()[:2])
lainnya = UnitOrg.objects.get(is_other=True)
KONTAK = dict(contact_phone="081234567890", contact_email="uji@example.com")
WAKIL = dict(attendee_name="Wakil Uji", attendee_rank="BINTANG 2", attendee_position="ASISTEN UJI",
             attendee_matra="TNI AD", attendee_unit_org=inv2.position.unit_org,
             absence_reason="Dinas luar")
hasil = []


def lapor(nomor_nama, lulus, info):
    hasil.append(lulus)
    print(f"[{'LULUS' if lulus else 'GAGAL'}] {nomor_nama}")
    print(f"         -> {info}")


def cek(nama, harus_berhasil, **kwargs):
    """Coba buat Registration; bandingkan hasilnya dengan yang diharapkan."""
    reg = None
    try:
        with transaction.atomic():
            reg = Registration.objects.create(**KONTAK, **kwargs)
        berhasil, info = True, f"dibuat, kode {reg.registration_code}"
    except IntegrityError as e:
        berhasil, info = False, "ditolak database: " + str(e).splitlines()[0]
    lapor(nama, berhasil == harus_berhasil, info)
    return reg


print("=== UJI REGISTRATION ===")
reg1 = cek("1. Registrasi normal (hadir) di jabatan 1", True,
           invitation=inv1, attendance_status="hadir", attendee_name="Pemegang Uji 1")

cek("2. Klaim aktif kedua di jabatan yang sama", False,
    invitation=inv1, attendance_status="hadir")

cek("3. Diwakilkan tanpa alasan", False,
    invitation=inv2, attendance_status="diwakilkan", **{**WAKIL, "absence_reason": ""})

cek("4. Diwakilkan tanpa UO", False,
    invitation=inv2, attendance_status="diwakilkan", **{**WAKIL, "attendee_unit_org": None})

cek("5. Tidak hadir tetapi punya QR", False,
    invitation=inv2, attendance_status="tidak_hadir", qr_token="token-palsu")

cek("6. Terkonfirmasi tanpa kontak terverifikasi", False,
    invitation=inv2, attendance_status="hadir", state="confirmed")

cek("7. Diwakilkan lengkap (data wakil + UO + alasan) di jabatan 2", True,
    invitation=inv2, attendance_status="diwakilkan", **WAKIL)

if reg1:
    reg1.state = "released"
    reg1.save()
    cek("8. Setelah dilepas, jabatan 1 bisa diklaim lagi", True,
        invitation=inv1, attendance_status="hadir")


print("\n=== UJI DAFTAR UO ===")
try:
    with transaction.atomic():
        UnitOrg(name=" mabes   tni ").save()
    lapor("9. Penulisan UO beragam dianggap duplikat", False, "dibuat (UO 'MABES TNI' belum ada?)")
except IntegrityError as e:
    lapor("9. Penulisan UO beragam dianggap duplikat", True,
          "ditolak database: " + str(e).splitlines()[0])

reg_x = Registration(invitation=inv2, attendance_status="diwakilkan", **{**WAKIL, "attendee_unit_org": lainnya},
                     attendee_unit_other="", **KONTAK)
try:
    reg_x.full_clean()
    lapor("10. UO LAINNYA tanpa nama satuan", False, "lolos validasi")
except ValidationError as e:
    lapor("10. UO LAINNYA tanpa nama satuan", "attendee_unit_other" in e.message_dict,
          "ditolak validasi: " + str(e.message_dict.get("attendee_unit_other")))

try:
    with transaction.atomic():
        inv1.position.unit_org.delete()
    lapor("11. UO yang masih dipakai tidak bisa dihapus", False, "terhapus")
except ProtectedError:
    lapor("11. UO yang masih dipakai tidak bisa dihapus", True, "ditolak (ProtectedError)")


print("\n=== UJI MASA BERLAKU QR ===")
event.qr_valid_until = None  # hanya di memori, tidak disimpan

akhir = timezone.localtime(event.end_time)
exp = timezone.localtime(event.get_qr_expiry())
lapor("12. Kedaluwarsa = 23:59:59 WIB di hari end_time",
      exp.date() == akhir.date() and (exp.hour, exp.minute, exp.second) == (23, 59, 59),
      f"end_time {akhir:%d %b %Y %H:%M}, QR berlaku sampai {exp:%d %b %Y %H:%M:%S}")

event.end_time = datetime(2026, 11, 10, 1, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
exp = timezone.localtime(event.get_qr_expiry())
lapor("13. Acara selesai 01:00 WIB tetap dihitung di tanggal WIB yang sama",
      (exp.year, exp.month, exp.day, exp.hour, exp.minute, exp.second) == (2026, 11, 10, 23, 59, 59),
      f"QR berlaku sampai {exp:%d %b %Y %H:%M:%S}")

perpanjang = datetime(2026, 11, 11, 12, 0, tzinfo=ZoneInfo("Asia/Jakarta"))
event.qr_valid_until = perpanjang
lapor("14. Perpanjangan admin (qr_valid_until) dipakai",
      event.get_qr_expiry() == perpanjang, f"berlaku sampai {perpanjang:%d %b %Y %H:%M}")

print(f"\nHASIL: {sum(hasil)} dari {len(hasil)} uji lulus")