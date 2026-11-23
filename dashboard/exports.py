"""Laporan kehadiran: Excel dan PDF. Tidak memuat nomor HP maupun email peserta (data seminimal mungkin)."""
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from django.utils.formats import date_format
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OLIVE, OLIVE_DARK, GOLD, STRIPE = "2C3E2D", "1E2C1F", "C5A059", "F8FAF8"
METHOD = {"qr": "Scan QR", "manual": "Manual"}


def safe_cell(value):
    """Cegah formula Excel dari data yang diketik publik (=, +, -, @): jadikan teks biasa."""
    if value is None:
        return ""
    s = str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def fmt_dt(dt, pattern="j F Y, H:i:s"):
    return date_format(timezone.localtime(dt), pattern) if dt else ""


def _kehadiran(r):
    if r["kind"] == "expected":
        return "Ya" if r["attended"] else "Belum"
    return "-"


def _row_values(i, r):
    status = {"belum": "Hadir (belum melapor)", "hadir": "Hadir (sudah melapor)"}.get(r["status"], r["status_label"])
    if r["kind"] == "expected" and r["is_rep"]:
        status = status.replace("Hadir", "Diwakilkan")
    return [i, r["jabatan"], r["uo"] if r["kind"] != "belum_merespons" else "", r["holder"],
            status, r["name"] if r["kind"] == "expected" else "", r["rank"] if r["kind"] == "expected" else "",
            r["position"] if r["kind"] == "expected" and r["is_rep"] else "",
            r["uo"] if r["kind"] == "expected" else "", r["matra"] if r["kind"] == "expected" else "",
            r["reason"], _kehadiran(r), fmt_dt(r["attended_at"]), METHOD.get(r["method"], ""), r["gate"]]


HEADERS = ["No", "Jabatan", "UO Jabatan", "Pemegang jabatan (daftar resmi)", "Status pendaftaran", "Nama peserta",
           "Pangkat", "Jabatan wakil", "UO peserta", "Matra", "Alasan pejabat tidak hadir", "Kehadiran",
           "Waktu hadir", "Metode", "Pintu / sumber"]


def build_xlsx(event, summary, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Ringkasan"
    head_fill = PatternFill("solid", fgColor=OLIVE_DARK)
    ws["A1"] = "LAPORAN KEHADIRAN"; ws["A1"].font = Font(bold=True, size=14, color=OLIVE)
    ws["A2"] = safe_cell(event.event_name); ws["A2"].font = Font(bold=True, size=12)
    ws["A3"] = f"{fmt_dt(event.start_time, 'j F Y, H:i')} · {safe_cell(event.location)}"
    ws["A4"] = f"Dibuat: {fmt_dt(timezone.now())} WIB"

    def table(start, title, header, data):
        ws.cell(start, 1, title).font = Font(bold=True, color=OLIVE)
        for j, h in enumerate(header, 1):
            c = ws.cell(start + 1, j, h); c.font = Font(bold=True, color="FFFFFF"); c.fill = head_fill
        for i, rowv in enumerate(data, start + 2):
            for j, v in enumerate(rowv, 1):
                ws.cell(i, j, safe_cell(v) if isinstance(v, str) else v)
        return start + 3 + len(data)

    n = table(6, "Ringkasan", ["Indikator", "Jumlah"], [
        ("Total undangan (jabatan)", summary["total_invitations"]),
        ("Terkonfirmasi (OTP valid)", summary["confirmed"]),
        ("  Hadir sendiri", summary["hadir"]), ("  Diwakilkan", summary["diwakilkan"]),
        ("  Tidak hadir", summary["tidak_hadir"]), ("Belum merespons", summary["belum_merespons"]),
        ("Akan hadir (hadir + diwakilkan)", summary["expected"]),
        ("Sudah hadir di lokasi", summary["attended"]), ("Belum melapor", summary["not_yet"]),
        ("Tingkat kedatangan (%)", summary["attendance_rate"]),
        ("Hadir via scan QR", summary["methods"]["qr"]), ("Hadir via absen manual", summary["methods"]["manual"])])
    n = table(n, "Per Matra", ["Matra", "Akan hadir", "Sudah hadir", "%"],
              [(b["name"], b["expected"], b["attended"], b["pct"]) for b in summary["by_matra"]])
    n = table(n, "Per UO", ["UO", "Akan hadir", "Sudah hadir", "%"],
              [(b["name"], b["expected"], b["attended"], b["pct"]) for b in summary["by_uo"]])
    n = table(n, "Per pintu", ["Pintu / sumber", "Jumlah"], [(g["gate"], g["count"]) for g in summary["by_gate"]])
    table(n, "Per jam kedatangan", ["Jam", "Jumlah"], [(h["hour"], h["count"]) for h in summary["by_hour"]])
    ws.column_dimensions["A"].width = 38
    for col in "BCD":
        ws.column_dimensions[col].width = 16

    ws2 = wb.create_sheet("Daftar Kehadiran")
    for j, h in enumerate(HEADERS, 1):
        c = ws2.cell(1, j, h); c.font = Font(bold=True, color="FFFFFF"); c.fill = head_fill
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for i, r in enumerate(rows, 1):
        for j, v in enumerate(_row_values(i, r), 1):
            cell = ws2.cell(i + 1, j, safe_cell(v) if isinstance(v, str) else v)
            if i % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=STRIPE)
    for j, w in enumerate([5, 34, 16, 30, 22, 30, 16, 26, 16, 10, 28, 11, 24, 11, 14], 1):
        ws2.column_dimensions[get_column_letter(j)].width = w
    ws2.freeze_panes = "C2"
    ws2.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{len(rows) + 1}"
    buf = BytesIO(); wb.save(buf)
    return buf.getvalue()


