"""Perhitungan dashboard per acara. Semua angka dihitung dari database (sumber kebenaran)."""
from collections import Counter, defaultdict

from django.utils import timezone

from invitations.models import Invitation
from registrations.models import Registration
from registrations.qr import qr_eligible
from scanner.models import ScanLog
from scanner.services import UNDO_WINDOW, fmt_time

CONFIRMED = Registration.State.CONFIRMED
HADIR = Registration.Attendance.HADIR
DIWAKILKAN = Registration.Attendance.DIWAKILKAN
TIDAK_HADIR = Registration.Attendance.TIDAK_HADIR

FILTERS = {
    "belum": "Belum melapor",
    "hadir": "Sudah hadir",
    "semua": "Semua yang akan hadir",
    "tidak_hadir": "Tidak hadir",
    "belum_merespons": "Belum merespons",
}


def pct(part, whole):
    return round(100.0 * part / whole, 1) if whole else 0.0


def attendee_uo(reg):
    """UO peserta: pemegang jabatan -> UO jabatan; wakil -> UO yang dipilih wakil."""
    if reg.attendance_status == DIWAKILKAN:
        if reg.attendee_unit_org_id:
            return "LAINNYA" if reg.attendee_unit_org.is_other else reg.attendee_unit_org.name
        return "(Tidak diisi)"
    return reg.invitation.position.unit_org.name


def _bars(counter_expected, counter_attended):
    rows = [{"name": k, "expected": v, "attended": counter_attended.get(k, 0),
             "pct": pct(counter_attended.get(k, 0), v)} for k, v in counter_expected.items()]
    return sorted(rows, key=lambda r: (-r["expected"], r["name"]))


def build_rows(event, user=None):
    """Satu baris per undangan (urutan sesuai Excel): yang akan hadir, tidak hadir, dan belum merespons."""
    invitations = list(Invitation.objects.filter(event=event).select_related("position__unit_org").order_by("sort_order"))
    regs = {r.invitation_id: r for r in Registration.objects.filter(invitation__event=event, state=CONFIRMED)
            .select_related("invitation__position__unit_org", "attendee_unit_org")}

    # satu kali query untuk log: pintu terakhir dan penanda manual terakhir per pendaftaran
    gate_of, manual_by = {}, {}
    for log in (ScanLog.objects.filter(event=event, registration__isnull=False,
                                       scan_status__in=[ScanLog.ScanStatus.SUCCESS, ScanLog.ScanStatus.MANUAL])
                .order_by("scan_time")):
        gate_of[log.registration_id] = log.gate_location
        if log.scan_status == ScanLog.ScanStatus.MANUAL:
            manual_by[log.registration_id] = (log.scanned_by_id, log.scan_time)

    now = timezone.now()
    is_super = bool(user and getattr(user, "role", "") == "super_admin")
    rows = []
    for inv in invitations:
        reg = regs.get(inv.id)
        base = {"order": inv.sort_order, "jabatan": inv.position.name, "holder": inv.holder_name,
                "reg_id": None, "name": "", "rank": "", "position": inv.position.name, "represents": "",
                "is_rep": False, "uo": inv.position.unit_org.name, "matra": inv.holder_matra,
                "reason": "", "attended": False, "attended_at": None, "method": "", "gate": "",
                "can_undo": False, "code": ""}
        if reg is None:
            rows.append({**base, "kind": "belum_merespons", "name": inv.holder_name, "rank": inv.holder_rank,
                         "status": "belum_merespons", "status_label": "Belum merespons"})
            continue
        row = {**base, "reg_id": reg.id, "code": reg.registration_code, "uo": attendee_uo(reg),
               "matra": reg.attendee_matra, "reason": reg.absence_reason}
        if reg.attendance_status == TIDAK_HADIR:
            rows.append({**row, "kind": "tidak_hadir", "name": inv.holder_name, "rank": inv.holder_rank,
                         "status": "tidak_hadir", "status_label": "Tidak hadir"})
            continue
        row.update(kind="expected", name=reg.attendee_name, rank=reg.attendee_rank,
                   is_rep=reg.attendance_status == DIWAKILKAN,
                   position=reg.attendee_position if reg.attendance_status == DIWAKILKAN else inv.position.name,
                   represents=inv.position.name if reg.attendance_status == DIWAKILKAN else "",
                   attended=reg.is_attended, attended_at=reg.attended_at, method=reg.attended_method,
                   gate=gate_of.get(reg.id, "") if reg.is_attended else "")
        row["status"] = "hadir" if reg.is_attended else "belum"
        row["status_label"] = "Sudah hadir" if reg.is_attended else "Belum melapor"
        if reg.is_attended and reg.attended_method == "manual":
            by, at = manual_by.get(reg.id, (None, None))
            row["can_undo"] = is_super or bool(user and by == user.id and at and now - at <= UNDO_WINDOW)
        rows.append(row)
    return rows


