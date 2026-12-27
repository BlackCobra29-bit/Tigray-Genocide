import re
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import get_resolver, include, path, resolve, reverse

from tigray_genocide.legacy_urls import LEGACY_ROUTES
from .models import Administrator, Analysis_articles, Civilian_victims, Tigray_woreda


# Mount the site at a different path to exercise links after a URL change.
urlpatterns = [path('example/', include('tigray_genocide.urls'))]


class RouteTests(SimpleTestCase):
    def test_named_routes_use_lowercase_hyphenated_segments(self):
        for pattern in get_resolver().url_patterns:
            if getattr(pattern, 'name', None):
                with self.subTest(name=pattern.name):
                    route = re.sub(r'<[^>]+>', 'parameter', str(pattern.pattern))
                    self.assertRegex(route, r'^(?:[a-z0-9]+(?:-[a-z0-9]+)*/)*$')

    def test_old_links_redirect_to_named_routes_and_keep_query_strings(self):
        examples = {
            'pk': 'c4d6f847-5196-4da2-a05c-46bfff168962',
            'id': '44ce444d-5c52-4b83-ac46-dc81fc6f53b2',
            'article_id': '44ce444d-5c52-4b83-ac46-dc81fc6f53b2',
            'admin_id': '12',
            'category': 'general',
            'woreda_pr': 'test-woreda',
            'export_format': 'csv',
            'uidb64': 'MTI',
            'token': 'aB3-123',
        }
        query = '?page=2&q=a%2Bb&q=two+words'
        for route, name in LEGACY_ROUTES.items():
            with self.subTest(route=route):
                template = re.sub(r'<(?:\w+:)?(\w+)>', r'{\1}', route)
                old_url = '/' + template.format(**examples)
                kwargs = resolve(old_url).captured_kwargs
                destination = reverse(name, kwargs=kwargs)
                self.assertEqual(resolve(destination).url_name, name)
                self.assertRedirects(
                    self.client.get(old_url + query), destination + query,
                    status_code=301, fetch_redirect_response=False,
                )

    def test_old_post_preserves_method_and_body(self):
        response = self.client.post('/Contact-us/', {'subject': 'Hello'})
        self.assertEqual(response.status_code, 308)
        self.assertEqual(response.url, reverse('contact-us'))

    def test_staff_login_redirect_uses_named_routes(self):
        dashboard = reverse('admin-dashboard')
        response = self.client.get(dashboard)
        self.assertEqual(urlsplit(response.url).path, reverse('admin-login'))
        self.assertEqual(urlsplit(response.url).query, 'authentication_required=' + dashboard)


@override_settings(ROOT_URLCONF=__name__)
class MountedSiteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_map_marker_and_selector_both_use_the_location_route(self):
        woreda = Tigray_woreda.objects.create(pk='Example Town', latitude='14', longitude='39')
        Civilian_victims.objects.create(woreda=woreda, full_name='Example', approval=True)
        response = self.client.get(reverse('civilian-victim-map-page'))
        location = reverse('civilian-victim-map-info-page', args=['example-town'])
        self.assertContains(response, f'data-url="{location}"')
        self.assertIn(location, response.context['geolocation'])

    def test_account_email_uses_the_absolute_login_url(self):
        user = get_user_model().objects.create_superuser(username='manager')
        Administrator.objects.create(user=user)
        self.client.force_login(user)
        response = self.client.post(reverse('create-admin-account'), {
            'admin_first_name': 'New', 'admin_last_name': 'Editor',
            'admin_username': 'editor', 'admin_email': 'editor@example.com',
        }, secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(f'href="https://testserver{reverse("admin-login")}"', mail.outbox[0].body)

    def test_public_form_actions_follow_the_mount_point(self):
        for name in ('contact-us', 'send-information', 'send-archive'):
            with self.subTest(name=name):
                url = reverse(name)
                self.assertContains(self.client.get(url), f'action="{url}"')

    def test_article_links_and_comment_redirect_follow_the_mount_point(self):
        article = Analysis_articles.objects.create(title='Test article', approval=True)
        url = reverse('view-article', args=[article.pk])
        comment_url = reverse('article-comment', args=[article.pk])
        response = self.client.get(url, HTTP_HX_BOOSTED='true', HTTP_HX_REQUEST='true')
        self.assertContains(response, 'data-route-name="view-article"')
        self.assertContains(response, f'action="{comment_url}"')
        self.assertContains(response, f'href="{reverse("article-category", args=["general"])}"')
        response = self.client.post(comment_url, {
            'name': 'Reader', 'email': 'reader@example.com', 'comment': 'Thanks',
        })
        self.assertRedirects(response, url)
