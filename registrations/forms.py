from django import forms
from django.core.validators import RegexValidator

from invitations.excel import KNOWN_MATRA
from invitations.models import Invitation, UnitOrg
from .models import Registration
from .services import available_invitations, normalize_phone

MATRA_CHOICES = [("", "- Pilih matra -")] + [(m, m) for m in sorted(KNOWN_MATRA)]
HADIR = Registration.Attendance.HADIR
DIWAKILKAN = Registration.Attendance.DIWAKILKAN


class RegistrationForm(forms.Form):
    invitation = forms.UUIDField(
        widget=forms.HiddenInput, error_messages={"required": "Pilih jabatan terlebih dahulu."},
    )
    attendance_status = forms.ChoiceField(
        choices=Registration.Attendance.choices, widget=forms.RadioSelect,
        error_messages={"required": "Pilih status kehadiran."},
    )
    attendee_name = forms.CharField(label="Nama", max_length=150, required=False)
    attendee_rank = forms.CharField(label="Pangkat", max_length=50, required=False)
    attendee_matra = forms.ChoiceField(label="Matra", choices=MATRA_CHOICES, required=False)
    attendee_position = forms.CharField(label="Jabatan wakil", max_length=150, required=False)
    attendee_unit_org = forms.ModelChoiceField(
        label="UO", queryset=UnitOrg.objects.all(), required=False, empty_label="- Pilih UO -",
    )
    attendee_unit_other = forms.CharField(label="Nama satuan (UO lainnya)", max_length=100, required=False)
    attendee_email = forms.EmailField(label="Email wakil", max_length=100, required=False)
    absence_reason = forms.CharField(
        label="Alasan pejabat tidak hadir", required=False, widget=forms.Textarea(attrs={"rows": 3}),
    )
    contact_email = forms.EmailField(label="Email Anda (untuk OTP dan QR)", max_length=100)
    contact_phone = forms.CharField(label="Nomor HP (untuk konfirmasi)", max_length=20)

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event

    def clean_invitation(self):
        try:
            return available_invitations(self.event).get(pk=self.cleaned_data["invitation"])
        except Invitation.DoesNotExist:
            raise forms.ValidationError("Jabatan tidak tersedia atau sudah dipilih. Silakan pilih jabatan lain.")

    def clean_contact_phone(self):
        phone = normalize_phone(self.cleaned_data["contact_phone"])
        if not phone:
            raise forms.ValidationError("Nomor HP tidak valid. Contoh: 081234567890.")
        return phone

    def clean(self):
        data = super().clean()
        status, inv = data.get("attendance_status"), data.get("invitation")
        for key in ("attendee_name", "attendee_rank", "attendee_position", "attendee_unit_other", "absence_reason"):
            if key in data:
                data[key] = " ".join(data[key].split()) if key != "absence_reason" else data[key].strip()

        if status == HADIR:
            if inv:  # kolom dikosongkan: pakai data pemegang jabatan dari daftar resmi
                data["attendee_name"] = data.get("attendee_name") or inv.holder_name
                data["attendee_rank"] = data.get("attendee_rank") or inv.holder_rank
                data["attendee_matra"] = data.get("attendee_matra") or inv.holder_matra
            if not data.get("attendee_name"):
                self.add_error("attendee_name", "Nama wajib diisi.")
            data.update(attendee_position="", attendee_unit_org=None, attendee_unit_other="",
                        attendee_email="", absence_reason="")

        elif status == DIWAKILKAN:
            wajib = {
                "attendee_name": "Nama wakil wajib diisi.",
                "attendee_rank": "Pangkat wakil wajib diisi.",
                "attendee_position": "Jabatan wakil wajib diisi.",
                "attendee_matra": "Matra wakil wajib dipilih.",
                "attendee_unit_org": "UO wajib dipilih.",
                "attendee_email": "Email wakil wajib diisi.",
                "absence_reason": "Alasan pejabat tidak hadir wajib diisi.",
            }
            for key, pesan in wajib.items():
                if not data.get(key) and key not in self.errors:  # jangan dobel dengan galat format
                    self.add_error(key, pesan)
            uo = data.get("attendee_unit_org")
            if uo and uo.is_other:
                if not data.get("attendee_unit_other"):
                    self.add_error("attendee_unit_other", "Isi nama satuan bila memilih LAINNYA.")
            else:
                data["attendee_unit_other"] = ""

        elif status:  # tidak hadir: tidak ada data orang; alasan opsional
            data.update(attendee_name="", attendee_rank="", attendee_matra="", attendee_position="",
                        attendee_unit_org=None, attendee_unit_other="", attendee_email="")
        return data


class OtpForm(forms.Form):
    code = forms.CharField(
        label="Kode OTP", min_length=6, max_length=6,
        validators=[RegexValidator(r"^\d{6}$", "Kode terdiri dari 6 angka.")],
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code",
                                      "maxlength": "6", "placeholder": "123456"}),
    )