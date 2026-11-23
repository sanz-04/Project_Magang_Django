from django.urls import path
from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("<uuid:event_id>/", views.event_detail, name="event"),
    path("<uuid:event_id>/ringkasan/", views.summary_partial, name="summary"),
    path("<uuid:event_id>/hadir/<uuid:registration_id>/", views.mark, name="mark"),
    path("<uuid:event_id>/batal/<uuid:registration_id>/", views.undo, name="undo"),
    path("<uuid:event_id>/laporan.xlsx", views.export_xlsx, name="export_xlsx"),
    path("<uuid:event_id>/laporan.pdf", views.export_pdf, name="export_pdf"),
]