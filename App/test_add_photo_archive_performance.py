import io
import mimetypes
import re
import tempfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .homepage import HOMEPAGE_SUMMARY_CACHE_KEY
from .models import Administrator, Photo_archive, PhotoCategory, Tigray_woreda


class AddPhotoArchivePerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.superuser = user_model.objects.create_user(
            username="photo-archive-superuser",
            password="photo-archive-password",
            is_staff=True,
            is_superuser=True,
        )
        Administrator.objects.create(user=cls.superuser)
        cls.denied_user = user_model.objects.create_user(
            username="photo-archive-denied",
            password="photo-archive-password",
        )
        cls.first_woreda = Tigray_woreda.objects.create(
            woreda_name="Photo Archive First Woreda",
            latitude="13.5",
            longitude="39.5",
            zone="Central Tigray",
        )
        cls.second_woreda = Tigray_woreda.objects.create(
            woreda_name="Photo Archive Second Woreda",
            latitude="13.6",
            longitude="39.6",
            zone="Eastern Tigray",
        )

    def setUp(self):
        cache.clear()
        self.client.force_login(self.superuser)
        self.media_directory = tempfile.TemporaryDirectory()
        self.media_override = override_settings(
            MEDIA_ROOT=self.media_directory.name,
        )
        self.media_override.enable()

    def tearDown(self):
        self.media_override.disable()
        self.media_directory.cleanup()

    @staticmethod
    def build_image_upload(filename="archive.png"):
        image_data = io.BytesIO()
        Image.new("RGB", (2, 2), color="blue").save(
            image_data,
            format="PNG",
        )
        return SimpleUploadedFile(
            filename,
            image_data.getvalue(),
            content_type="image/png",
        )

    def build_payload(self):
        return {
            "location": "Photo Archive Test Location",
            "woreda": self.first_woreda.woreda_name,
            "date_of_event": "2021-01-02",
            "description": "Photo archive performance test",
            "photo": self.build_image_upload(),
            "graphic": "on",
        }

    def test_page_loads_only_assets_needed_by_the_form(self):
        response = self.client.get(reverse("add-photo-archive"))
        html = response.content.decode()
        asset_urls = set(
            re.findall(
                r'<(?:script[^>]*src|link[^>]*href)="([^"]+)"',
                html,
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("/static/admin_static/datatable/", html)
        self.assertEqual(html.count("/static/js/select.js"), 1)
        self.assertEqual(html.count("/static/css/select.css"), 1)
        self.assertContains(response, 'name="categories"')
        self.assertContains(response, 'multiple')
        self.assertEqual(html.count("parsley.min.js"), 1)
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertLessEqual(len(asset_urls), 20)
        self.assertLess(len(response.content), 40_000)

    def test_categories_can_be_selected_edited_and_cleared(self):
        categories = list(PhotoCategory.objects.all())
        self.assertEqual(len(categories), 22)
        self.assertEqual(categories[0].name, "All Photographs")
        self.assertEqual(categories[-1].name, "Other War-Related Evidence")
        selected = [categories[1], categories[3]]
        payload = self.build_payload()
        payload["categories"] = [category.pk for category in selected]
        response = self.client.post(reverse("add-photo-archive"), payload)
        self.assertEqual(response.status_code, 302)
        archive = Photo_archive.objects.get()
        self.assertEqual(list(archive.categories.all()), selected)

        url = reverse("update-photo-archive", args=[archive.pk])
        response = self.client.get(url)
        for category in selected:
            self.assertContains(response, f'value="{category.pk}" selected>{category.name}</option>')

        payload.pop("photo")
        payload["categories"] = [categories[-1].pk]
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertEqual(list(archive.categories.all()), [categories[-1]])
        payload.pop("categories")
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertFalse(archive.categories.exists())

    def test_unknown_category_is_rejected(self):
        payload = self.build_payload()
        payload["categories"] = ["-1"]
        response = self.client.post(reverse("add-photo-archive"), payload)
        self.assertIn("categories", response.context["photo_archive_form"].errors)
        self.assertFalse(Photo_archive.objects.exists())

    def test_woreda_options_are_rendered_from_the_cached_name_list(self):
        response = self.client.get(reverse("add-photo-archive"))
        html = response.content.decode()

        self.assertEqual(
            html.count(f'value="{self.first_woreda.woreda_name}"'),
            1,
        )
        self.assertEqual(
            html.count(f'value="{self.second_woreda.woreda_name}"'),
            1,
        )

    def test_get_reuses_cached_pending_count_and_woreda_names(self):
        with CaptureQueriesContext(connection) as cold_queries:
            cold_response = self.client.get(reverse("add-photo-archive"))

        with CaptureQueriesContext(connection) as warm_queries:
            warm_response = self.client.get(reverse("add-photo-archive"))

        self.assertEqual(cold_response.status_code, 200)
        self.assertEqual(warm_response.status_code, 200)
        # One query loads all category choices, regardless of the number of options.
        self.assertLessEqual(len(cold_queries), 7)
        self.assertLessEqual(len(warm_queries), 4)

        warm_sql = " ".join(query["sql"] for query in warm_queries).upper()
        self.assertNotIn("COUNT(", warm_sql)
        self.assertNotIn("APP_TIGRAY_WOREDA", warm_sql)

    def test_valid_post_uses_minimal_save_path_and_redirects(self):
        cache.set(HOMEPAGE_SUMMARY_CACHE_KEY, {"cached": True}, 60)

        with patch("App.signals.get_homepage_summary") as rebuild:
            with CaptureQueriesContext(connection) as queries:
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.post(
                        reverse("add-photo-archive"),
                        self.build_payload(),
                    )

        self.assertRedirects(
            response,
            reverse("add-photo-archive"),
            fetch_redirect_response=False,
        )
        archive = Photo_archive.objects.get(
            location="Photo Archive Test Location",
        )
        self.assertEqual(archive.author, self.superuser)
        self.assertEqual(archive.woreda, self.first_woreda)
        self.assertEqual(str(archive.date_of_event), "2021-01-02")
        self.assertTrue(archive.graphic)
        self.assertTrue(archive.photo.name)
        self.assertLessEqual(len(queries), 5)

        sql = " ".join(query["sql"] for query in queries).upper()
        self.assertNotIn("COUNT(", sql)
        self.assertNotIn("APP_ADMINISTRATOR", sql)
        rebuild.assert_not_called()
        self.assertIsNone(cache.get(HOMEPAGE_SUMMARY_CACHE_KEY))

    def test_invalid_submission_preserves_values_and_displays_errors(self):
        category = PhotoCategory.objects.get(name="Refugees")
        response = self.client.post(
            reverse("add-photo-archive"),
            {
                "location": "Preserved Photo Location",
                "woreda": self.second_woreda.woreda_name,
                "description": "Preserved description",
                "categories": [category.pk],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="Preserved Photo Location"')
        self.assertContains(response, "Preserved description")
        self.assertContains(response, f'value="{category.pk}" selected>Refugees</option>')
        self.assertContains(
            response,
            f'value="{self.second_woreda.woreda_name}" selected',
        )
        self.assertIn("photo", response.context["photo_archive_form"].errors)
        self.assertFalse(
            Photo_archive.objects.filter(
                location="Preserved Photo Location",
            ).exists()
        )

    def test_invalid_image_is_rejected_by_the_model_form(self):
        response = self.client.post(
            reverse("add-photo-archive"),
            {
                "location": "Invalid Image Location",
                "woreda": self.first_woreda.woreda_name,
                "description": "Invalid image test",
                "photo": SimpleUploadedFile(
                    "invalid.jpg",
                    b"this is not an image",
                    content_type="image/jpeg",
                ),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("photo", response.context["photo_archive_form"].errors)
        self.assertFalse(
            Photo_archive.objects.filter(
                location="Invalid Image Location",
            ).exists()
        )

    def test_modern_photo_upload_and_replacement_preserve_originals(self):
        item = None
        formats = (("heic", "HEIF"), ("heif", "HEIF"), ("avif", "AVIF"))
        for index, (extension, codec) in enumerate(formats, start=1):
            with self.subTest(extension=extension):
                source = io.BytesIO()
                Image.new("RGB", (1056, 2112), "blue").save(source, format=codec)
                payload = self.build_payload()
                payload.pop("graphic")
                payload["photo"] = SimpleUploadedFile(
                    f"portrait.{extension}", source.getvalue(), content_type=f"image/{extension}"
                )
                url = (reverse("update-photo-archive", args=[item.pk]) if item
                       else reverse("add-photo-archive"))
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.post(url, payload)
                self.assertEqual(response.status_code, 302)
                item = Photo_archive.objects.get()
                self.assertTrue(item.photo.name.endswith(f".{extension}"))
                with item.photo.open("rb") as original:
                    self.assertEqual(original.read(), source.getvalue())

                folder = Path(item.photo.path).parent / "optimized"
                self.assertEqual(len(list(folder.glob("*.webp"))), 2 * index)
                thumbnail = item.thumbnail_url()
                display = item.display_url()
                for link, size in ((thumbnail, (300, 600)), (display, (1024, 2048))):
                    self.assertEqual(mimetypes.guess_type(link)[0], "image/webp")
                    with Image.open(folder / Path(link).name) as image:
                        self.assertEqual(image.format, "WEBP")
                        self.assertEqual(image.size, size)

                cache.clear()
                for route in ("app-index", "archive-photo"):
                    page = self.client.get(reverse(route))
                    self.assertContains(page, f'src="{thumbnail}"')
                    self.assertContains(page, f'data-href="{display}"')
                    self.assertNotContains(page, item.photo.url)
                detail = self.client.get(reverse("archive-photo-detail", args=[item.pk]))
                self.assertContains(detail, f'src="{display}"')
                self.assertNotContains(detail, item.photo.url)

    def test_corrupt_modern_images_are_rejected(self):
        for extension in ("avif", "heic", "heif"):
            with self.subTest(extension=extension):
                payload = self.build_payload()
                payload["photo"] = SimpleUploadedFile(f"invalid.{extension}", b"invalid image")
                response = self.client.post(reverse("add-photo-archive"), payload)
                self.assertIn("photo", response.context["photo_archive_form"].errors)
        self.assertFalse(Photo_archive.objects.exists())

    def test_non_superuser_cannot_create_photo_archive(self):
        self.client.force_login(self.denied_user)

        response = self.client.post(
            reverse("add-photo-archive"),
            self.build_payload(),
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Photo_archive.objects.count(), 0)
