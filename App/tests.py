from datetime import date
from html import unescape

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .models import Civilian_victims, Photo_archive, Tigray_woreda, Unverified_civilian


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
            for index in range(14)
        ])

    def test_initial_archive_loads_six_records_with_bounded_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('archive-photo'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['page'].object_list), 6)
        self.assertEqual(response.context['filtered_count'], 14)
        self.assertContains(response, 'Load More')
        self.assertContains(response, 'htmx.min.js')
        self.assertLessEqual(len(queries), 3)

    def test_htmx_load_more_returns_batch_fragment_in_two_queries(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse('archive-photo'),
                {'page': 2, 'append': 1},
                HTTP_HX_REQUEST='true',
            )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'public_partials/photo_archive_batch.html')
        self.assertEqual(len(response.context['page'].object_list), 6)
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
