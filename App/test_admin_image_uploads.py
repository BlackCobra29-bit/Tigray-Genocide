from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .forms import IMAGE_ACCEPT
from .models import Administrator, Analysis_articles, Civilian_victims, Hero_images, Tigray_woreda


class AdminImageUploadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="image-admin", is_superuser=True, is_staff=True,
        )
        cls.profile = Administrator.objects.create(user=cls.user)
        cls.woreda = Tigray_woreda.objects.create(
            woreda_name="Image Test Woreda", latitude="13", longitude="39", zone="Test",
        )

    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=media.name))
        cache.clear()
        self.addCleanup(cache.clear)
        self.client.force_login(self.user)

    def test_image_fields_advertise_modern_formats(self):
        for route in ("admin-add-civilian", "account-settings", "write-article", "add-photo-archive",
                      "admin:App_hero_images_add", "admin:App_administrator_add",
                      "admin:App_civilian_victims_add", "admin:App_analysis_articles_add"):
            with self.subTest(route=route):
                self.assertContains(self.client.get(reverse(route)), f'accept="{IMAGE_ACCEPT}"')

    def test_modern_formats_keep_originals_and_render_as_webp(self):
        for ext in ("avif", "heic", "heif"):
            with self.subTest(ext=ext):
                data = BytesIO()
                Image.new("RGB", (64, 48), "blue").save(data, "AVIF" if ext == "avif" else "HEIF")

                def upload():
                    return SimpleUploadedFile(f"test.{ext}", data.getvalue(), content_type=f"image/{ext}")

                result = self.client.post(reverse("admin-add-civilian"), {
                    "fullname": ext, "gender": "Male", "woreda": self.woreda.pk,
                    "perpetrator": "Killed by Ethiopian forces", "photo": upload(),
                }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
                self.assertEqual(result.status_code, 200)
                victim = Civilian_victims.objects.get(full_name=ext)

                result = self.client.post(reverse("write-article"), {
                    "title": ext, "thumbnail": upload(), "content": "<p>Test article</p>",
                })
                self.assertEqual(result.status_code, 302)
                article = Analysis_articles.objects.get(title=ext)

                result = self.client.post(reverse("profile-picture-settings"), {"new_profile_picture": upload()})
                self.assertEqual(result.status_code, 302)
                self.profile.refresh_from_db()

                result = self.client.post(reverse("admin:App_hero_images_add"), {
                    "hero_image": upload(), "date_created_0": "2025-01-01", "date_created_1": "12:00:00",
                })
                if result.status_code == 200:
                    self.fail(result.context["adminform"].form.errors)
                self.assertEqual(result.status_code, 302)
                hero = Hero_images.objects.get(hero_image__endswith=f".{ext}")
                for field in (victim.picture, article.thumbnail, self.profile.admin_photo, hero.hero_image):
                    with field.open("rb") as original:
                        self.assertEqual(original.read(), data.getvalue())

                for url, model_url in (
                    (reverse("view-victim-info", args=[victim.pk]), victim.picture_url()),
                    (reverse("app-articles-page"), article.thumbnail_url()),
                    (reverse("account-settings"), self.profile.profile_photo_url()),
                ):
                    self.assertTrue(model_url.endswith(".webp"))
                    self.assertContains(self.client.get(url), model_url)
                self.assertTrue(self.client.get(reverse("app-index")).context["hero_image"].endswith(".webp"))
                for route, item in (("update-civilian-victim", victim), ("update-analysis-article", article)):
                    self.assertContains(self.client.get(reverse(route, args=[item.pk])), f'accept="{IMAGE_ACCEPT}"')

    def test_corrupt_image_does_not_create_portrait_or_replace_profile(self):
        result = self.client.post(reverse("admin-add-civilian"), {
            "photo": SimpleUploadedFile("invalid.heic", b"invalid"),
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(result.status_code, 400)
        self.assertFalse(Civilian_victims.objects.exists())
        before = self.profile.admin_photo.name
        self.client.post(reverse("profile-picture-settings"), {
            "new_profile_picture": SimpleUploadedFile("invalid.avif", b"invalid"),
        })
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.admin_photo.name, before)
