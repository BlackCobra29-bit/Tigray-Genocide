"""Redirect previously published URLs. Only canonical routes have names."""

from django.http import HttpResponsePermanentRedirect
from django.urls import path, reverse


def redirect_legacy(request, target, **kwargs):
    location = reverse(target, kwargs=kwargs)
    query = request.META.get('QUERY_STRING')
    if query:
        location += '?' + query
    # Preserve the method and body of forms opened before the URL change.
    status = 301 if request.method in ('GET', 'HEAD') else 308
    return HttpResponsePermanentRedirect(location, status=status)


LEGACY_ROUTES = {
    'Civilian-victims-by-name/': 'civilian_victims_by_name',
    'Civilina-victims-photo/': 'civilian-victim-photo-page',
    'search-civilian-victim/': 'search-civilian-victim',
    'Civilina-victims-location': 'civilian-victim-map-page',
    'Civilina-victims-location-information/<str:woreda_pr>': 'civilian-victim-map-info-page',
    'Unverified-Civilina-victims': 'unverified-civilian-victim',
    'Send-information/': 'send-information',
    'View-victim-info/<slug:id>': 'view-victim-info',
    'Articles-page/': 'app-articles-page',
    'Searched-articles/': 'search-articles-page',
    'Article-category/<slug:category>': 'article-category',
    'View-article/<slug:id>': 'view-article',
    'Article-comment/<slug:article_id>': 'article-comment',
    'Webinar-discussion-page': 'webinar-discussion-page',
    'View-panel-discussion/<slug:id>': 'view-webinar-discussion',
    'Archive-photo/': 'archive-photo',
    'Search-archive-photo/': 'search-archive-photo',
    'Archive-photo/<uuid:pk>/': 'archive-photo-detail',
    'Archive-video/': 'archive-video',
    'Watch-video/<slug:id>': 'watch-video',
    'Send-archive/': 'send-archive',
    'About-us/': 'about-us',
    'Contact-us/': 'contact-us',
    'Adminstrator-login-page/': 'admin-login',
    'Admin-logout/': 'admin-logout',
    'Admin-dashboard/': 'admin-dashboard',
    'reset-password/': 'reset_password',
    'reset-password-sent/': 'password_reset_done',
    'reset-password/<uidb64>/<token>': 'password_reset_confirm',
    'reset-password-complete/': 'password_reset_complete',
    'Civilian-data-management/': 'civilian-data-management',
    'Add-civilian-victim/': 'admin-add-civilian',
    'Civilian-data-management/data/': 'civilian-data-management-data',
    'Civilian-data-management/export/<str:export_format>/': 'civilian-data-management-export',
    'Civilian-data-management/export-data/': 'civilian-data-management-export-data',
    'Update-civilian-victim/<slug:pk>': 'update-civilian-victim',
    'Delete-civilian-victim/<slug:pk>': 'delete-civilian-victim',
    'Unverified-civilian-data-management/': 'unverified-civilian-data-management',
    'Add-unverified-civilian-data': 'add-unverified-civilian',
    'Unverified-civilian-data-management/data/': 'unverified-civilian-data-management-data',
    'Unverified-civilian-data-management/export-data/': 'unverified-civilian-data-management-export-data',
    'Update-unverified-civilian-victim/<slug:pk>': 'update-unverified-civilian-victim',
    'Delete-unverified-civilian-victim/<slug:pk>': 'delete-unverified-civilian-victim',
    'Article-data-management/': 'analysis-article-management',
    'Write-article/': 'write-article',
    'Draft-data-management/': 'draft-article-management',
    'Draft-article/': 'draft-article',
    'Article-data-management/data/': 'analysis-article-management-data',
    'Update-analysis-article/<slug:pk>': 'update-analysis-article',
    'Delete-analysis-article/<slug:pk>': 'delete-analysis-article',
    'Webinar-data-management/': 'webinar-discussion-management',
    'Add-webinar-discussion/': 'add-webinar-discussion',
    'Webinar-data-management/data/': 'webinar-discussion-management-data',
    'Update-webinar-discussion/<slug:pk>': 'update-webinar-discussion',
    'Delete-webinar-discussion/<slug:pk>': 'delete-webinar-discussion',
    'Photo-archive-management/': 'manage-photo-archive',
    'Add-photo-archive/': 'add-photo-archive',
    'Photo-archive-management/data/': 'photo-archive-management-data',
    'Update-photo-archive/<slug:pk>': 'update-photo-archive',
    'Delete-photo-archive/<slug:pk>': 'delete-photo-archive',
    'Video-archive-management/': 'manage-video-archive',
    'Add-video-archive/': 'add-video-archive',
    'Video-archive-management/data/': 'video-archive-management-data',
    'Update-video-archive/<slug:pk>': 'update-video-archive',
    'Delete-video-archive/<slug:pk>': 'delete-video-archive',
    'Manage-admin-account/': 'manage-admin-account',
    'Create-admin-account/': 'create-admin-account',
    'Update-permissions/<slug:admin_id>': 'update-admin-permissions',
    'Deativate-admin-account/<slug:admin_id>': 'deactivate-admin-account',
    'Pending-posts-management/': 'pending-posts-management',
    'Approve-civilian-victim-information/<slug:pk>': 'approve-civilian-victim',
    'Approve-analysis-articles/<slug:pk>': 'approve-analysis-articles',
    'Account-settings/': 'account-settings',
    'Password-settings/': 'password-settings',
    'Profile-picture-settings/': 'profile-picture-settings',
    'webmail-password-settings/': 'webmail-password-settings',
    'export_database/': 'export-database',
    'Adminstrator-login-page': 'admin-login',
}

legacy_urlpatterns = [
    path(route, redirect_legacy, {'target': target})
    for route, target in LEGACY_ROUTES.items()
]
