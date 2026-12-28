from datetime import date
from html import unescape
from io import BytesIO
from tempfile import TemporaryDirectory
from urllib.parse import quote
from uuid import uuid4

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import strip_tags

from .models import Administrator, Civilian_victims, Photo_archive, PhotoCategory, Tigray_woreda, Unverified_civilian


class VictimProfileSharingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.victim = Civilian_victims.objects.create(
            full_name='Sample & Family', gender='Female', zone='Central Tigray',
            remark='A <b>public</b> remark.', approval=True, picture='',
            sender_email='private@example.org',
        )
        cls.path = reverse('view-victim-info', args=[cls.victim.pk])

    def test_share_buttons_follow_the_remark_and_use_the_profile_url(self):
        response = self.client.get(self.path, {'source': 'gallery'}, secure=True, HTTP_HX_REQUEST='true')
        url = 'https://testserver' + self.path
        html = response.content.decode()
        self.assertLess(html.index('<b>Remark</b>'), html.index('aria-label="Share victim profile"'))
        self.assertContains(response, 'js/photo-share.js')
        self.assertContains(response, f'data-copy-photo="{url}"', count=1)
        self.assertContains(response, quote(url, safe=''), count=5)
        self.assertContains(response, 'Sample%20%26%20Family', count=3)
        self.assertContains(response, f'property="og:url" content="{url}"')
        self.assertContains(response, 'property="og:description" content="A public remark."')
        self.assertContains(response, Civilian_victims.DEFAULT_FEMALE_PICTURE)
        self.assertNotContains(response, 'private@example.org')

    def test_shared_profile_uses_the_victims_own_portrait(self):
        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder):
            portrait = BytesIO()
            Image.new('RGB', (100, 160), 'white').save(portrait, format='PNG')
            self.victim.picture.save('portrait.png', ContentFile(portrait.getvalue()))
            response = self.client.get(self.path)
            preview = response.context['preview_url']
            self.assertTrue(preview.endswith('.jpg'))
            self.assertContains(response, f'property="og:image" content="{preview}"')
            self.assertContains(response, f'name="twitter:image" content="{preview}"')
            self.assertContains(response, f'src="{self.victim.picture.url}"')

    def test_unapproved_profiles_are_not_public(self):
        Civilian_victims.objects.filter(pk=self.victim.pk).update(approval=False)
        self.assertEqual(self.client.get(self.path).status_code, 404)


class CivilianVictimsByNameTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        woreda = Tigray_woreda.objects.create(
            woreda_name='Test Woreda',
            latitude='0',
            longitude='0',
            zone='Test Zone',
        )
        Civilian_victims.objects.bulk_create([
            Civilian_victims(
                full_name=f'Victim {index:02d}',
                gender='Male',
                woreda=woreda,
                zone='Test Zone',
                perpetrator='Killed by Ethiopian forces',
                approval=True,
            )
            for index in range(25)
        ])

    def test_page_loads_only_ten_victims_with_bounded_queries(self):
        cache.delete('public_woreda_list')
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('civilian_victims_by_name'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['page'].object_list), 10)
        self.assertEqual(response.context['total_count'], 25)
        self.assertEqual(len(queries), 3)

        with CaptureQueriesContext(connection) as warm_queries:
            warm_response = self.client.get(reverse('civilian_victims_by_name'))

        self.assertEqual(warm_response.status_code, 200)
        self.assertEqual(len(warm_queries), 2)

    def test_page_does_not_load_unused_shared_libraries(self):
        response = self.client.get(reverse('civilian_victims_by_name'))

        self.assertContains(response, 'htmx.org@1.9.12')
        self.assertContains(response, 'js/select.js')
        self.assertNotContains(response, 'js/chart.js')
        self.assertNotContains(response, 'glightbox.min')
        self.assertNotContains(response, 'swiper-bundle.min')
        self.assertNotContains(response, 'purecounter_vanilla.js')
        self.assertNotContains(response, 'jquery.dataTables.min.js')
        self.assertNotContains(response, 'parsley.min.js')
        self.assertNotContains(response, 'sweetalert.min.js')

    def test_filters_run_on_server_and_are_kept_in_pagination(self):
        response = self.client.get(
            reverse('civilian_victims_by_name'),
            {'q': 'vIcTiM', 'gender': 'Male'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['filtered_count'], 25)
        self.assertEqual(len(response.context['page'].object_list), 10)
        self.assertContains(response, 'value="vIcTiM"')
        self.assertContains(response, '?page=2&q=vIcTiM&gender=Male')

    def test_both_name_searches_match_only_full_name(self):
        Civilian_victims.objects.filter(full_name='Victim 01').update(
            place_of_killing='Victim 00',
            source='Victim 00',
            remark='Victim 00',
        )

        for route in ('civilian_victims_by_name', 'civilian-victim-photo-page'):
            with self.subTest(route=route):
                response = self.client.get(
                    reverse(route),
                    {'q': 'vIcTiM 00', 'gender': 'Male'},
                    HTTP_HX_REQUEST='true',
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['filtered_count'], 1)
                self.assertEqual(
                    [victim.full_name for victim in response.context['page'].object_list],
                    ['Victim 00'],
                )

    def test_async_request_returns_only_the_results_fragment(self):
        response = self.client.get(
            reverse('civilian_victims_by_name'),
            {'page': 2},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            'public_partials/civilian_victim_results.html',
        )
        self.assertContains(response, 'Page 2 of 3')
        self.assertContains(response, 'hx-target="#victim-results"')
        self.assertNotContains(response, '<main')

    def test_boosted_navigation_returns_the_complete_public_page(self):
        response = self.client.get(
            reverse('civilian_victims_by_name'),
            HTTP_HX_REQUEST='true',
            HTTP_HX_BOOSTED='true',
        )

        self.assertTemplateUsed(response, 'civilian_victims_by_name.html')
        self.assertContains(response, 'id="page-content"')
        self.assertContains(response, 'id="page-assets"')
        self.assertContains(response, 'class="htmx-region"')


class CivilianVictimsByPhotoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        woreda = Tigray_woreda.objects.create(
            woreda_name='Photo Test Woreda',
            latitude='0',
            longitude='0',
            zone='Test Zone',
        )
        event_dates = {
            0: date(2020, 12, 31),
            1: date(2021, 1, 1),
            2: date(2021, 1, 2),
            3: date(2021, 1, 3),
            4: date(2022, 1, 1),
        }
        Civilian_victims.objects.bulk_create([
            Civilian_victims(
                full_name=f'Photo Victim {index:02d}',
                gender='Female',
                woreda=woreda,
                zone='Test Zone',
                perpetrator='Killed by Eritrean forces',
                date_of_event=event_dates.get(index, date(2021, 6, 15) if index < 40 else None),
                approval=True,
            )
            for index in range(65)
        ])

    def test_initial_gallery_loads_only_thirty_cards(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('civilian-victim-photo-page'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['page'].object_list), 30)
        self.assertEqual(response.context['filtered_count'], 65)
        self.assertContains(response, 'Load More')
        self.assertContains(response, 'htmx.org@1.9.12')
        self.assertLessEqual(len(queries), 4)

    def test_only_signed_in_superusers_receive_victim_gallery_edit_links(self):
        gallery = reverse('civilian-victim-photo-page')
        users = get_user_model().objects
        superuser = users.create_superuser(username='victim-superuser')
        editor = users.create_user(username='victim-editor')
        Administrator.objects.create(user=editor, civilian_role=True)
        staff = users.create_user(username='other-staff', is_staff=True)
        Administrator.objects.create(user=staff, analysis_role=True)
        regular = users.create_user(username='visitor')

        for user in (superuser, editor, staff, regular, None):
            if user is None:
                self.client.logout()
            else:
                self.client.force_login(user)
            show_edit_links = user == superuser
            for params, headers in (
                ({}, {}),
                ({'q': 'Photo Victim 01'}, {'HX-Request': 'true'}),
                ({'page': 2, 'append': 1}, {'HX-Request': 'true'}),
            ):
                with self.subTest(user=user, params=params):
                    response = self.client.get(gallery, params, headers=headers)
                    self.assertIn('no-store', response['Cache-Control'])
                    victims = response.context['page']
                    self.assertTrue(victims)
                    self.assertContains(response, 'bi-pencil-fill', count=len(victims) if show_edit_links else 0)
                    for victim in victims:
                        detail = reverse('view-victim-info', args=[victim.pk])
                        edit = reverse('update-civilian-victim', args=[victim.pk])
                        self.assertContains(response, f'href="{detail}"')
                        if show_edit_links:
                            self.assertContains(response, f'href="{edit}" hx-boost="false" hx-history="false"', count=1)
                        else:
                            self.assertNotContains(response, edit)
                        if 'q' in params and user in (superuser, editor):
                            self.assertEqual(self.client.get(edit).context['object'], victim)

    def test_gallery_history_restore_after_logout_returns_full_public_page(self):
        gallery = reverse('civilian-victim-photo-page')
        self.client.force_login(get_user_model().objects.create_superuser(username='victim-editor'))
        self.assertContains(self.client.get(gallery), 'bi-pencil-fill')
        self.client.logout()
        response = self.client.get(
            gallery, headers={'HX-Request': 'true', 'HX-History-Restore-Request': 'true'},
        )
        self.assertTemplateUsed(response, 'civilin_vicitm_photo_page.html')
        self.assertNotContains(response, 'bi-pencil-fill')

    def test_event_date_range_combines_with_name_and_woreda(self):
        response = self.client.get(
            reverse('civilian-victim-photo-page'),
            {
                'date_from': '2021-01-01',
                'date_to': '2021-01-02',
                'q': 'PHOTO VICTIM 01',
                'woreda': 'Photo Test Woreda',
            },
        )

        self.assertEqual(response.context['filtered_count'], 1)
        self.assertContains(response, 'id="photo-date-range"')
        self.assertContains(response, 'name="date_from" value="2021-01-01"')
        self.assertContains(response, 'name="date_to" value="2021-01-02"')
        self.assertContains(response, 'Photo Victim 01')

    def test_amhara_militia_filter_matches_stored_labels_and_legacy_links(self):
        label = 'Killed by Amhara militia and Fano'
        stored_label = 'Killed by Amhara militia\xa0and\xa0Fano'
        Civilian_victims.objects.filter(full_name='Photo Victim 00').update(perpetrator=stored_label)
        Civilian_victims.objects.filter(full_name='Photo Victim 01').update(perpetrator=label)

        for route in ('civilian-victim-photo-page', 'civilian_victims_by_name'):
            for value in (label, stored_label, stored_label.encode('utf-8').decode('cp1252')):
                with self.subTest(route=route, value=value):
                    response = self.client.get(reverse(route), {'perpetrator': value})

                    self.assertEqual(response.context['filtered_count'], 2)
                    self.assertContains(
                        response,
                        f'<option value="{label}" selected>{label}</option>',
                        html=True,
                    )

    def test_event_date_range_includes_both_endpoints(self):
        response = self.client.get(
            reverse('civilian-victim-photo-page'),
            {'date_from': '2021-01-01', 'date_to': '2021-01-02'},
            HTTP_HX_REQUEST='true',
        )

        self.assertEqual(response.context['filtered_count'], 2)
        self.assertContains(response, 'Photo Victim 01')
        self.assertContains(response, 'Photo Victim 02')

    def test_event_date_filters_are_kept_in_load_more(self):
        url = reverse('civilian-victim-photo-page')
        filters = {'date_from': '2021-01-01', 'date_to': '2021-12-31'}
        response = self.client.get(url, filters, HTTP_HX_REQUEST='true')

        self.assertEqual(response.context['filtered_count'], 38)
        self.assertContains(response, 'date_from=2021-01-01&amp;date_to=2021-12-31')

        batch = self.client.get(url, {**filters, 'page': 2, 'append': 1}, HTTP_HX_REQUEST='true')
        self.assertTemplateUsed(batch, 'public_partials/victim_photo_batch.html')
        self.assertEqual(batch.context['filtered_count'], 38)
        self.assertEqual(len(batch.context['page'].object_list), 8)

    def test_invalid_event_date_range_displays_error(self):
        response = self.client.get(
            reverse('civilian-victim-photo-page'),
            {'date_from': '2022-01-01', 'date_to': '2021-01-01'},
            HTTP_HX_REQUEST='true',
        )

        self.assertContains(response, 'End date must be on or after the start date.')
        self.assertEqual(response.context['filtered_count'], 0)

    def test_htmx_load_more_returns_only_the_next_batch(self):
        response = self.client.get(
            reverse('civilian-victim-photo-page'),
            {'page': 2},
            HTTP_HX_REQUEST='true',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            'public_partials/victim_photo_batch.html',
        )
        self.assertEqual(len(response.context['page'].object_list), 30)
        self.assertContains(response, 'page=3')
        self.assertNotContains(response, '<main')

    def test_htmx_filter_returns_only_the_gallery_fragment(self):
        response = self.client.get(
            reverse('civilian-victim-photo-page'),
            {'perpetrator': 'Killed by Eritrean forces'},
            HTTP_HX_REQUEST='true',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            'public_partials/victim_photo_grid.html',
        )
        self.assertContains(response, 'class="victim-photo-fragment"')
        self.assertContains(response, 'id="victim-photo-section"')
        self.assertNotContains(response, '<main')
        self.assertNotContains(response, 'class="breadcrumbs"')

    def test_photo_name_search_ignores_case(self):
        for query in ('photo victim 01', 'Photo Victim 01', 'PHOTO VICTIM 01'):
            with self.subTest(query=query):
                response = self.client.get(
                    reverse('civilian-victim-photo-page'),
                    {'q': query},
                    HTTP_HX_REQUEST='true',
                )

                self.assertEqual(response.context['filtered_count'], 1)
                self.assertContains(response, 'Photo Victim 01')

    def test_boosted_navigation_does_not_return_a_gallery_batch(self):
        response = self.client.get(
            reverse('civilian-victim-photo-page'),
            HTTP_HX_REQUEST='true',
            HTTP_HX_BOOSTED='true',
        )

        self.assertTemplateUsed(response, 'civilin_vicitm_photo_page.html')
        self.assertContains(response, 'id="page-content"')
        self.assertContains(response, 'Loading victim gallery...')


class CivilianVictimsByLocationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.selected_woreda = Tigray_woreda.objects.create(
            woreda_name='Location Test Woreda',
            latitude='13.5',
            longitude='39.5',
            zone='Test Zone',
        )
        other_woreda = Tigray_woreda.objects.create(
            woreda_name='Other Test Woreda',
            latitude='14.0',
            longitude='39.0',
            zone='Test Zone',
        )
        Civilian_victims.objects.bulk_create([
            Civilian_victims(
                full_name=f'Location Victim {index:02d}',
                gender='Male',
                woreda=cls.selected_woreda,
                zone='Test Zone',
                perpetrator='Killed by Ethiopian forces',
                approval=True,
            )
            for index in range(30)
        ] + [
            Civilian_victims(
                full_name='Other Location Victim',
                gender='Female',
                woreda=other_woreda,
                zone='Test Zone',
                perpetrator='Killed by Eritrean forces',
                approval=True,
            )
        ])

    def setUp(self):
        cache.clear()

    def test_location_map_uses_one_aggregate_query(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('civilian-victim-map-page'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Civilian Victims: 30')
        self.assertLessEqual(len(queries), 2)

    def test_location_map_html_is_reused_without_database_queries(self):
        first_response = self.client.get(reverse('civilian-victim-map-page'))

        with CaptureQueriesContext(connection) as queries:
            second_response = self.client.get(reverse('civilian-victim-map-page'))

        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(
            first_response.context['geolocation'],
            second_response.context['geolocation'],
        )
        self.assertEqual(len(queries), 0)

    def test_location_map_cache_is_invalidated_when_a_victim_changes(self):
        first_response = self.client.get(reverse('civilian-victim-map-page'))
        self.assertContains(first_response, 'Civilian Victims: 30')

        with self.captureOnCommitCallbacks(execute=True):
            Civilian_victims.objects.create(
                full_name='New Location Victim',
                gender='Female',
                woreda=self.selected_woreda,
                zone='Test Zone',
                perpetrator='Killed by Eritrean forces',
                approval=True,
            )

        refreshed_response = self.client.get(reverse('civilian-victim-map-page'))
        self.assertContains(refreshed_response, 'Civilian Victims: 31')

    def test_location_page_loads_jquery_and_openstreetmap_once(self):
        response = self.client.get(reverse('civilian-victim-map-page'))
        content = response.content.decode()

        self.assertEqual(content.count('/static/admlte/js/jquery.min.js'), 1)
        self.assertEqual(content.count('L.tileLayer('), 1)
        self.assertIn('"referrerPolicy": "strict-origin-when-cross-origin"', unescape(content))
        self.assertIn('https://www.openstreetmap.org/copyright', content)
        self.assertContains(response, 'data-victim-location-filter')
        self.assertNotContains(response, 'class="container" data-aos="fade-up"')

    def test_location_detail_uses_full_width_table_layout(self):
        response = self.client.get(
            reverse(
                'civilian-victim-map-info-page',
                args=['location-test-woreda'],
            )
        )
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'location-table-toolbar')
        self.assertContains(response, 'container-fluid location-victims-container')
        self.assertContains(response, 'class="col-12"')
        self.assertContains(response, 'data-victim-location-filter')
        self.assertContains(
            response,
            'value="Location Test Woreda" selected',
            html=False,
        )
        self.assertNotContains(response, 'col-lg-2')
        self.assertEqual(content.count('/static/admlte/js/jquery.min.js'), 1)

    def test_location_detail_limits_table_to_twenty_five_rows(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse(
                    'civilian-victim-map-info-page',
                    args=['location-test-woreda'],
                )
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['civilian_victims']), 25)
        self.assertEqual(response.context['page'].paginator.count, 30)
        self.assertContains(response, 'Page 1 of 2')
        self.assertLessEqual(len(queries), 4)


class UnidentifiedCivilianVictimsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        woreda = Tigray_woreda.objects.create(
            woreda_name='Unidentified Test Woreda',
            latitude='13.5',
            longitude='39.5',
            zone='Test Zone',
        )
        Unverified_civilian.objects.bulk_create([
            Unverified_civilian(
                location=f'Test Location {index:02d}',
                number_of_civilian=index + 1,
                perpetrator='Killed by Ethiopian forces',
                woreda=woreda,
                zone='Test Zone',
                source='Test source',
            )
            for index in range(25)
        ])

    def test_initial_page_loads_ten_records_with_bounded_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('unverified-civilian-victim'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['page'].object_list), 10)
        self.assertEqual(response.context['filtered_count'], 25)
        self.assertEqual(response.context['total_civilians'], 325)
        self.assertContains(response, 'id="datatable2"')
        self.assertLessEqual(len(queries), 4)

    def test_htmx_pagination_returns_only_results_in_two_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse('unverified-civilian-victim'),
                {'page': 2},
                HTTP_HX_REQUEST='true',
            )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'public_partials/unverified_results.html')
        self.assertEqual(len(response.context['page'].object_list), 10)
        self.assertContains(response, 'Page 2 of 3')
        self.assertNotContains(response, '<main')
        self.assertLessEqual(len(queries), 2)

    def test_location_search_ignores_case(self):
        for query in ('test location 01', 'Test Location 01', 'TEST LOCATION 01'):
            with self.subTest(query=query):
                response = self.client.get(
                    reverse('unverified-civilian-victim'),
                    {'q': query},
                    HTTP_HX_REQUEST='true',
                )

                self.assertEqual(response.context['filtered_count'], 1)
                self.assertContains(response, 'Test Location 01')

    def test_boosted_navigation_returns_the_unidentified_page_shell(self):
        response = self.client.get(
            reverse('unverified-civilian-victim'),
            HTTP_HX_REQUEST='true',
            HTTP_HX_BOOSTED='true',
        )

        self.assertTemplateUsed(response, 'unverified_civilian_victim.html')
        self.assertContains(response, 'id="page-content"')
        self.assertContains(response, 'Loading victims...')


class SubmitVictimInformationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.woreda = Tigray_woreda.objects.create(
            woreda_name='Submission Test Woreda',
            latitude='13.5',
            longitude='39.5',
            zone='Test Zone',
        )

    def setUp(self):
        cache.delete('submission-form-woreda-names')

    def test_submission_page_contains_sender_and_victim_sections(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('send-information'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Civilian Victim Information Submission Form')
        self.assertContains(response, 'Sender Information')
        self.assertContains(response, 'Civilian Victim Information')
        self.assertContains(response, 'name="sender_fullname"')
        self.assertContains(response, 'name="first_name"')
        self.assertContains(response, 'parsley.min.js')
        self.assertContains(response, 'Date of Event (Optional)')
        self.assertLessEqual(len(queries), 1)

        with CaptureQueriesContext(connection) as warm_queries:
            warm_response = self.client.get(reverse('send-information'))
        self.assertEqual(warm_response.status_code, 200)
        self.assertEqual(len(warm_queries), 0)

    def test_submission_form_still_creates_pending_victim(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.post(reverse('send-information'), {
                'sender_fullname': 'Test Sender',
                'sender_address': 'Test Address',
                'sender_email': 'sender@example.com',
                'sender_phone': '+251900000000',
                'first_name': 'Test',
                'middle_name': 'Civilian',
                'last_name': 'Victim',
                'gender': 'Male',
                'age': '35',
                'perpetrator': 'Killed by Ethiopian forces',
                'woreda': self.woreda.woreda_name,
                'place': 'Test Place',
                'date_of_event': '2021-01-01',
                'remark': 'Test submission',
            })

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(response.content, {'success': True})
        self.assertLessEqual(len(queries), 2)
        victim = Civilian_victims.objects.get(full_name='Test Civilian Victim')
        self.assertFalse(victim.approval)


class PhotoArchivePerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        woreda = Tigray_woreda.objects.create(
            woreda_name='Archive Test Woreda',
            latitude='13.5',
            longitude='39.5',
            zone='Test Zone',
        )
        Photo_archive.objects.bulk_create([
            Photo_archive(
                location=f'Archive Location {index:02d}',
                woreda=woreda,
                description=f'Archive description {index:02d}',
                photo=f'photo_archive/test-{index:02d}.jpg',
            )
            for index in range(64)
        ])

    def test_only_signed_in_superusers_receive_photo_edit_links(self):
        archive = reverse('archive-photo')
        user_model = get_user_model()
        superuser = user_model.objects.create_user(username='photo-editor', is_staff=True, is_superuser=True)
        staff = user_model.objects.create_user(username='photo-staff', is_staff=True)
        regular = user_model.objects.create_user(username='photo-user')
        for user in (superuser, None, staff, regular):
            if user is None:
                self.client.logout()
            else:
                self.client.force_login(user)
            for params, headers in (
                ({}, {}),
                ({'woreda': 'Archive Test Woreda'}, {'HX-Request': 'true'}),
                ({'page': 2, 'append': 1}, {'HX-Request': 'true'}),
            ):
                with self.subTest(user=user, params=params):
                    response = self.client.get(archive, params, headers=headers)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(len(response.context['page']), 30)
                    if user == superuser:
                        self.assertIn('no-store', response['Cache-Control'])
                        self.assertContains(response, 'bi-pencil-fill', count=30)
                    else:
                        self.assertNotContains(response, 'bi-pencil-fill')
                    for item in response.context['page']:
                        url = reverse('update-photo-archive', args=[item.pk])
                        if user == superuser:
                            self.assertContains(response, f'href="{url}" hx-boost="false" hx-history="false"', count=1)
                        else:
                            self.assertNotContains(response, url)

    def test_homepage_photo_edits_stay_private_with_cold_and_warm_caches(self):
        self.addCleanup(cache.clear)
        homepage = reverse('app-index')
        users = get_user_model().objects
        superuser = users.create_user(username='homepage-editor', is_staff=True, is_superuser=True)
        staff = users.create_user(username='homepage-staff', is_staff=True)
        Administrator.objects.create(user=staff, civilian_role=True)
        victims = Civilian_victims.objects.bulk_create([
            Civilian_victims(
                full_name=f'Homepage Victim {index}', gender='Female', zone='Test Zone',
                picture=f'civilian_victims_pic/homepage-{index}.jpg', approval=True,
                perpetrator='Killed by Eritrean forces',
            )
            for index in range(2)
        ])

        for warm_cache in (False, True):
            with self.subTest(warm_cache=warm_cache):
                cache.clear()
                if warm_cache:
                    self.client.get(homepage)
                self.client.force_login(superuser)
                response = self.client.get(homepage)
                self.assertIn('no-store', response['Cache-Control'])
                self.assertContains(response, 'bi-pencil-fill', count=12 + len(victims))
                links = [reverse('update-photo-archive', args=[item.pk])
                         for item in response.context['photo_archives']]
                links.extend(reverse('update-civilian-victim', args=[victim.pk]) for victim in victims)
                for victim in victims:
                    profile = reverse('view-victim-info', args=[victim.pk])
                    self.assertContains(response, f'href="{profile}"')
                for link in links:
                    self.assertContains(response, f'href="{link}" hx-boost="false" hx-history="false"', count=1)

                self.client.logout()
                public = self.client.get(homepage)
                self.client.force_login(staff)
                for page in (public, self.client.get(homepage)):
                    self.assertNotContains(page, 'bi-pencil-fill')
                    for link in links:
                        self.assertNotContains(page, link)
                self.client.logout()

    def test_archive_history_restore_after_logout_returns_full_public_page(self):
        response = self.client.get(
            reverse('archive-photo'),
            headers={'HX-Request': 'true', 'HX-History-Restore-Request': 'true'},
        )
        self.assertTemplateUsed(response, 'archive_by_photo.html')
        self.assertNotContains(response, 'bi-pencil-fill')

    def test_initial_archive_loads_thirty_records_with_bounded_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('archive-photo'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['page'].object_list), 30)
        self.assertEqual(response.context['filtered_count'], 64)
        self.assertContains(response, 'Load More')
        self.assertContains(response, 'htmx.org@1.9.12')
        self.assertContains(response, 'data-copy-photo=', count=30)
        html = response.content.decode()
        self.assertLess(html.index('class="photo-share"'), html.index('class="photo-caption"'))
        self.assertNotContains(response, 'photo-share__label')
        self.assertContains(response, '<option value="" selected>All Photographs</option>', count=1)
        self.assertContains(response, 'All Photographs', count=1)
        self.assertContains(response, 'Civilian Killings and Massacres')
        self.assertLessEqual(len(queries), 4)  # Count, page, woredas and category options.

    def test_category_combines_with_woreda_and_all_includes_untagged_photos(self):
        url = reverse('archive-photo')
        selected = Photo_archive.objects.get(location='Archive Location 01')
        other = Photo_archive.objects.get(location='Archive Location 02')
        other.woreda = None
        other.save(update_fields=['woreda'])
        category = PhotoCategory.objects.get(name='Forced Displacement')
        selected.categories.add(category, PhotoCategory.objects.get(name='Refugees'))
        other.categories.add(category)

        response = self.client.get(url, {'category': category.name})
        self.assertContains(response, 'value="Forced Displacement" selected')
        self.assertEqual(response.context['filtered_count'], 2)
        response = self.client.get(
            url, {'category': category.name, 'woreda': selected.woreda_id},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(list(response.context['page']), [selected])
        self.assertTemplateUsed(response, 'public_partials/photo_archive_results.html')
        for value in ('', 'All Photographs'):
            response = self.client.get(url, {'category': value})
            self.assertEqual(response.context['filtered_count'], 64)

    def test_keyword_matches_public_photo_fields_without_duplicate_results(self):
        photo = Photo_archive.objects.get(location='Archive Location 01')
        photo.categories.add(
            PhotoCategory.objects.create(name='School buildings'),
            PhotoCategory.objects.create(name='School grounds'),
        )
        url = reverse('archive-photo')
        for query in ('DESCRIPTION 01', 'Location 01', 'sChOoL'):
            with self.subTest(query=query):
                response = self.client.get(url, {'q': f'  {query}  '})
                self.assertContains(response, f'name="q" value="{query}"')
                self.assertEqual(list(response.context['page']), [photo])
        for query in ('test woreda', '   '):
            response = self.client.get(url, {'q': query})
            self.assertEqual(response.context['filtered_count'], 64)

    def test_keyword_matches_whole_words_and_literal_phrases(self):
        car, parked, other = Photo_archive.objects.all()[:3]
        car.description = 'Car'
        parked.description = 'A parked CAR, near the hospital. መኪና።'
        other.description = 'Healthcare, cars, a parked caravan and መኪናታት.'
        Photo_archive.objects.bulk_update([car, parked, other], ['description'])
        other.categories.add(PhotoCategory.objects.create(name='Carpets'))
        url = reverse('archive-photo')
        for query, expected in (
            ('car', [car, parked]),
            ('parked car', [parked]),
            ('መኪና', [parked]),
            ('car.*', []),
            ('locat', []),
            ('wored', []),
        ):
            with self.subTest(query=query):
                response = self.client.get(url, {'q': query}, HTTP_HX_REQUEST='true')
                self.assertCountEqual(response.context['page'], expected)

    def test_keyword_combines_with_category_and_woreda(self):
        selected = Photo_archive.objects.get(location='Archive Location 01')
        other = Photo_archive.objects.get(location='Archive Location 02')
        other.woreda = None
        other.save(update_fields=['woreda'])
        category = PhotoCategory.objects.get(name='Refugees')
        category.photo_archive_set.add(selected, other, Photo_archive.objects.get(location='Archive Location 10'))
        Photo_archive.objects.filter(pk__in=[selected.pk, other.pk]).update(description='A parked car')
        params = {'q': 'car', 'category': category.name, 'woreda': selected.woreda_id}
        url = reverse('archive-photo')
        response = self.client.get(url, params, HTTP_HX_REQUEST='true')
        self.assertTemplateUsed(response, 'public_partials/photo_archive_results.html')
        self.assertEqual(list(response.context['page']), [selected])
        response = self.client.get(
            url, {**params, 'q': 'no match'}, HTTP_HX_REQUEST='true', HTTP_HX_HISTORY_RESTORE_REQUEST='true',
        )
        self.assertContains(response, 'name="q" value="no match"')
        self.assertContains(response, 'No photo archives found')
        self.assertNotContains(response, 'Load More')

    def test_filtered_load_more_preserves_all_filters_without_duplicates(self):
        category = PhotoCategory.objects.get(name='Civilian Injuries')
        category.photo_archive_set.add(*Photo_archive.objects.all()[:62])
        params = {'q': 'Archive description', 'category': category.name, 'woreda': 'Archive Test Woreda'}
        url = reverse('archive-photo')
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url, {**params, 'page': 2, 'append': 1}, HTTP_HX_REQUEST='true')
        self.assertTemplateUsed(response, 'public_partials/photo_archive_batch.html')
        self.assertEqual(response.context['filtered_count'], 62)
        self.assertEqual(len(response.context['page']), 30)
        self.assertContains(response, 'q=Archive+description')
        self.assertContains(response, 'category=Civilian+Injuries')
        self.assertContains(response, 'woreda=Archive+Test+Woreda')
        self.assertContains(response, 'append=1', count=1)
        self.assertLessEqual(len(queries), 2)

    def test_empty_category_stays_selected_on_history_restore(self):
        response = self.client.get(
            reverse('archive-photo'), {'category': 'Refugees'},
            headers={'HX-Request': 'true', 'HX-History-Restore-Request': 'true'},
        )
        self.assertContains(response, 'value="Refugees" selected')
        self.assertContains(response, 'No photo archives found')
        self.assertNotContains(response, 'Load More')

    def test_htmx_load_more_returns_batch_fragment_in_two_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse('archive-photo'),
                {'page': 2, 'append': 1},
                HTTP_HX_REQUEST='true',
            )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'public_partials/photo_archive_batch.html')
        self.assertEqual(len(response.context['page'].object_list), 30)
        for item in response.context['page']:
            path = reverse('archive-photo-detail', args=[item.pk])
            self.assertContains(response, f'data-copy-photo="http://testserver{path}"', count=1)
        self.assertContains(response, 'photo-archive-load-more')
        self.assertContains(response, 'page=3')
        self.assertNotContains(response, '<main')
        self.assertLessEqual(len(queries), 2)

    def test_htmx_filter_returns_only_the_archive_results_fragment(self):
        response = self.client.get(
            reverse('archive-photo'),
            {'woreda': 'Archive Test Woreda'},
            HTTP_HX_REQUEST='true',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'public_partials/photo_archive_results.html')
        self.assertContains(response, 'class="photo-archive-fragment"')
        self.assertNotContains(response, '<main')
        self.assertNotContains(response, 'class="breadcrumbs"')

    def test_boosted_navigation_returns_the_photo_archive_page_shell(self):
        response = self.client.get(
            reverse('archive-photo'),
            HTTP_HX_REQUEST='true',
            HTTP_HX_BOOSTED='true',
        )

        self.assertTemplateUsed(response, 'archive_by_photo.html')
        self.assertContains(response, 'id="page-content"')
        self.assertContains(response, 'Loading photo archives...')

    def test_only_copy_link_has_visible_text_in_the_share_row(self):
        item = Photo_archive.objects.first()
        response = self.client.get(reverse('archive-photo-detail', args=[item.pk]))
        row = response.content.decode().split('<div class="photo-share"', 1)[1].split('</div>', 1)[0]
        self.assertEqual(strip_tags('<div' + row + '</div>').strip(), 'Copy Link')
        for platform in ('Facebook', 'X', 'LinkedIn', 'WhatsApp', 'Telegram'):
            self.assertIn(f'aria-label="Share on {platform}"', row)

    def test_photo_links_open_the_selected_photo_without_filters_or_page_parameters(self):
        item = Photo_archive.objects.last()
        path = reverse('archive-photo-detail', args=[item.pk])
        url = f'https://testserver{path}'
        encoded = quote(url, safe='')
        response = self.client.get(path, {'source': 'shared'}, secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['item'], item)
        self.assertContains(response, item.description)
        self.assertContains(response, f'property="og:url" content="{url}"')
        self.assertContains(response, f'property="og:image" content="https://testserver{item.photo.url}"')
        self.assertContains(response, 'property="og:image"', count=1)
        self.assertContains(response, f'property="og:description" content="{item.description}"')
        self.assertContains(response, f'name="twitter:description" content="{item.description}"')
        self.assertContains(response, f'data-copy-photo="{url}"')
        caption = quote(item.description, safe='')
        for target in (
            f'www.facebook.com/sharer/sharer.php?u={encoded}',
            f'twitter.com/intent/tweet?url={encoded}&amp;text={caption}',
            f'www.linkedin.com/sharing/share-offsite/?url={encoded}',
            f'wa.me/?text={encoded}%0A{caption}',
            f't.me/share/url?url={encoded}&amp;text={caption}',
        ):
            self.assertContains(response, f'href="https://{target}"')

    def test_social_cards_use_a_cached_jpeg_and_preserve_the_original(self):
        item = Photo_archive.objects.first()
        path = reverse('archive-photo-detail', args=[item.pk])
        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder):
            for image_format in ('webp', 'avif'):
                with self.subTest(image_format=image_format):
                    source = BytesIO()
                    Image.new('RGB', (300, 600), 'white').save(source, format=image_format)
                    item.photo.save(f'portrait.{image_format}', ContentFile(source.getvalue()))
                    response = self.client.get(path, secure=True)
                    preview = response.context['preview_url']
                    self.assertContains(response, f'property="og:image" content="{preview}"')
                    self.assertContains(response, f'name="twitter:image" content="{preview}"')
                    self.assertContains(response, f'src="{item.display_url()}"')
                    self.assertNotContains(response, f'src="{item.photo.url}"')
                    with item.photo.open('rb') as original:
                        self.assertEqual(original.read(), source.getvalue())
                    self.assertContains(response, 'property="og:image:type" content="image/jpeg"')
                    self.assertEqual(self.client.get(path, secure=True).context['preview_url'], preview)
                    with item.photo.storage.open(preview.removeprefix('https://testserver/media/')) as file:
                        with Image.open(file) as image:
                            self.assertEqual(image.format, 'JPEG')
                            self.assertEqual(image.size, (1200, 630))

    def test_graphic_photo_uses_warning_preview_and_requires_reveal(self):
        item = Photo_archive.objects.first()
        item.graphic = True
        item.save(update_fields=['graphic'])
        response = self.client.get(reverse('archive-photo-detail', args=[item.pk]))
        self.assertContains(response, 'property="og:image" content="http://testserver/static/img/graphic_img.png"')
        self.assertContains(response, '<details>')
        self.assertContains(response, 'Graphic content')

    def test_missing_photo_returns_404(self):
        response = self.client.get(reverse('archive-photo-detail', args=[uuid4()]))
        self.assertEqual(response.status_code, 404)
