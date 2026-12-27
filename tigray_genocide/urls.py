from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path
from django.views.static import serve as serve_media

from App import views
from .legacy_urls import legacy_urlpatterns


urlpatterns = [
    path('admin/', admin.site.urls),
    path('captcha/', include('captcha.urls')),
    path('summernote/', include('django_summernote.urls')),

    # Home and civilian victims
    path('', views.index, name='app-index'),
    path('civilian-victims/', views.civilian_victims_by_name, name='civilian_victims_by_name'),
    path('civilian-victims/photos/', views.Civilian_victim_photo_page, name='civilian-victim-photo-page'),
    path('civilian-victims/search/', views.Search_civilian, name='search-civilian-victim'),
    path('civilian-victims/locations/', views.Civilian_victim_by_map, name='civilian-victim-map-page'),
    path(
        'civilian-victims/locations/<str:woreda_pr>/',
        views.Civilian_victim_by_map_info,
        name='civilian-victim-map-info-page',
    ),
    path(
        'civilian-victims/unidentified/',
        views.unverified_civilian_victims_by_name,
        name='unverified-civilian-victim',
    ),
    path('civilian-victims/submit/', views.Send_us_information, name='send-information'),
    path('civilian-victims/<slug:id>/', views.view_victim_info, name='view-victim-info'),

    # Articles and panel discussions
    path('articles/', views.Articles_page, name='app-articles-page'),
    path('articles/search/', views.Search_article, name='search-articles-page'),
    path('articles/categories/<slug:category>/', views.General_category_articles, name='article-category'),
    path('articles/<slug:id>/', views.View_article, name='view-article'),
    path('articles/<slug:article_id>/comments/', views.Article_comment, name='article-comment'),
    path('panel-discussions/', views.Webinar_discussion_page, name='webinar-discussion-page'),
    path('panel-discussions/<slug:id>/', views.View_webinar_discussion, name='view-webinar-discussion'),

    # Archives and site information
    path('archives/photos/', views.Archive_photo, name='archive-photo'),
    path('archives/photos/search/', views.Search_archive_photo, name='search-archive-photo'),
    path('archives/photos/<uuid:pk>/', views.archive_photo_detail, name='archive-photo-detail'),
    path('archives/videos/', views.Archive_video, name='archive-video'),
    path('archives/videos/<slug:id>/', views.Watch_video, name='watch-video'),
    path('archives/submit/', views.Send_archive, name='send-archive'),
    path('about/', views.About_us, name='about-us'),
    path('contact/', views.Contact_us, name='contact-us'),

    # Staff access
    path('staff/login/', views.Admin_login, name='admin-login'),
    path('staff/logout/', views.Admin_logout, name='admin-logout'),
    path('staff/dashboard/', views.admin_dashboard, name='admin-dashboard'),
    path(
        'staff/password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='admin_templates/account_templates/reset_password.html',
        ),
        name='reset_password',
    ),
    path(
        'staff/password-reset/sent/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='admin_templates/account_templates/reset_password_sent.html',
        ),
        name='password_reset_done',
    ),
    path(
        'staff/password-reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='admin_templates/account_templates/reset.html',
        ),
        name='password_reset_confirm',
    ),
    path(
        'staff/password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='admin_templates/account_templates/reset_password_confirm.html',
        ),
        name='password_reset_complete',
    ),

    # Civilian records
    path('staff/civilian-victims/', views.civilian_data_management, name='civilian-data-management'),
    path('staff/civilian-victims/add/', views.add_civilian_victim, name='admin-add-civilian'),
    path(
        'staff/civilian-victims/data/',
        views.civilian_data_management_data,
        name='civilian-data-management-data',
    ),
    path(
        'staff/civilian-victims/export/<str:export_format>/',
        views.civilian_data_management_export,
        name='civilian-data-management-export',
    ),
    path(
        'staff/civilian-victims/export-data/',
        views.civilian_data_management_export_data,
        name='civilian-data-management-export-data',
    ),
    path(
        'staff/civilian-victims/<slug:pk>/edit/',
        views.Update_Civilian_Victim.as_view(),
        name='update-civilian-victim',
    ),
    path(
        'staff/civilian-victims/<slug:pk>/delete/',
        views.delete_civilian_victim_item,
        name='delete-civilian-victim',
    ),

    path(
        'staff/unidentified-victims/',
        views.Unverified_civilian_data_management,
        name='unverified-civilian-data-management',
    ),
    path('staff/unidentified-victims/add/', views.Add_unverified_civilian, name='add-unverified-civilian'),
    path(
        'staff/unidentified-victims/data/',
        views.unverified_civilian_data_management_data,
        name='unverified-civilian-data-management-data',
    ),
    path(
        'staff/unidentified-victims/export-data/',
        views.unverified_civilian_data_management_export_data,
        name='unverified-civilian-data-management-export-data',
    ),
    path(
        'staff/unidentified-victims/<slug:pk>/edit/',
        views.Update_unverified_Civilian_Victim.as_view(),
        name='update-unverified-civilian-victim',
    ),
    path(
        'staff/unidentified-victims/<slug:pk>/delete/',
        views.delete_unverified_civilian_victim,
        name='delete-unverified-civilian-victim',
    ),

    # Article and panel discussion management
    path('staff/articles/', views.Analysis_articles_management, name='analysis-article-management'),
    path('staff/articles/write/', views.Write_article, name='write-article'),
    path('staff/articles/drafts/', views.Draft_articles_management, name='draft-article-management'),
    path('staff/articles/drafts/save/', views.Draft_article, name='draft-article'),
    path(
        'staff/articles/data/',
        views.analysis_article_management_data,
        name='analysis-article-management-data',
    ),
    path(
        'staff/articles/<slug:pk>/edit/',
        views.Update_Article_Analysis.as_view(),
        name='update-analysis-article',
    ),
    path('staff/articles/<slug:pk>/delete/', views.delete_analysis_article, name='delete-analysis-article'),

    path(
        'staff/panel-discussions/',
        views.Webinar_discussion_management,
        name='webinar-discussion-management',
    ),
    path('staff/panel-discussions/add/', views.Add_webinar_discussion, name='add-webinar-discussion'),
    path(
        'staff/panel-discussions/data/',
        views.webinar_discussion_management_data,
        name='webinar-discussion-management-data',
    ),
    path(
        'staff/panel-discussions/<slug:pk>/edit/',
        views.Update_webinar_discussion.as_view(),
        name='update-webinar-discussion',
    ),
    path(
        'staff/panel-discussions/<slug:pk>/delete/',
        views.delete_webinar_discussion,
        name='delete-webinar-discussion',
    ),

    # Archive management
    path('staff/archives/photos/', views.Archive_manage_photo, name='manage-photo-archive'),
    path('staff/archives/photos/add/', views.Archive_create_photo, name='add-photo-archive'),
    path(
        'staff/archives/photos/data/',
        views.photo_archive_management_data,
        name='photo-archive-management-data',
    ),
    path(
        'staff/archives/photos/<slug:pk>/edit/',
        views.Update_photo_archive.as_view(),
        name='update-photo-archive',
    ),
    path('staff/archives/photos/<slug:pk>/delete/', views.delete_photo_archive, name='delete-photo-archive'),

    path('staff/archives/videos/', views.Archive_manage_video, name='manage-video-archive'),
    path('staff/archives/videos/add/', views.Archive_create_video, name='add-video-archive'),
    path(
        'staff/archives/videos/data/',
        views.video_archive_management_data,
        name='video-archive-management-data',
    ),
    path(
        'staff/archives/videos/<slug:pk>/edit/',
        views.Update_video_archive.as_view(),
        name='update-video-archive',
    ),
    path('staff/archives/videos/<slug:pk>/delete/', views.delete_video_archive, name='delete-video-archive'),

    # Accounts, approvals and settings
    path('staff/accounts/', views.Manage_admin_account, name='manage-admin-account'),
    path('staff/accounts/create/', views.Create_admin_account, name='create-admin-account'),
    path(
        'staff/accounts/<slug:admin_id>/permissions/',
        views.Update_admin_permissions.as_view(),
        name='update-admin-permissions',
    ),
    path(
        'staff/accounts/<slug:admin_id>/deactivate/',
        views.Deactivate_admin_account,
        name='deactivate-admin-account',
    ),
    path('staff/pending/', views.Pending_posts_management, name='pending-posts-management'),
    path(
        'staff/pending/civilian-victims/<slug:pk>/approve/',
        views.Approve_Civilian_Victim.as_view(),
        name='approve-civilian-victim',
    ),
    path(
        'staff/pending/articles/<slug:pk>/approve/',
        views.Approve_Article_Analysis.as_view(),
        name='approve-analysis-articles',
    ),
    path('staff/settings/', views.Account_settings, name='account-settings'),
    path('staff/settings/password/', views.Password_settings, name='password-settings'),
    path('staff/settings/profile-picture/', views.Profile_picture_settings, name='profile-picture-settings'),
    path(
        'staff/settings/webmail-password/',
        views.Webmail_password_setting,
        name='webmail-password-settings',
    ),
    path('staff/database/export/', views.export_database, name='export-database'),
]
urlpatterns += legacy_urlpatterns

# Passenger currently routes media requests through Django. Keep those files
# available when DEBUG is disabled; the cache-header middleware applies the
# browser policy. A dedicated web server or CDN can replace this route later.
urlpatterns += [
    re_path(
        r'^media/(?P<path>.*)$',
        serve_media,
        {'document_root': settings.MEDIA_ROOT},
    ),
]

handler404 = views.custom_404_view
