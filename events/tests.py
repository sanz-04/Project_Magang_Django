from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Event


class EventAdminQrTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="password123",
        )
        self.user = User.objects.create_user(
            username="biasa",
            email="biasa@example.com",
            password="password123",
        )
        now = timezone.now()
        self.event = Event.objects.create(
            event_name="Coba Event 11",
            start_time=now,
            end_time=now + timedelta(hours=2),
            status=Event.Status.PUBLISHED,
        )

    def test_changelist_displays_qr_and_download_link(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("admin:events_event_changelist"))
        self.assertEqual(resp.status_code, 200)
        qr_url = reverse("admin:events_event_qr", args=[self.event.pk])
        self.assertContains(resp, f'src="{qr_url}"')
        self.assertContains(resp, f'href="{qr_url}?download=1"')

    def test_qr_endpoint_returns_png_and_download_header(self):
        self.client.force_login(self.admin)
        qr_url = reverse("admin:events_event_qr", args=[self.event.pk])

        resp = self.client.get(qr_url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "image/png")
        self.assertTrue(resp.content.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertNotIn("Content-Disposition", resp)

        dl_resp = self.client.get(f"{qr_url}?download=1")
        self.assertEqual(dl_resp.status_code, 200)
        self.assertEqual(dl_resp["Content-Type"], "image/png")
        self.assertEqual(
            dl_resp["Content-Disposition"],
            'attachment; filename="qr-pendaftaran-coba-event-11.png"',
        )

    def test_qr_endpoint_requires_admin_permission(self):
        qr_url = reverse("admin:events_event_qr", args=[self.event.pk])
        resp = self.client.get(qr_url)
        self.assertEqual(resp.status_code, 302)

        self.client.force_login(self.user)
        resp = self.client.get(qr_url)
        self.assertEqual(resp.status_code, 302)
