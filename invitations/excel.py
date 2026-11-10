"""Pembaca file Excel undangan. Murni Python (tanpa Django) supaya mudah diuji."""
from dataclasses import dataclass, field
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

OTHER_UO_NAME = "LAINNYA"
KNOWN_MATRA = {"TNI AD", "TNI AL", "TNI AU"}
HEADER_KEYS = ("nama", "jabatan", "pangkat", "matra", "uo")
MAX_LEN = {"jabatan": 150, "nama": 150, "pangkat": 50, "matra": 30, "uo": 100}
HEADER_SCAN_ROWS = 15


def clean_text(value):
    """Hapus spasi di ujung dan spasi ganda; None menjadi teks kosong."""
    if value is None:
        return ""
    return " ".join(str(value).split())


@dataclass
class ParsedRow:
    row_number: int
    jabatan: str
    uo: str
    nama: str
    pangkat: str
    matra: str
    sort_order: int


@dataclass
class ParseResult:
    rows: list = field(default_factory=list)
    errors: list = field(default_factory=list)    # (nomor baris, pesan). Ada error = tidak disimpan
    warnings: list = field(default_factory=list)  # (nomor baris, pesan). Tidak menghentikan import
    skipped: int = 0                              # baris kosong, judul grup, penomoran kolom


def parse_workbook(file_obj):
    result = ParseResult()
    try:
        wb = load_workbook(file_obj, data_only=True)
        all_rows = list(wb.active.iter_rows(values_only=True))
    except Exception:
        result.errors.append((0, "File tidak bisa dibaca. Pastikan formatnya .xlsx yang valid."))
        return result

    # 1. Cari baris header: yang memuat kolom JABATAN dan UO
    header_idx, col = None, {}
    for i, row in enumerate(all_rows[:HEADER_SCAN_ROWS]):
        labels = {}
        for j, cell in enumerate(row):
            label = clean_text(cell).upper()
            if label:
                labels.setdefault(label, j)
        if "JABATAN" in labels and "UO" in labels:
            header_idx = i
            col = {key: labels[key.upper()] for key in HEADER_KEYS if key.upper() in labels}
            break
    if header_idx is None:
        result.errors.append((0, "Baris header tidak ditemukan. Harus ada kolom JABATAN dan UO "
                                 "(gunakan template yang disediakan)."))
        return result

    # 2. Baca baris-baris di bawah header
    seen = {}  # jabatan -> nomor baris pertama
    for i in range(header_idx + 1, len(all_rows)):
        row, nomor = all_rows[i], i + 1

        def cell(key):
            j = col.get(key)
            return clean_text(row[j]) if j is not None and j < len(row) else ""

        data = {key: cell(key) for key in HEADER_KEYS}
        filled = [c for c in row if clean_text(c)]

        # Lewati: baris kosong / judul di kolom lain, judul grup (1 sel), baris penomoran kolom (semua angka)
        if (not any(data.values()) or len(filled) <= 1
                or all(isinstance(c, (int, float)) for c in filled)):
            result.skipped += 1
            continue

        jabatan, uo = data["jabatan"].upper(), data["uo"].upper()
        nama, pangkat, matra = data["nama"], data["pangkat"].upper(), data["matra"].upper()

        row_ok = True
        if not jabatan:
            result.errors.append((nomor, "JABATAN kosong.")); row_ok = False
        if not uo:
            result.errors.append((nomor, "UO kosong.")); row_ok = False
        elif uo == OTHER_UO_NAME:
            result.errors.append((nomor, f"UO '{OTHER_UO_NAME}' dicadangkan untuk pilihan di form. "
                                         "Tulis nama satuan yang sebenarnya.")); row_ok = False
        for key, value in (("jabatan", jabatan), ("uo", uo), ("nama", nama),
                           ("pangkat", pangkat), ("matra", matra)):
            if len(value) > MAX_LEN[key]:
                result.errors.append((nomor, f"{key.upper()} terlalu panjang (maks {MAX_LEN[key]} karakter).")); row_ok = False
        if jabatan:
            if jabatan in seen:
                result.errors.append((nomor, f"JABATAN '{jabatan}' ganda (sudah ada di baris {seen[jabatan]})."))
                row_ok = False
            else:
                seen[jabatan] = nomor
        if not row_ok:
            continue

        if not nama:
            result.warnings.append((nomor, f"Pemegang jabatan (NAMA) kosong untuk '{jabatan}'."))
        if matra and matra not in KNOWN_MATRA:
            result.warnings.append((nomor, f"MATRA '{matra}' tidak dikenal (biasanya TNI AD / TNI AL / TNI AU)."))

        result.rows.append(ParsedRow(nomor, jabatan, uo, nama, pangkat, matra, len(result.rows) + 1))

    if not result.errors and not result.rows:
        result.errors.append((0, "Tidak ada baris data yang ditemukan di bawah header."))
    return result


def build_template_bytes():
    """Template Excel standar (FR-02)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "UNDANGAN"
    ws.append(["NO URUT", "NAMA", "JABATAN", "PANGKAT", "MATRA", "UO"])
    ws.append([1, "CONTOH NAMA, S.H.", "CONTOH JABATAN", "BINTANG 3", "TNI AD", "MABES TNI"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for letter, width in zip("ABCDEF", (10, 38, 38, 14, 12, 18)):
        ws.column_dimensions[letter].width = width
    ws.freeze_panes = "A2"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()