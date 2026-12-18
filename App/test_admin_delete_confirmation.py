from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Administrator, Analysis_articles, Civilian_victims


class AdminDeleteConfirmationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.superuser = users.create_superuser(username='delete-superuser')
        cls.admin = users.create_user(username='delete-admin')
        Administrator.objects.create(user=cls.superuser)
        Administrator.objects.create(user=cls.admin)

    def test_pending_edit_confirmation_returns_to_the_pending_list(self):
        self.client.force_login(self.superuser)
        victim = Civilian_victims.objects.create(full_name='Pending civilian')
        article = Analysis_articles.objects.create(
            title='Pending article',
            thumbnail='articles_thumbnail/pending.png',
        )
        pending_url = reverse('pending-posts-management')
        cases = [
            (victim, 'approve-civilian-victim', 'delete-civilian-victim'),
            (article, 'approve-analysis-articles', 'delete-analysis-article'),
        ]
        for record, edit_route, delete_route in cases:
            with self.subTest(edit_route=edit_route):
                delete_url = reverse(delete_route, args=[record.pk])
                page = self.client.get(reverse(edit_route, args=[record.pk]))
                self.assertContains(page, f'data-delete-url="{delete_url}"')
                self.assertContains(page, 'data-delete-return-to-management="pending"')

                response = self.client.post(
                    delete_url, {'return_to_management': 'pending'},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()['redirect_url'], pending_url)
                self.assertFalse(type(record).objects.filter(pk=record.pk).exists())
                self.assertContains(
                    self.client.get(pending_url), response.json()['message'],
                )

    def test_account_confirmation_deactivates_the_account(self):
        self.client.force_login(self.superuser)
        delete_url = reverse('deactivate-admin-account', args=[self.admin.pk])
        account_url = reverse('manage-admin-account')
        edit_url = reverse('update-admin-permissions', args=[self.admin.pk])
        for url in [account_url, edit_url]:
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertContains(page, f'data-delete-url="{delete_url}"')
                self.assertContains(page, 'data-deactivate-account')

        response = self.client.post(
            delete_url,
            {'return_to_management': '1'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['redirect_url'], account_url)
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_active)
        self.assertContains(self.client.get(account_url), response.json()['message'])

    def test_account_deactivation_requires_a_superuser_and_protects_superusers(self):
        url = reverse('deactivate-admin-account', args=[self.admin.pk])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

        self.client.force_login(self.superuser)
        protected_url = reverse('deactivate-admin-account', args=[self.superuser.pk])
        self.assertEqual(self.client.post(protected_url).status_code, 404)
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)