def build_pdf(event, summary, rows):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm, title=f"Laporan Kehadiran - {event.event_name}")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=15, textColor=colors.HexColor("#" + OLIVE), alignment=0)
    body = ParagraphStyle("b", parent=ss["Normal"], fontSize=8.5, leading=10.5)
    small = ParagraphStyle("s", parent=ss["Normal"], fontSize=7.5, leading=9)
    P = lambda t, st=small: Paragraph(escape(str(t)), st)      # escape: nama dari publik tidak boleh dianggap markup

    els = [Paragraph("LAPORAN KEHADIRAN", h1), P(event.event_name, ParagraphStyle("e", parent=body, fontSize=11, leading=14)),
           P(f"{fmt_dt(event.start_time, 'j F Y, H:i')} · {event.location} · dibuat {fmt_dt(timezone.now(), 'j F Y, H:i')} WIB", body),
           Spacer(1, 4 * mm)]

    ring = [["Total undangan", summary["total_invitations"], "Akan hadir", summary["expected"]],
            ["Terkonfirmasi", summary["confirmed"], "Sudah hadir", summary["attended"]],
            ["Tidak hadir", summary["tidak_hadir"], "Belum melapor", summary["not_yet"]],
            ["Belum merespons", summary["belum_merespons"], "Tingkat kedatangan", f"{summary['attendance_rate']}%"],
            ["Via scan QR / manual", f"{summary['methods']['qr']} / {summary['methods']['manual']}", "Diwakilkan", summary["diwakilkan"]]]
    t = Table([[P(c, body) for c in row] for row in ring], colWidths=[48 * mm, 28 * mm, 48 * mm, 28 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D6DDD6")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EFF3EF")),
                           ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EFF3EF"))]))
    els += [t, Spacer(1, 4 * mm)]

    def mini(title, header, data):
        rowsx = [[P(h, small) for h in header]] + [[P(c, small) for c in d] for d in data] or [[P("-")]]
        tb = Table(rowsx, colWidths=[52 * mm] + [24 * mm] * (len(header) - 1), repeatRows=1)
        tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + OLIVE_DARK)),
                                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#D6DDD6"))]))
        return [P(title, ParagraphStyle("t", parent=body, fontName="Helvetica-Bold")), tb, Spacer(1, 3 * mm)]

    els += mini("Kehadiran per Matra", ["Matra", "Akan hadir", "Sudah hadir", "%"],
                [(b["name"], b["expected"], b["attended"], f"{b['pct']}%") for b in summary["by_matra"]])
    els += mini("Kehadiran per UO", ["UO", "Akan hadir", "Sudah hadir", "%"],
                [(b["name"], b["expected"], b["attended"], f"{b['pct']}%") for b in summary["by_uo"]])

    els.append(P("Daftar kehadiran", ParagraphStyle("t2", parent=body, fontName="Helvetica-Bold", fontSize=10, spaceBefore=6)))
    data = [[P(h, small) for h in ["No", "Nama / Pangkat", "Jabatan", "UO", "Matra", "Status", "Waktu hadir", "Metode"]]]
    for i, r in enumerate(rows, 1):
        nama = (r["name"] + (f" ({r['rank']})" if r["rank"] else "")) if r["name"] else "-"
        jab = r["position"] + (f" (mewakili {r['represents']})" if r["is_rep"] else "")
        data.append([P(i), P(nama), P(jab), P(r["uo"]), P(r["matra"]), P(r["status_label"] + (" [WAKIL]" if r["is_rep"] else "")),
                     P(fmt_dt(r["attended_at"], "H:i:s")), P(METHOD.get(r["method"], ""))])
    tb = Table(data, colWidths=[9 * mm, 56 * mm, 62 * mm, 30 * mm, 18 * mm, 34 * mm, 22 * mm, 18 * mm], repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + OLIVE_DARK)), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
             ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#E0E6E0")), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    style += [("BACKGROUND", (0, i), (-1, i), colors.HexColor("#" + STRIPE)) for i in range(2, len(data), 2)]
    tb.setStyle(TableStyle(style))
    els.append(tb)

    def footer(canvas, d):
        canvas.saveState(); canvas.setFont("Helvetica", 7)
        canvas.drawString(12 * mm, 8 * mm, "Pusinfolahta TNI · Dokumen berisi data personel, perlakukan sebagai terbatas")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Halaman {d.page}")
        canvas.restoreState()
    doc.build(els, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()