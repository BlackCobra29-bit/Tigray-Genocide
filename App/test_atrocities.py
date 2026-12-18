from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .atrocities import build_atrocity_chart
from .models import Administrator, Atrocity, Civilian_victims, Tigray_woreda, Unverified_civilian


class AfarMilitiaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user(
            username="atrocity-admin", is_superuser=True, is_staff=True,
        )
        Administrator.objects.create(user=cls.admin, civilian_role=True)
        woreda = Tigray_woreda.objects.create(
            woreda_name="Shire Endaselassie", latitude="14", longitude="38", zone="North Western Tigray",
        )
        common = dict(woreda=woreda, zone=woreda.zone, perpetrator=Atrocity.AFAR_MILITIA)
        cls.victim = Civilian_victims.objects.create(
            full_name="Verified Victim", gender="Male", approval=True, **common,
        )
        cls.pending = Civilian_victims.objects.create(
            full_name="Pending Victim", gender="Female", approval=False, **common,
        )
        cls.unverified = Unverified_civilian.objects.create(
            location="Test Location", number_of_civilian=3, source="Test Source", **common,
        )
        Civilian_victims.objects.create(
            full_name="Other Victim", gender="Male", approval=True,
            woreda=woreda, zone=woreda.zone, perpetrator="Died from lack of food",
        )

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_submission_and_admin_forms_offer_the_choice(self):
        option = '<option value="Killed by Afar militia">Killed by Afar militia</option>'
        self.assertContains(self.client.get(reverse("send-information")), option, count=1)
        self.client.force_login(self.admin)
        for route in ("admin-add-civilian", "add-unverified-civilian"):
            with self.subTest(route=route):
                self.assertContains(self.client.get(reverse(route)), option, count=1)
        for route, record in (
            ("update-civilian-victim", self.victim),
            ("update-unverified-civilian-victim", self.unverified),
            ("approve-civilian-victim", self.pending),
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route, args=[record.pk]))
                self.assertContains(response, '<option value="Killed by Afar militia" selected>')
                field = response.context["form"].fields["perpetrator"]
                self.assertEqual(field.clean(Atrocity.AFAR_MILITIA), "Killed by Afar militia")

    def test_public_filters_and_victim_details(self):
        for route, record in (
            ("civilian_victims_by_name", self.victim),
            ("civilian-victim-photo-page", self.victim),
            ("unverified-civilian-victim", self.unverified),
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route), {
                    "perpetrator": Atrocity.AFAR_MILITIA, "woreda": "Shire Indaselassie",
                })
                self.assertContains(response, '<option value="Killed by Afar militia" selected>')
                self.assertContains(response, 'value="Shire Endaselassie" selected')
                self.assertEqual(list(response.context["page"]), [record])
        for route, key in (
            ("view-victim-info", self.victim.pk),
            ("civilian-victim-map-info-page", "shire-indasilassie"),
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route, args=[key]))
                self.assertContains(response, "Killed by Afar militia")
                self.assertContains(response, "Shire Endaselassie")

    def test_charts_count_people_and_exclude_pending_submissions(self):
        self.assertContains(self.client.get(reverse("app-index")), "Afar militia (80.0%)")
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("admin-dashboard")), "Afar militia (80.0%)")

    def test_single_victim_keeps_a_nonzero_share_on_both_charts(self):
        Unverified_civilian.objects.update(
            perpetrator="Died from lack of food", number_of_civilian=4467,
        )
        label = "Killed by Afar militia (0.02%)"
        self.assertContains(self.client.get(reverse("app-index")), label)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("admin-dashboard")), label)

        trace = build_atrocity_chart(4469).data[0]
        index = trace.labels.index(label)
        self.assertTrue(all(item.endswith("%)") for item in trace.labels))
        self.assertEqual(trace.values[index], 1)
        self.assertEqual(trace.text[index], "0.02%")

    def test_report_exports_include_the_filtered_atrocity(self):
        self.client.force_login(self.admin)
        for route, column in (
            ("civilian-data-management-export-data", 4),
            ("unverified-civilian-data-management-export-data", 3),
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route), {"search[value]": "Afar militia"})
                rows = response.json()["data"]
                self.assertEqual([row[column] for row in rows], ["Killed by Afar militia"])
                self.assertIn("Shire Endaselassie", rows[0])