def event_summary(event, rows=None):
    rows = rows if rows is not None else build_rows(event)
    expected = [r for r in rows if r["kind"] == "expected"]
    attended = [r for r in expected if r["attended"]]
    tidak = sum(1 for r in rows if r["kind"] == "tidak_hadir")
    belum_resp = sum(1 for r in rows if r["kind"] == "belum_merespons")
    hadir_n = sum(1 for r in expected if not r["is_rep"])
    wakil_n = sum(1 for r in expected if r["is_rep"])
    total = len(rows)
    confirmed = len(expected) + tidak

    exp_matra, att_matra, exp_uo, att_uo = Counter(), Counter(), Counter(), Counter()
    for r in expected:
        m = r["matra"] or "(Tidak diisi)"
        exp_matra[m] += 1; exp_uo[r["uo"]] += 1
        if r["attended"]:
            att_matra[m] += 1; att_uo[r["uo"]] += 1

    by_hour, by_gate = Counter(), Counter()
    for r in attended:
        by_hour[timezone.localtime(r["attended_at"]).strftime("%H:00")] += 1
        by_gate[r["gate"] or "(Tidak tercatat)"] += 1
    peak = max(by_hour.values(), default=0)

    return {
        "total_invitations": total, "confirmed": confirmed, "confirm_rate": pct(confirmed, total),
        "hadir": hadir_n, "diwakilkan": wakil_n, "tidak_hadir": tidak, "belum_merespons": belum_resp,
        "expected": len(expected), "attended": len(attended), "not_yet": len(expected) - len(attended),
        "attendance_rate": pct(len(attended), len(expected)),
        "not_yet_rate": pct(len(expected) - len(attended), len(expected)),
        "quota": event.quota, "quota_rate": pct(len(expected), event.quota) if event.quota else None,
        "methods": {"qr": sum(1 for r in attended if r["method"] != "manual"),
                    "manual": sum(1 for r in attended if r["method"] == "manual")},
        "by_matra": _bars(exp_matra, att_matra), "by_uo": _bars(exp_uo, att_uo),
        "by_hour": [{"hour": h, "count": c, "height": pct(c, peak)} for h, c in sorted(by_hour.items())],
        "by_gate": sorted(({"gate": g, "count": c} for g, c in by_gate.items()), key=lambda x: (-x["count"], x["gate"])),
        "updated_at": timezone.localtime().strftime("%H:%M:%S"),
    }


def filter_rows(rows, flt="belum", q=""):
    """Filter daftar peserta. Pencarian: nama, pangkat, jabatan, jabatan yang diwakili, UO."""
    pick = {
        "belum": lambda r: r["kind"] == "expected" and not r["attended"],
        "hadir": lambda r: r["kind"] == "expected" and r["attended"],
        "semua": lambda r: r["kind"] == "expected",
        "tidak_hadir": lambda r: r["kind"] == "tidak_hadir",
        "belum_merespons": lambda r: r["kind"] == "belum_merespons",
    }.get(flt, lambda r: r["kind"] == "expected" and not r["attended"])
    out = [r for r in rows if pick(r)]
    q = " ".join((q or "").lower().split())
    if q:
        out = [r for r in out if q in " ".join([r["name"], r["rank"], r["position"], r["represents"], r["uo"], r["jabatan"]]).lower()]
    return out


def filter_counts(rows):
    return {"belum": sum(1 for r in rows if r["kind"] == "expected" and not r["attended"]),
            "hadir": sum(1 for r in rows if r["kind"] == "expected" and r["attended"]),
            "semua": sum(1 for r in rows if r["kind"] == "expected"),
            "tidak_hadir": sum(1 for r in rows if r["kind"] == "tidak_hadir"),
            "belum_merespons": sum(1 for r in rows if r["kind"] == "belum_merespons")}


def event_mini(event):
    """Ringkasan kecil untuk daftar acara (tanpa menjumlahkan lintas acara)."""
    s = event_summary(event)
    return {"expected": s["expected"], "attended": s["attended"], "rate": s["attendance_rate"],
            "total": s["total_invitations"], "confirmed": s["confirmed"]}