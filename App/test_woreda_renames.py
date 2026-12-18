from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.core.cache import cache
from django.db import connection, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils.text import slugify

from .admin_civilian_form import get_admin_civilian_woreda_names
from .models import Civilian_victims, Photo_archive, Tigray_woreda, Unverified_civilian, Video_archive
from .views import get_public_woredas


migration = import_module("App.migrations.0105_rename_woredas")


class WoredaRenameTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.geo = {"latitude": "14.4", "longitude": "39.3", "zone": "Eastern Tigray"}
        self.old = Tigray_woreda.objects.create(pk="Gulo Mekeda", **self.geo)
        self.victim = Civilian_victims.objects.create(
            full_name="Test Victim", approval=True, gender="Female",
            woreda=self.old, zone=self.old.zone, perpetrator="Killed by Ethiopian forces",
            place_of_killing="Fatsi, Gulo Mekeda District",
        )
        self.unverified = Unverified_civilian.objects.create(
            location="Test Location", woreda=self.old, zone=self.old.zone,
            number_of_civilian=4, perpetrator=self.victim.perpetrator,
        )
        self.photo = Photo_archive.objects.create(woreda=self.old, location="Test", photo="test.jpg")
        self.video = Video_archive.objects.create(woreda=self.old, location="Test")

    def migrate(self):
        with self.captureOnCommitCallbacks(execute=True), transaction.atomic():
            migration.rename_woredas(apps, SimpleNamespace(connection=connection))

    def test_rename_preserves_records_and_refreshes_lists_and_markers(self):
        self.assertEqual(get_admin_civilian_woreda_names(), ["Gulo Mekeda"])
        self.assertEqual(get_public_woredas()[0].pk, "Gulo Mekeda")
        map_url = reverse("civilian-victim-map-page")
        self.assertContains(self.client.get(map_url), "gulo-mekeda")
        self.migrate()
        self.migrate()
        self.assertEqual(Tigray_woreda.objects.values().get(), dict(self.geo, woreda_name="Gulomakeda"))
        self.assertEqual(get_admin_civilian_woreda_names(), ["Gulomakeda"])
        self.assertEqual(get_public_woredas()[0].pk, "Gulomakeda")
        for record in (self.victim, self.unverified, self.photo, self.video):
            record.refresh_from_db()
            self.assertEqual(record.woreda_id, "Gulomakeda")
        self.assertEqual(self.victim.place_of_killing, "Fatsi, Gulomakeda District")
        self.assertEqual(self.unverified.number_of_civilian, 4)
        response = self.client.get(map_url)
        self.assertContains(response, "gulomakeda")
        self.assertNotContains(response, "gulo-mekeda")

    def test_old_and_new_filters_find_the_same_records(self):
        self.migrate()
        for route in ("civilian_victims_by_name", "civilian-victim-photo-page",
                      "unverified-civilian-victim", "archive-photo"):
            for name in ("Gulo Mekeda", "Gulomakeda"):
                with self.subTest(route=route, name=name):
                    response = self.client.get(reverse(route), {"woreda": name})
                    self.assertEqual(response.context["filtered_count"], 1)
                    self.assertContains(response, 'value="Gulomakeda" selected')
                    self.assertNotContains(response, "Gulo Mekeda")

    def test_all_legacy_map_links_including_both_shire_spellings(self):
        for old in migration.RENAMES:
            Tigray_woreda.objects.get_or_create(pk=old, defaults=self.geo)
        self.migrate()
        self.assertEqual(set(Tigray_woreda.objects.values_list("pk", flat=True)), {
            "Zalambessa", "Tanqua Milash", "Gulomakeda", "Quiha",
            "Laelay Adiyabo", "Shire Endaselassie",
        })
        for old, new in migration.RENAMES.items():
            with self.subTest(old=old):
                url = reverse("civilian-victim-map-info-page", args=[slugify(old)])
                response = self.client.get(url)
                self.assertEqual(response.context["selected_woreda"], new)
                self.assertContains(response, f'value="{new}" selected')

    def test_conflicting_geolocations_are_not_merged(self):
        Tigray_woreda.objects.create(pk="Gulomakeda", latitude="15", longitude="40")
        with self.assertRaisesRegex(ValueError, "Conflicting coordinates"):
            self.migrate()
        self.victim.refresh_from_db()
        self.assertEqual(self.victim.woreda_id, "Gulo Mekeda")
