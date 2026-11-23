"""Hak akses dashboard. Prinsip: akses seminimal mungkin untuk tiap peran."""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse_lazy

VIEW_ROLES = {"scanner", "super_admin", "admin_event"}   # melihat dashboard dan daftar peserta
MARK_ROLES = {"scanner", "super_admin"}                  # absen manual (sama dengan yang boleh memindai)
EXPORT_ROLES = {"super_admin", "admin_event"}            # mengunduh laporan (memuat data pribadi)
LOGIN_URL = reverse_lazy("scanner:login")


def has_role(user, roles):
    return user.is_authenticated and user.is_active and getattr(user, "role", "") in roles


def role_required(roles, api=False):
    """Halaman: belum login -> halaman login; peran tidak sesuai -> 403.
    api=True (untuk polling): 401/403 polos, tidak pernah redirect, agar halaman login tidak tertempel ke dashboard."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if api and not has_role(request.user, roles):
                return HttpResponse(status=401 if not request.user.is_authenticated else 403)
            if not request.user.is_authenticated:
                return redirect(f"{LOGIN_URL}?next={request.get_full_path()}")
            if not has_role(request.user, roles):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return decorator