from django import forms

MAX_UPLOAD_MB = 5


class ImportForm(forms.Form):
    file = forms.FileField(label="File Excel (.xlsx)")
    dry_run = forms.BooleanField(
        label="Hanya periksa dulu (tidak menyimpan apa pun)", required=False, initial=True,
    )

    def clean_file(self):
        f = self.cleaned_data["file"]
        if not f.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("Format file harus .xlsx.")
        if f.size > MAX_UPLOAD_MB * 1024 * 1024:
            raise forms.ValidationError(f"Ukuran file maksimal {MAX_UPLOAD_MB} MB.")
        return f