"""Menyimpan hasil parse Excel ke database (UnitOrg, Position, Invitation)."""
from dataclasses import dataclass, field

from django.db import transaction

from registrations.models import Registration
from .excel import OTHER_UO_NAME
from .models import Invitation, Position, UnitOrg

ACTIVE_STATES = (Registration.State.PENDING_OTP, Registration.State.CONFIRMED)


@dataclass
class ImportSummary:
    created: int = 0                                      # undangan baru
    updated: int = 0                                      # undangan lama yang datanya diperbarui
    skipped_claimed: list = field(default_factory=list)   # jabatan sudah diklaim peserta, tidak diubah
    new_uo: list = field(default_factory=list)
    positions_created: int = 0
    uo_changed: list = field(default_factory=list)        # jabatan yang UO-nya berubah
    not_in_file: int = 0                                  # undangan acara ini yang tidak ada di file


@transaction.atomic
def apply_import(event, rows):
    summary = ImportSummary()

    # Opsi "LAINNYA" harus selalu ada untuk dropdown UO di form peserta
    other, _ = UnitOrg.objects.get_or_create(name=OTHER_UO_NAME, defaults={"is_other": True})
    if not other.is_other:
        other.is_other = True
        other.save()

    uo_cache = {u.name: u for u in UnitOrg.objects.all()}
    pos_cache = {p.name: p for p in Position.objects.select_related("unit_org")}
    existing = {i.position_id: i for i in Invitation.objects.filter(event=event)}
    claimed = set(
        Registration.objects.filter(invitation__event=event, state__in=ACTIVE_STATES)
        .values_list("invitation_id", flat=True)
    )
    seen_positions = set()

    for r in rows:
        uo = uo_cache.get(r.uo)
        if uo is None:
            uo = UnitOrg.objects.create(name=r.uo, sort_order=len(uo_cache))
            uo_cache[uo.name] = uo
            summary.new_uo.append(uo.name)

        pos = pos_cache.get(r.jabatan)
        if pos is None:
            pos = Position.objects.create(name=r.jabatan, unit_org=uo)
            pos_cache[pos.name] = pos
            summary.positions_created += 1
        elif pos.unit_org_id != uo.id:
            summary.uo_changed.append(f"{pos.name}: {pos.unit_org.name} -> {uo.name}")
            pos.unit_org = uo
            pos.save(update_fields=["unit_org"])
        seen_positions.add(pos.id)

        inv = existing.get(pos.id)
        if inv is None:
            Invitation.objects.create(
                event=event, position=pos, holder_name=r.nama, holder_rank=r.pangkat,
                holder_matra=r.matra, sort_order=r.sort_order,
            )
            summary.created += 1
        elif inv.id in claimed:
            summary.skipped_claimed.append(r.jabatan)  # sudah diklaim, jangan diubah diam-diam
        else:
            inv.holder_name, inv.holder_rank, inv.holder_matra = r.nama, r.pangkat, r.matra
            inv.sort_order = r.sort_order
            inv.save()
            summary.updated += 1

    summary.not_in_file = len(set(existing) - seen_positions)
    return summary