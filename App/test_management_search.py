from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models import Func
from django.test import TestCase
from django.urls import reverse

from .models import (
    Administrator,
    Analysis_articles,
    Civilian_victims,
    Photo_archive,
    Unverified_civilian,
    Video_archive,
    Webinar,
)
from .text_search import case_insensitive_contains


class ManagementSearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user(
            username="search-admin", is_superuser=True, is_staff=True,
        )
        Administrator.objects.create(user=cls.admin)
        Civilian_victims.objects.create(full_name="በረከት", approval=True, remark="፩")
        Unverified_civilian.objects.create(location="በረከት", number_of_civilian=3, remark="፩")
        Analysis_articles.objects.create(author=cls.admin, title="በረከት", approval=True)
        Webinar.objects.create(author=cls.admin, webinar_title="በረከት")
        Photo_archive.objects.create(author=cls.admin, location="በረከት")
        Video_archive.objects.create(author=cls.admin, location="በረከት")

    def test_geez_substring_filters_each_admin_table(self):
        self.client.force_login(self.admin)
        for route in (
            "civilian-data-management-data",
            "unverified-civilian-data-management-data",
            "analysis-article-management-data",
            "webinar-discussion-management-data",
            "photo-archive-management-data",
            "video-archive-management-data",
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route), {"search[value]": "በረ"})
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertEqual(payload["recordsFiltered"], 1)
                self.assertIn("በረከት", payload["data"][0])
                missing = self.client.get(reverse(route), {"search[value]": "ማይ"})
                self.assertEqual(missing.json()["recordsFiltered"], 0)

    def test_ethiopic_digits_are_searched_as_text(self):
        self.client.force_login(self.admin)
        for route in ("civilian-data-management-data", "unverified-civilian-data-management-data"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route), {"search[value]": "፩"})
                self.assertEqual(response.json()["recordsFiltered"], 1)

    @skipUnless(connection.vendor == "mysql", "Requires MySQL or MariaDB character sets")
    def test_geez_search_includes_legacy_latin1_columns(self):
        # Reproduce the deployed mix of character sets without altering the test schema.
        articles = Analysis_articles.objects.alias(
            legacy_author=Func("author__username", template="CONVERT(%(expressions)s USING latin1)"),
        )
        matches = articles.filter(case_insensitive_contains("በረ", "legacy_author", "title"))
        self.assertEqual(matches.get().title, "በረከት")
