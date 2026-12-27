from io import BytesIO
from tempfile import TemporaryDirectory

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Civilian_victims, Tigray_woreda


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   EMAIL_HOST_USER="archive@example.org")
class PublicUploadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.woreda = Tigray_woreda.objects.create(
            woreda_name="Test town", latitude="13", longitude="39", zone="Test",
        )

    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=media.name))
        cache.delete("public_woreda_list")
        self.addCleanup(cache.delete, "public_woreda_list")
        self.payload = {
            "sender_fullname": "Example Sender", "sender_address": "Test",
            "sender_email": "sender@example.org", "sender_phone": "1234",
            "woreda": self.woreda.pk, "date_of_event": "",
            "location": "Test", "description": "Sample",
            "first_name": "First", "middle_name": "Middle", "last_name": "Last",
            "gender": "Female", "perpetrator": "Killed by Ethiopian forces",
        }

    def test_public_file_pickers(self):
        for route in ("send-information", "send-archive"):
            response = self.client.get(reverse(route))
            self.assertContains(response, ".avif,.heic,.heif")
            self.assertContains(response, "js/public-submission.js")
            self.assertEqual(b"video/*" in response.content, route == "send-archive")

    def test_pending_portrait_and_archive_attachment_preserve_original(self):
        for ext, codec in (("avif", "AVIF"), ("HEIC", "HEIF"), ("heif", "HEIF"), ("jpg", "JPEG")):
            with self.subTest(extension=ext):
                source = BytesIO()
                Image.new("RGB", (64, 48), "blue").save(source, codec)
                name = f"original.{ext}"
                for route in ("send-information", "send-archive"):
                    photo = SimpleUploadedFile(name, source.getvalue(), content_type="application/octet-stream")
                    response = self.client.post(reverse(route), {**self.payload, "photo": photo})
                    self.assertJSONEqual(response.content, {"success": True})
                victim = Civilian_victims.objects.get(picture__endswith=name)
                self.assertFalse(victim.approval)
                with victim.picture.open("rb") as original:
                    self.assertEqual(original.read(), source.getvalue())
                filename, content, mime = mail.outbox[-1].attachments[0]
                self.assertEqual(filename, name)
                self.assertEqual(content, source.getvalue())
                self.assertTrue(mime.startswith("image/"))

    def test_archive_still_accepts_video(self):
        video = SimpleUploadedFile("video.mp4", b"sample video", content_type="video/mp4")
        response = self.client.post(reverse("send-archive"), {**self.payload, "photo": video})
        self.assertJSONEqual(response.content, {"success": True})
        self.assertEqual(tuple(mail.outbox[0].attachments[0]), ("video.mp4", b"sample video", "video/mp4"))

    def test_invalid_photo_or_missing_archive_file_is_rejected(self):
        for route in ("send-information", "send-archive"):
            for ext in ("avif", "heic", "heif"):
                upload = SimpleUploadedFile(f"broken.{ext}", b"invalid image")
                response = self.client.post(reverse(route), {**self.payload, "photo": upload})
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.json()["success"])
                self.assertTrue(response.json()["message"])
        self.assertEqual(self.client.post(reverse("send-archive"), self.payload).status_code, 400)
        self.assertFalse(Civilian_victims.objects.exists())
        self.assertEqual(mail.outbox, [])
