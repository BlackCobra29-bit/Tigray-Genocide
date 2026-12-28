# import libraries to export SQL backup
import subprocess
import os
from tempfile import TemporaryDirectory
from django.conf import settings
from django.templatetags.static import static
from django.http import Http404, HttpResponse
from datetime import datetime
from django.db import transaction
from django.db.models import Sum, Count
# end of block
from django.shortcuts import render, redirect
from django.core.cache import cache
from django.middleware.csrf import REASON_NO_CSRF_COOKIE
from django.views.csrf import csrf_failure
from django.views.decorators.cache import cache_page, never_cache
from django.views.decorators.http import require_GET, require_POST
from .models import Civilian_victims
from .models import Analysis_articles
from .models import Article_comments
from .models import Webinar
from .models import Photo_archive, PhotoCategory
from .models import Video_archive
from .models import Administrator
from .models import Tigray_woreda
from .models import Hero_images
from .models import Webmail_password_manager
from .models import Unverified_civilian
from django.contrib import messages
from django.views.generic import DeleteView, UpdateView
from django.contrib.messages.views import SuccessMessageMixin
from django.shortcuts import get_object_or_404
from django.urls import reverse
from .forms import Civilian_Victim_Form
from .forms import ArchiveSubmissionForm, CivilianPhotoForm, ProfilePictureForm
from .forms import AnalysisArticleForm
from .forms import Webinar_discussion_Form
from .forms import Photo_Archive_Form
from .forms import Video_Archive_Form
from .forms import Approve_Civilian_Victim_Form
from .forms import Approve_Analysis_Form
from .forms import Administrator_form
from .forms import Unverified_civilian_form
from .forms import LoginCaptchaForm
from .forms import VictimPhotoDateFilters
from django.core.paginator import Paginator
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core import serializers
from django.db.models import Exists, OuterRef, Q
from django.http import JsonResponse
from colorama import Fore
from django.core.mail import EmailMessage
from django.conf import settings
import folium
import random
import string
import plotly.graph_objs as go
from plotly.offline import plot
import urllib.parse
from django.utils.text import slugify
# to purse video url id
from urllib.parse import urlparse, parse_qs
from .admin_civilian_form import get_admin_civilian_woreda_names
from .admin_metrics import get_admin_pending_count
from .article_management import build_article_management_payload
from .civilian_exports import (
    SUPPORTED_EXPORT_FORMATS,
    build_civilian_export_payload,
    build_civilian_export_response,
)
from .civilian_management import (
    build_civilian_management_payload,
    build_unverified_export_payload,
    build_unverified_management_payload,
)
from .dashboard_summary import get_admin_dashboard_summary
from .atrocities import PERPETRATOR_GROUPS
from .homepage import get_homepage_summary
from .image_optimization import get_optimized_image_url
from .photo_archive_management import build_photo_archive_management_payload
from .text_search import case_insensitive_contains, case_insensitive_whole_word
from .video_archive_management import build_video_archive_management_payload
from .victim_map_cache import (
    VICTIM_MAP_HTML_CACHE_TIMEOUT,
    get_victim_map_cache_version,
)
from .webinar_management import build_webinar_management_payload

def custom_404_view(request, exception):
    
    return render(request, '404.html', status=404)


def get_random_instance(queryset):
    total = queryset.count()
    if total == 0:
        return None
    random_index = random.randrange(total)
    return queryset.all()[random_index]


def get_random_queryset(queryset, exclude_id=None, sample_size=10):
    if exclude_id is not None:
        queryset = queryset.exclude(id=exclude_id)
    total = queryset.count()
    if total <= sample_size:
        return list(queryset)
    random_indexes = random.sample(range(total), sample_size)
    return [queryset.all()[index] for index in random_indexes]


PUBLIC_TABLE_PAGE_SIZE = 10
PUBLIC_GRID_BATCH_SIZE = 30
PUBLIC_ARCHIVE_PAGE_SIZE = 30
PUBLIC_ARTICLE_PAGE_SIZE = 12
PUBLIC_ATROCITY_OPTIONS = tuple(PERPETRATOR_GROUPS)
PUBLIC_ATROCITY_LABELS = {
    value: label
    for label, values in PERPETRATOR_GROUPS.items()
    for value in values
}


def is_htmx_request(request):
    return request.headers.get('HX-Request') == 'true'


def is_partial_request(request):
    return (
        is_htmx_request(request)
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    ) and request.headers.get('HX-Boosted') != 'true'


def render_public_response(request, template_name, context, partial_template=None):
    if partial_template and is_partial_request(request):
        return render(request, partial_template, context)
    return render(request, template_name, context)


# Keep saved filters, map links and open submission forms working after renames.
WOREDA_ALIASES = {
    'zala anbesa': 'Zalambessa',
    'tanqua melashe': 'Tanqua Milash',
    'gulo mekeda': 'Gulomakeda',
    'kuiha': 'Quiha',
    'laelay adyabo': 'Laelay Adiyabo',
    'shire indaselassie': 'Shire Endaselassie',
    'shire indasilassie': 'Shire Endaselassie',
}


def canonical_woreda_name(value):
    name = value.strip()
    return WOREDA_ALIASES.get(name.casefold(), name)


def get_public_woreda(request):
    return canonical_woreda_name(request.GET.get('woreda', ''))


def get_public_woredas():
    return cache.get_or_set(
        'public_woreda_list',
        lambda: list(
            Tigray_woreda.objects.only(
                'woreda_name',
                'latitude',
                'longitude',
                'zone',
            )
        ),
        300,
    )


def paginate_request_queryset(request, queryset, per_page):
    return Paginator(queryset, per_page).get_page(request.GET.get('page') or 1)


def build_querystring(request, **updates):
    params = request.GET.copy()
    if 'woreda' in params:
        params['woreda'] = get_public_woreda(request)
    for key, value in updates.items():
        if value in (None, ''):
            params.pop(key, None)
        else:
            params[key] = str(value)
    return params.urlencode()


def get_verified_victim_queryset():
    return Civilian_victims.objects.filter(approval=True).select_related('woreda').only(
        'id',
        'full_name',
        'gender',
        'age',
        'perpetrator',
        'place_of_killing',
        'woreda__woreda_name',
        'source',
        'source_link',
        'date_of_event',
        'remark',
        'picture',
        'date_created',
    )


def get_public_atrocity(request):
    value = request.GET.get('perpetrator', '').strip()
    # Older photo gallery links contain doubly misencoded non-breaking spaces.
    return PUBLIC_ATROCITY_LABELS.get(value.replace('\xc3\u201a\xc2\xa0', '\xa0'), value)


def filter_verified_victims(queryset, request):
    query = request.GET.get('q', '').strip()
    perpetrator = get_public_atrocity(request)
    woreda = get_public_woreda(request)
    gender = request.GET.get('gender', '').strip()
    sort = request.GET.get('sort', 'newest').strip()

    if query:
        queryset = queryset.filter(case_insensitive_contains(query, 'full_name'))
    if perpetrator:
        queryset = queryset.filter(
            perpetrator__in=PERPETRATOR_GROUPS.get(perpetrator, (perpetrator,))
        )
    if woreda:
        queryset = queryset.filter(woreda_id=woreda)
    if gender:
        queryset = queryset.filter(gender=gender)

    sort_map = {
        'newest': '-date_created',
        'oldest': 'date_created',
        'name': 'full_name',
        'event_date': '-date_of_event',
    }
    return queryset.order_by(sort_map.get(sort, '-date_created'))


def get_unverified_victim_queryset():
    return Unverified_civilian.objects.select_related('woreda').only(
        'id',
        'location',
        'number_of_civilian',
        'perpetrator',
        'woreda__woreda_name',
        'source',
        'source_link',
        'remark',
        'date_created',
    )


def filter_unverified_victims(queryset, request):
    query = request.GET.get('q', '').strip()
    perpetrator = get_public_atrocity(request)
    woreda = get_public_woreda(request)

    if query:
        queryset = queryset.filter(case_insensitive_contains(query, 'location', 'source', 'remark'))
    if perpetrator:
        queryset = queryset.filter(
            perpetrator__in=PERPETRATOR_GROUPS.get(perpetrator, (perpetrator,))
        )
    if woreda:
        queryset = queryset.filter(woreda_id=woreda)
    return queryset


def get_victim_photo_queryset():
    return get_verified_victim_queryset().only(
        'id',
        'full_name',
        'picture',
        'perpetrator',
        'woreda__woreda_name',
        'date_created',
    )


def get_photo_archive_queryset():
    return Photo_archive.objects.select_related('woreda').only(
        'id',
        'location',
        'woreda__woreda_name',
        'date_of_event',
        'description',
        'photo',
        'graphic',
        'date_created',
    )


def build_victim_map(selected_woreda=None):
    woreda_list = get_public_woredas()
    # Cached marker HTML contains links, so include the current URL structure.
    location_key = reverse(
        'civilian-victim-map-info-page',
        args=[slugify(selected_woreda) if selected_woreda else 'all'],
    )
    map_cache_key = f'public_victim_map_html:{get_victim_map_cache_version()}:{location_key}'
    cached_map = cache.get(map_cache_key)
    if cached_map is not None:
        return cached_map, woreda_list

    victim_counts = {
        item['woreda']: item['total']
        for item in Civilian_victims.objects.filter(approval=True, woreda__isnull=False)
        .values('woreda')
        .annotate(total=Count('id'))
    }
    map_center = [13.881273, 39.127495]

    if selected_woreda:
        selected_obj = next((item for item in woreda_list if item.woreda_name == selected_woreda), None)
        if selected_obj:
            map_center = [selected_obj.latitude, selected_obj.longitude]

    folium_map = folium.Map(
        location=map_center,
        zoom_start=10 if selected_woreda else 7,
        width='100%',
        height='100%',
        tiles=None,
    )
    folium.TileLayer(
        'openstreetmap',
        name='OpenStreetMap',
        # Send the referring origin for tiles inside the embedded map.
        referrer_policy='strict-origin-when-cross-origin',
    ).add_to(folium_map)
    folium.LayerControl().add_to(folium_map)

    for woreda in woreda_list:
        if woreda.woreda_name == 'Other':
            continue
        victim_total = victim_counts.get(woreda.woreda_name, 0)
        if not victim_total:
            continue

        location_url = reverse('civilian-victim-map-info-page', args=[slugify(woreda.woreda_name)])
        popup_content = (
            f'<b><a title="Get full information" href="{location_url}" '
            f'target="_top">{woreda.woreda_name} Woreda</a></b><br>Civilian Victims: {victim_total}'
        )
        popup = folium.Popup(folium.Html(popup_content, script=True), max_width=300)
        marker_kwargs = {'popup': popup}
        if selected_woreda and woreda.woreda_name == selected_woreda:
            marker_kwargs['icon'] = folium.Icon(color='red', icon='star')
        folium.Marker((woreda.latitude, woreda.longitude), **marker_kwargs).add_to(folium_map)

    rendered_map = folium_map._repr_html_()
    cache.set(map_cache_key, rendered_map, VICTIM_MAP_HTML_CACHE_TIMEOUT)
    return rendered_map, woreda_list


def _render_homepage(request):
    random_hero_image = get_random_instance(Hero_images.objects.only('hero_image'))
    hero_image_url = (
        get_optimized_image_url(
            random_hero_image.hero_image,
            max_width=1920,
            max_height=1080,
            quality=84,
        )
        if random_hero_image
        else ''
    )

    home_page_config = get_homepage_summary()

    civilian_victims = Civilian_victims.objects.filter(approval=True).only(
        'id',
        'full_name',
        'picture',
    ).exclude(
        Q(picture='civilian_victims_pic/default.png') | Q(picture='civilian_victims_pic/default_female.jpg')
    )[:30]
    analysis_articles = Analysis_articles.objects.filter(approval=True, draft=False).select_related(
        'author', 'author__administrator'
    ).only(
        'id', 'title', 'thumbnail', 'date_created', 'author__first_name', 'author__last_name',
        'author__administrator__admin_photo'
    )[:9]
    photo_archives = Photo_archive.objects.select_related('woreda').only(
        'id', 'location', 'woreda__woreda_name', 'date_of_event', 'description', 'photo', 'graphic'
    )[:12]
    video_archives = Video_archive.objects.select_related('woreda').only(
        'id', 'description', 'location', 'woreda__woreda_name', 'online_link', 'date_of_event'
    )[:12]

    context = {
        'hero_image': hero_image_url,
        'civilian_victims': civilian_victims,
        'analysis_articles': analysis_articles,
        'photo_archives': photo_archives,
        'video_archives': video_archives,
        'home_page_config': home_page_config,
        'home_page_client_config': {
            key: value
            for key, value in home_page_config.items()
            if not key.endswith('Html')
        },
        'pie_chart_html': home_page_config.get('pieChartHtml', ''),
        'doughnut_chart_html': home_page_config.get('doughnutChartHtml', ''),
    }

    return render(request, 'index.html', context)

    """

    # line chart
    zone_list = ['Western Tigray', 'Eastern Tigray', 'Central Tigray', 'North Western Tigray',
                 'Southern Tigray', 'South Eastern Tigray', 'Mekelle Special', 'Other']

    zone_counts_verified = {
        item['zone']: item['count']
        for item in Civilian_victims.objects.filter(approval=True).values('zone').annotate(count=Count('id'))
    }
    zone_counts_unverified = {
        item['zone']: item['total']
        for item in Unverified_civilian.objects.values('zone').annotate(total=Sum('number_of_civilian'))
    }

    line_chart_data_points = [
        zone_counts_verified.get(zone, 0) + zone_counts_unverified.get(zone, 0)
        for zone in zone_list
    ]

    total_unverified = Unverified_civilian.objects.aggregate(total=Sum('number_of_civilian'))['total'] or 0
    total_count = count_civilian + total_unverified
    if total_count == 0:
        line_chart_items_percentage = [0] * len(line_chart_data_points)
    else:
        line_chart_items_percentage = [round((value * 100) / total_count, 2) for value in line_chart_data_points]


    # bar chart
    age_aggregates = Civilian_victims.objects.filter(approval=True).aggregate(
        age_0_10=Count('id', filter=Q(age__gt=0, age__lt=11)),
        age_11_17=Count('id', filter=Q(age__gte=11, age__lt=18)),
        age_18_32=Count('id', filter=Q(age__gte=18, age__lt=33)),
        age_33_48=Count('id', filter=Q(age__gte=33, age__lt=49)),
        age_49_63=Count('id', filter=Q(age__gte=49, age__lt=64)),
        age_64_79=Count('id', filter=Q(age__gte=64, age__lt=80)),
        age_80_94=Count('id', filter=Q(age__gte=80, age__lt=95)),
        age_unknown=Count('id', filter=Q(age__isnull=True))
    )

    bar_chart_data_points = [
        age_aggregates['age_0_10'] or 0,
        age_aggregates['age_11_17'] or 0,
        age_aggregates['age_18_32'] or 0,
        age_aggregates['age_33_48'] or 0,
        age_aggregates['age_49_63'] or 0,
        age_aggregates['age_64_79'] or 0,
        age_aggregates['age_80_94'] or 0,
        age_aggregates['age_unknown'] or 0
    ]

    if count_civilian == 0:
        bar_chart_items_percentage = [0] * len(bar_chart_data_points)
    else:
        bar_chart_items_percentage = [round((value * 100) / count_civilian, 2) for value in bar_chart_data_points]


    # Pie Chart

    perpetrator_list = [
        'Died from lack of food',
        'Killed by Eritrean forces',
        'Died from lack of medicine',
        'Killed by Ethiopian forces',
        'Killed by Ethiopian and Eritrean forces',
        'Killed by Amhara militia and Fano'
    ]

    perpetrator_counts_verified = {
        item['perpetrator']: item['count']
        for item in Civilian_victims.objects.filter(approval=True).values('perpetrator').annotate(count=Count('id'))
    }
    perpetrator_counts_unverified = {
        item['perpetrator']: item['total']
        for item in Unverified_civilian.objects.values('perpetrator').annotate(total=Sum('number_of_civilian'))
    }

    pi_chart_data_points = []
    verified_legend = []
    for item in perpetrator_list:
        total_items = perpetrator_counts_verified.get(item, 0) + perpetrator_counts_unverified.get(item, 0)
        if total_items > 0 and total_count > 0:
            pi_chart_data_points.append(total_items)
            verified_legend.append(f"{item} ({round((total_items / total_count) * 100, 1)}%)")

    pie_chart = go.Figure(data=[go.Pie(labels=verified_legend, values=pi_chart_data_points,
                hoverinfo='label+value', textinfo='value+percent', textposition='inside')])

    pie_chart.update_layout(
        autosize=True,
        height=360,
        margin=dict(l=0, r=0, t=0, b=0),
        legend=dict(orientation='h', yanchor='top', y=1, x=0)
    )

    pie_chart.update_traces(
        marker=dict(colors=['rgb(13, 93, 149)', 'rgb(36, 102, 71)', '#2ca02c', '#d62728', 'rgb(126, 34, 189)', 'rgb(121, 53, 40)']),
        domain=dict(y=[0, 0.6]),
        textinfo='value+percent',
        textfont=dict(color='white', size=14)
    )
    # Doughnut Chart

    gender_list = ['Male', 'Female', 'Unknown']
    gender_counts_verified = {
        item['gender']: item['count']
        for item in Civilian_victims.objects.filter(approval=True).values('gender').annotate(count=Count('id'))
    }

    total_gender_count = sum(gender_counts_verified.get(gender, 0) for gender in gender_list)

    verified_legend = []
    doughnut_chart_data_points = []
    for gender in gender_list:
        count_items = gender_counts_verified.get(gender, 0)
        if count_items > 0 and total_gender_count > 0:
            doughnut_chart_data_points.append(count_items)
            verified_legend.append(f"{gender} ({round((count_items / total_gender_count) * 100, 1)}%)")

    # Create the donut chart

    donut_chart = go.Figure(data=[go.Pie(labels=verified_legend, values=doughnut_chart_data_points, hole=0.5, 

            hoverinfo='label+value', textposition='inside', textinfo='value+percent')])

    # Update the layout to increase width and height
    donut_chart.update_layout(
    autosize=True,  # Enable autosizing to make the chart responsive
    height=320,
    margin=dict(l=0, r=0, t=0, b=0),  # Adjust margin as needed
    legend=dict(orientation="h", yanchor="top", y=1, x=0),  # Position legend at the top
)

    donut_chart.update_traces(marker=dict(colors=['rgb(102, 73, 36)', 'rgb(214, 39, 40)', 'rgb(36, 102, 71)']),

        domain=dict(y=[0, 0.72]), textinfo='value+percent', textfont=dict(color='white', size=14))



    # Convert the chart to HTML

    doughnut_plot_div = plot(donut_chart, output_type='div')

    # get sum of unverified ciivilians
    total_civilians = Unverified_civilian.objects.aggregate(total_civilians=Sum('number_of_civilian'))['total_civilians'] or 0
    
    context = {
        # counter data
        'count_civilian': count_civilian,
        'count_articles': count_articles,
        'count_panel': count_panel,
        'count_photo': count_photo,
        'count_video': count_video,
        'count_unverified_civilian':total_civilians,
        # hero image object
        'hero_image': random_hero_image.hero_image.url if random_hero_image else '',
        # section data
        'civilian_victims': civilian_victims,
        'analysis_articles': analysis_articles,
        # Chart data
        'line_data_points': line_chart_data_points,
        'bar_data_points': bar_chart_data_points,
        'bar_chart_items_percentage': bar_chart_items_percentage,
        'line_chart_items_percentage': line_chart_items_percentage,
        'photo_archives': photo_archives,
        'video_archives': video_archives,
        'pi_data_points': pie_chart.to_html(full_html=False),
        'doughnut_data_points': doughnut_plot_div,
        'home_page_config': {
            'counts': {
                'civilian': count_civilian,
                'unverified': total_civilians,
                'articles': count_articles,
                'photo': count_photo,
                'video': count_video,
            },
            'lineDataPoints': line_chart_data_points,
            'linePercentages': line_chart_items_percentage,
            'barDataPoints': bar_chart_data_points,
            'barPercentages': bar_chart_items_percentage,
        },
    }

    return render(request, 'index.html', context)
    """


_public_homepage = cache_page(settings.PUBLIC_HTML_CACHE_SECONDS)(_render_homepage)
_signed_in_homepage = never_cache(_render_homepage)


def index(request):
    # Keep personalized photo controls out of the shared homepage cache.
    if request.user.is_authenticated:
        return _signed_in_homepage(request)
    return _public_homepage(request)


def civilian_victims_by_name(request):
    filtered_queryset = filter_verified_victims(get_verified_victim_queryset(), request)
    page_obj = paginate_request_queryset(request, filtered_queryset, PUBLIC_TABLE_PAGE_SIZE)
    filtered_count = page_obj.paginator.count
    context = {
        'page_obj': page_obj,
        'page': page_obj,
        'civilian_victims': page_obj.object_list,
        'total_count': filtered_count,
        'filtered_count': filtered_count,
        'woreda_list': get_public_woredas(),
        'atrocity_options': PUBLIC_ATROCITY_OPTIONS,
        'filters': {
            'q': request.GET.get('q', '').strip(),
            'perpetrator': get_public_atrocity(request),
            'woreda': get_public_woreda(request),
            'gender': request.GET.get('gender', '').strip(),
            'sort': request.GET.get('sort', 'newest').strip(),
        },
        'querystring_builder': request.GET.urlencode(),
    }
    return render_public_response(
        request,
        'civilian_victims_by_name.html',
        context,
        partial_template='public_partials/civilian_victim_results.html',
    )

def can_edit_civilian_victims(user):
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    administrator = getattr(user, 'administrator', None)
    return bool(administrator and administrator.civilian_role)


@never_cache
def Civilian_victim_photo_page(request):
    filtered_queryset = filter_verified_victims(get_victim_photo_queryset(), request)
    date_filters = VictimPhotoDateFilters(request.GET)
    dates_valid = date_filters.is_valid()
    date_from = date_filters.cleaned_data.get('date_from') if dates_valid else None
    date_to = date_filters.cleaned_data.get('date_to') if dates_valid else None
    if not dates_valid:
        filtered_queryset = filtered_queryset.none()
    elif date_from and date_to:
        filtered_queryset = filtered_queryset.filter(date_of_event__range=(date_from, date_to))

    page_obj = paginate_request_queryset(request, filtered_queryset, PUBLIC_GRID_BATCH_SIZE)
    filtered_count = page_obj.paginator.count
    context = {
        'page_obj': page_obj,
        'page': page_obj,
        'civilian_queryset': page_obj.object_list,
        'filtered_count': filtered_count,
        'woreda_list': get_public_woredas(),
        'atrocity_options': PUBLIC_ATROCITY_OPTIONS,
        'date_filters': date_filters,
        'filters': {
            'q': request.GET.get('q', '').strip(),
            'perpetrator': get_public_atrocity(request),
            'woreda': get_public_woreda(request),
            'date_from': date_from,
            'date_to': date_to,
        },
        'next_querystring': build_querystring(request, page=page_obj.next_page_number()) if page_obj.has_next() else '',
    }
    if is_partial_request(request) and request.headers.get('HX-History-Restore-Request') != 'true':
        if dates_valid and (request.GET.get('append') == '1' or request.GET.get('page')):
            return render(request, 'public_partials/victim_photo_batch.html', context)
        return render(request, 'public_partials/victim_photo_grid.html', context)
    return render(request, 'civilin_vicitm_photo_page.html', context)
    
# a method view to search a specfic civilian victim
def Search_civilian(request):
    query_params = {}
    if request.GET.get('atrocity'):
        query_params['perpetrator'] = request.GET.get('atrocity')
    if woreda := get_public_woreda(request):
        query_params['woreda'] = woreda
    if request.GET.get('q'):
        query_params['q'] = request.GET.get('q')
    querystring = urllib.parse.urlencode(query_params)
    return redirect(f"{reverse('civilian-victim-photo-page')}?{querystring}" if querystring else reverse('civilian-victim-photo-page'))


def Civilian_victim_by_map(request):
    geolocation, woreda_list = build_victim_map()
    context = {
        'geolocation': geolocation,
        'woreda_list': woreda_list,
    }

    return render(request, 'civilian_victims_map.html', context)

def Civilian_victim_by_map_info(request, woreda_pr):
    woreda_pr = canonical_woreda_name(woreda_pr.title().replace('-', ' '))
    geolocation, woreda_list = build_victim_map(selected_woreda=woreda_pr)
    civilian_victims_by_woreda = get_verified_victim_queryset().filter(woreda_id=woreda_pr)
    page_obj = paginate_request_queryset(request, civilian_victims_by_woreda, 10)

    context = {
        'geolocation': geolocation,
        'civilian_victims': page_obj.object_list,
        'page_obj': page_obj,
        'page': page_obj,
        'woreda_list': woreda_list,
        'selected_woreda': woreda_pr,
    }
    
    return render(request, 'civilian_victims_map_info.html', context)

def view_victim_info(request, id):
    civilian_victim_item = get_object_or_404(
        Civilian_victims.objects.filter(approval=True).select_related('woreda').only(
            'id',
            'full_name',
            'gender',
            'age',
            'perpetrator',
            'place_of_killing',
            'woreda__woreda_name',
            'zone',
            'source',
            'source_link',
            'date_of_event',
            'remark',
            'picture',
        ),
        id=id,
    )

    if not civilian_victim_item.picture:
        civilian_victim_item.picture = civilian_victim_item.default_picture
    picture = civilian_victim_item.picture
    preview = picture.url
    if picture.name not in (Civilian_victims.DEFAULT_PICTURE, Civilian_victims.DEFAULT_FEMALE_PICTURE):
        preview = get_optimized_image_url(picture, 1200, 630, social_preview=True)

    context = {
        'item': civilian_victim_item,
        'share_url': request.build_absolute_uri(reverse('view-victim-info', args=[civilian_victim_item.pk])),
        'preview_url': request.build_absolute_uri(preview),
        'preview_is_jpeg': preview != picture.url,
    }

    return render(request, 'view_victim_info.html', context)

def unverified_civilian_victims_by_name(request):
    filtered_queryset = filter_unverified_victims(get_unverified_victim_queryset(), request)
    page_obj = paginate_request_queryset(request, filtered_queryset, PUBLIC_TABLE_PAGE_SIZE)
    context = {
        'page_obj': page_obj,
        'page': page_obj,
        'civilian_victims': page_obj.object_list,
        'filtered_count': filtered_queryset.count(),
        'total_civilians': filtered_queryset.aggregate(total_civilians=Sum('number_of_civilian'))['total_civilians'] or 0,
        'woreda_list': get_public_woredas(),
        'atrocity_options': PUBLIC_ATROCITY_OPTIONS,
        'filters': {
            'q': request.GET.get('q', '').strip(),
            'perpetrator': get_public_atrocity(request),
            'woreda': get_public_woreda(request),
        },
    }

    return render_public_response(
        request,
        'unverified_civilian_victim.html',
        context,
        partial_template='public_partials/unverified_results.html',
    )


def View_article(request, id):
    article_queryset = Analysis_articles.objects.filter(approval=True, draft=False).select_related(
        'author', 'author__administrator'
    ).only(
        'id',
        'title',
        'thumbnail',
        'content',
        'endf_related',
        'personal_account',
        'date_created',
        'author__first_name',
        'author__last_name',
        'author__administrator__admin_photo',
    )
    random_analysis_articles = get_random_queryset(
        article_queryset.select_related(None).only(
            'id', 'title', 'thumbnail', 'date_created'
        ),
        exclude_id=id,
        sample_size=10,
    )
    article_counts = Analysis_articles.objects.filter(approval=True, draft=False).aggregate(
        general_articles=Count('id', filter=Q(endf_related=False, personal_account=False)),
        endf_articles=Count('id', filter=Q(endf_related=True)),
        personal_acc=Count('id', filter=Q(personal_account=True)),
    )
    analysis_article_item = get_object_or_404(article_queryset, id=id)
    analysis_article_comments = Article_comments.objects.filter(article=analysis_article_item).only(
        'name', 'content', 'date_created'
    )

    context = {
        'random_articles': random_analysis_articles,
        'general_articles': article_counts['general_articles'],
        'endf_articles': article_counts['endf_articles'],
        'personal_acc': article_counts['personal_acc'],
        'item': analysis_article_item,
        'comments': analysis_article_comments
    }

    return render(request, 'view_article.html', context)


@require_POST
def Article_comment(request, article_id):
    article = get_object_or_404(Analysis_articles, id=article_id, approval=True, draft=False)
    Article_comments.objects.create(
        article=article,
        name=request.POST.get('name'),
        email=request.POST.get('email'),
        content=request.POST.get('comment'),
    )
    return redirect('view-article', id=article_id)


def Articles_page(request):
    total_articles = Analysis_articles.objects.filter(approval=True, draft=False).select_related(
        'author', 'author__administrator'
    ).only(
        'id', 'title', 'thumbnail', 'date_created', 'author__first_name', 'author__last_name',
        'author__administrator__admin_photo'
    )
    page = paginate_request_queryset(request, total_articles, PUBLIC_ARTICLE_PAGE_SIZE)

    context = {
        'page': page
    }

    return render(request, 'analysis_articles_page.html', context)

def General_category_articles(request, category):
    article_queryset = Analysis_articles.objects.filter(approval=True, draft=False).select_related(
        'author', 'author__administrator'
    ).only(
        'id', 'title', 'thumbnail', 'date_created', 'author__first_name', 'author__last_name',
        'author__administrator__admin_photo'
    )
    if category == 'general':
        article_queryset = article_queryset.filter(endf_related=False, personal_account=False)
    elif category == 'personal':
        article_queryset = article_queryset.filter(personal_account=True)
    elif category == 'endf':
        article_queryset = article_queryset.filter(endf_related=True)
    page = paginate_request_queryset(request, article_queryset, PUBLIC_ARTICLE_PAGE_SIZE)

    context = {
        'page': page
    }

    return render(request, 'articles_category.html', context)

def Search_article(request):
    search_query = (request.GET.get('q') or request.POST.get('search_query') or '').strip()
    searched_articles = Analysis_articles.objects.filter(
        approval=True,
        draft=False,
        title__icontains=search_query,
    ).select_related('author', 'author__administrator').only(
        'id', 'title', 'thumbnail', 'date_created', 'author__first_name', 'author__last_name',
        'author__administrator__admin_photo'
    ) if search_query else Analysis_articles.objects.none()

    context = {
        'search_result': searched_articles,
        'search_query': search_query,
    }

    return render(request, 'search_articles.html', context)

def Webinar_discussion_page(request):
    toatl_discussion = Webinar.objects.select_related('author').only(
        'id', 'webinar_title', 'webinar_video_url', 'date_created', 'author__first_name', 'author__last_name'
    )
    page = paginate_request_queryset(request, toatl_discussion, PUBLIC_ARTICLE_PAGE_SIZE)

    context = {
        'page': page
    }

    return render(request, 'webinar_discussion.html', context)


def View_webinar_discussion(request, id):
    webinar_discussion_item = get_object_or_404(
        Webinar.objects.select_related('author').only(
            'id', 'webinar_title', 'webinar_content', 'webinar_video_url', 'date_created',
            'author__first_name', 'author__last_name'
        ),
        id=id,
    )

    context = {
        'item': webinar_discussion_item,
    }

    return render(request, 'view_panel_discussion.html', context)

@never_cache
def Archive_photo(request):
    query = request.GET.get('q', '').strip()
    woreda = get_public_woreda(request)
    category = request.GET.get('category', '').strip()
    if category == 'All Photographs':
        category = ''
    photo_archives = get_photo_archive_queryset()
    if category:
        photo_archives = photo_archives.filter(categories__name=category)
    if woreda:
        photo_archives = photo_archives.filter(woreda_id=woreda)
    if query:
        # Match any assigned category without duplicating photos in the results.
        matching_categories = PhotoCategory.objects.filter(
            case_insensitive_whole_word(query, 'name'), photo_archive=OuterRef('pk'),
        )
        photo_archives = photo_archives.filter(
            case_insensitive_whole_word(query, 'description', 'location', 'woreda__woreda_name')
            | Exists(matching_categories)
        )
    page = paginate_request_queryset(request, photo_archives, PUBLIC_ARCHIVE_PAGE_SIZE)

    context = {
        'page': page,
        'filtered_count': page.paginator.count,
        'q': query,
        'woreda': woreda,
        'next_querystring': build_querystring(
            request, q=query, category=category, page=page.next_page_number(), append=None,
        ) if page.has_next() else '',
    }
    # HTMX must fetch the full page when edit links prevent a history snapshot.
    if is_partial_request(request) and request.headers.get('HX-History-Restore-Request') != 'true':
        if request.GET.get('append') == '1' or request.GET.get('page'):
            return render(request, 'public_partials/photo_archive_batch.html', context)
        return render(request, 'public_partials/photo_archive_results.html', context)

    context['woreda_list'] = get_public_woredas()
    context['category'] = category
    context['category_names'] = PhotoCategory.objects.exclude(
        name='All Photographs',
    ).values_list('name', flat=True)
    return render(request, 'archive_by_photo.html', context)
    

def archive_photo_detail(request, pk):
    item = get_object_or_404(get_photo_archive_queryset(), pk=pk)
    if item.graphic:
        preview = static('img/graphic_img.png')
    else:
        preview = get_optimized_image_url(item.photo, 1200, 630, social_preview=True)
    return render(request, 'archive_photo_detail.html', {
        'item': item,
        'share_url': request.build_absolute_uri(reverse('archive-photo-detail', args=[item.pk])),
        'preview_url': request.build_absolute_uri(preview),
        'preview_is_jpeg': not item.graphic and preview != item.photo.url,
    })


def Search_archive_photo(request):
    querystring = urllib.parse.urlencode({'woreda': get_public_woreda(request)})
    return redirect(f"{reverse('archive-photo')}?{querystring}" if querystring else reverse('archive-photo'))


def Archive_video(request):
    video_archives = Video_archive.objects.select_related('woreda').only(
        'id', 'location', 'woreda__woreda_name', 'date_of_event', 'description', 'online_link', 'date_created'
    )
    page = paginate_request_queryset(request, video_archives, PUBLIC_ARCHIVE_PAGE_SIZE)

    context = {
        'page': page
    }

    return render(request, 'archive_by_video.html', context)

def Watch_video(request, id):
    video_queryset = Video_archive.objects.select_related('woreda').only(
        'id', 'location', 'woreda__woreda_name', 'date_of_event', 'description', 'online_link', 'date_created'
    )
    get_obj = get_object_or_404(video_queryset, id=id)
    random_video_archives = get_random_queryset(video_queryset, exclude_id=id, sample_size=10)

    context = {
        'current_video': get_obj,
        'random_video': random_video_archives
    }

    return render(request, 'watch_video.html', context)


def Send_us_information(request):
    if request.method == 'POST':
        form = CivilianPhotoForm(request.POST, request.FILES)
        if not form.is_valid():
            return JsonResponse({'success': False, 'message': form.errors['photo'][0]}, status=400)
        civilian_model = Civilian_victims()
        civilian_model.sender_fullname = request.POST.get('sender_fullname')
        civilian_model.sender_location = request.POST.get('sender_address')
        civilian_model.sender_email = request.POST.get('sender_email')
        civilian_model.sender_phone = request.POST.get('sender_phone')
        civilian_model.full_name = request.POST.get(
            'first_name') + ' ' + request.POST.get('middle_name') + ' ' + request.POST.get('last_name')
        civilian_model.gender = request.POST.get('gender')
        civilian_model.age = request.POST.get('age') or None
        civilian_model.picture = form.cleaned_data['photo'] or civilian_model.default_picture
        civilian_model.perpetrator = request.POST.get('perpetrator')
        woreda_obj = Tigray_woreda.objects.get(woreda_name=canonical_woreda_name(request.POST.get('woreda', '')))
        civilian_model.woreda = woreda_obj
        civilian_model.zone = woreda_obj.zone
        civilian_model.place_of_killing = request.POST.get('place')
        civilian_model.date_of_event = request.POST.get('date_of_event') or None
        civilian_model.remark = request.POST.get('remark')

        civilian_model.save()

        return JsonResponse({'success': True})

    return render(request, 'send_us_information.html', {
        'upload_form': CivilianPhotoForm(),
        'atrocity_choices': Civilian_victims.Perpetrator_Choices,
        'woreda_list': get_public_woredas(),
    })
    
def Send_archive(request):
    if request.method == 'POST':
        form = ArchiveSubmissionForm(request.POST, request.FILES)
        if not form.is_valid():
            return JsonResponse({'success': False, 'message': form.errors['photo'][0]}, status=400)
        archive_file = form.cleaned_data['photo']
        email_subject = request.POST['sender_email']
        email_body = '''
                <!DOCTYPE html
                PUBLIC "-//W3C//DTD XHTML 1.0 Transitional //EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
            <html xmlns="http://www.w3.org/1999/xhtml" xmlns:o="urn:schemas-microsoft-com:office:office"
                xmlns:v="urn:schemas-microsoft-com:vml" lang="en">
            
            <head>
                <link rel="stylesheet" type="text/css" hs-webfonts="true"
                    href="https://fonts.googleapis.com/css?family=Lato|Lato:i,b,bi">
                <title>Email template</title>
                <meta property="og:title" content="Email template">
            
                <meta http-equiv="Content-Type" content="text/html; charset=UTF-8">
            
                <meta http-equiv="X-UA-Compatible" content="IE=edge">
            
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
            
            
            </head>
            
            <body bgcolor="#F5F8FA"
                style="width: 100%; margin: auto 0; padding:0; font-family:Lato, sans-serif; font-size:18px; color:#33475B; word-break:break-word">
            
                <! View in Browser Link -->
            
                    <div id="email" style="margin: auto;
                    width: 600px;
                    background-color: white;">
                        <table align="right" role="presentation">
                            <tr>
                                <td style="vertical-align: top;">
                                    <a class="subtle-link" style="text-decoration: underline;
                    color: inherit;
                    font-weight: bold;
                    color: #253342; font-size: 9px; 
                    text-transform:uppercase; 
                    letter-spacing: 1px;
                    color: #CBD6E2;" href="#">View in Browser</a>
                                </td>
                            <tr>
                        </table>
            
            
                        <! Banner -->
                            <table role="presentation" width="100%">
                                <tr>
            
                                    <td bgcolor="black" align="center" style="color: white;vertical-align: top;">
            
                                        <h3><i>tigraygenocide.com</i> Archive Information </h3>
            
                                    </td>
                            </table>
            
                            <br><br>
            
                            <! First Row -->
            
                                <table role="presentation" border="0" cellpadding="0" cellspacing="10px"
                                    style="padding: 30px 30px 30px 60px;">
                                    <tr>
                                        <td style="vertical-align: top;">
                                            <ul>
                                                <li>
                                                    <p style="text-weight: normal; font-weight: 100;">Sender Fullname: <b
                                                            style="color: #73879C">{}</b></p>
                                                </li>
                                                <li>
                                                    <p style="text-weight: normal; font-weight: 100;">Sender Email: <b
                                                            style="color: #73879C">{}</b></p>
                                                </li>
                                                <li>
                                                    <p style="text-weight: normal; font-weight: 100;">Sender Address: <b
                                                            style="color: #73879C">{}</b></p>
                                                </li>
                                                <li>
                                                    <p style="text-weight: normal; font-weight: 100;">Sender Phone: <b
                                                            style="color: #73879C">{}</b></p>
                                                </li>
                                                <li>
                                                    <p style="text-weight: normal; font-weight: 100;">Location: <b
                                                            style="color: #73879C">{}</b></p>
                                                </li>
                                                <li>
                                                    <p style="text-weight: normal; font-weight: 100;">Woreda: <b
                                                            style="color: #73879C">{}</b></p>
                                                </li>
                                                <li>
                                                    <p style="text-weight: normal; font-weight: 100;">Date of event:: <b
                                                            style="color: #73879C">{}</b></p>
                                                </li>
                                                <li>
                                                    <p style="text-weight: normal; font-weight: 100;">Description:: <b
                                                            style="color: #73879C">{}</b></p>
                                                </li>
            
                                            </ul>
                                        </td>
                                    </tr>
                                </table>
            
                    </div>
            </body>
            
            </html>
            '''.format(request.POST.get('sender_fullname'), request.POST.get('sender_email'), request.POST.get('sender_address'), request.POST['sender_phone'], request.POST['location'], canonical_woreda_name(request.POST['woreda']), request.POST['date_of_event'], request.POST['description'])
    
        email_from = request.POST['sender_email']
        email_to = [settings.EMAIL_HOST_USER]

        msg = EmailMessage(email_subject, email_body, email_from, email_to)
        msg.attach(archive_file.name, archive_file.read(), archive_file.content_type)
        msg.content_subtype = "html"  # Set the content type to HTML
        # Send the email
        msg.send()
        
        return JsonResponse({'success': True})
    
    return render(request, 'send-archive.html', {
        'upload_form': ArchiveSubmissionForm(),
        'woreda_list': get_public_woredas(),
    })

def About_us(request):

    return render(request, 'about_us.html')

def Contact_us(request):
    
    if request.method == 'POST':
        email_subject = request.POST['sender_subject']
        email_body = request.POST['sender_message']
        email_from = request.POST['sender_email']
        email_to = [settings.EMAIL_HOST_USER]

        msg = EmailMessage(email_subject, email_body, email_from, email_to)
        msg.content_subtype = "html"  # Set the content type to HTML

        # Send the email
        msg.send()
        
        return JsonResponse({'success': True})

    return render(request, 'contact-us.html')


""" 
Adminstrator Page View Methods
"""


@never_cache
def _render_admin_login(request, form, *, csrf_cookie_missing=False):
    return render(
        request,
        'admin_templates/account_templates/login.html',
        {'captcha_form': form, 'csrf_cookie_missing': csrf_cookie_missing},
        status=403 if csrf_cookie_missing else 200,
    )


def admin_login_csrf_failure(request, reason=''):
    if (
        reason == REASON_NO_CSRF_COOKIE
        and request.method == 'POST'
        and request.resolver_match
        and request.resolver_match.url_name == 'admin-login'
    ):
        return _render_admin_login(request, LoginCaptchaForm(), csrf_cookie_missing=True)

    return csrf_failure(request, reason=reason)


def Admin_login(request):
    if request.user.is_authenticated:
        return redirect('admin-dashboard')

    if request.method == 'POST':
        form = LoginCaptchaForm(request.POST)

        # Reject automated traffic before invoking Django's deliberately
        # expensive password hasher.
        if form.is_valid():
            username = request.POST.get('login_username')
            password = request.POST.get('login_password')
            user_auth = authenticate(username=username, password=password)

            if user_auth is not None:
                login(request, user_auth)
                return redirect('admin-dashboard')

            messages.error(request, 'Incorrect login credenials')
            return redirect('admin-login')
    else:
        form = LoginCaptchaForm()

    return _render_admin_login(request, form)

def Admin_logout(request):

    logout(request)

    return redirect('admin-login')


@login_required(redirect_field_name='authentication_required')
def admin_dashboard(request):
    administrator = Administrator.objects.get(user=request.user)
    request.user._state.fields_cache["administrator"] = administrator
    context = {
        **get_admin_dashboard_summary(),
        "Administrator": administrator,
    }
    return render(request, 'admin_templates/index.html', context)

@login_required(redirect_field_name='authentication_required')
def add_civilian_victim(request):
    success_message = ""
    photo_form = CivilianPhotoForm(request.POST, request.FILES) if request.method == 'POST' else CivilianPhotoForm()

    if request.method == 'POST' and photo_form.is_valid():
        civilian_model = Civilian_victims()
        civilian_model.author_id = request.user.pk
        civilian_model.full_name = request.POST.get('fullname')
        civilian_model.gender = request.POST.get('gender')
        civilian_model.age = request.POST.get('age') or None
        civilian_model.picture = photo_form.cleaned_data['photo'] or civilian_model.default_picture
        civilian_model.perpetrator = request.POST.get('perpetrator')
        woreda_obj = Tigray_woreda.objects.only(
            'woreda_name',
            'zone',
        ).get(woreda_name=canonical_woreda_name(request.POST.get('woreda', '')))
        civilian_model.woreda = woreda_obj
        civilian_model.zone = woreda_obj.zone
        civilian_model.place_of_killing = request.POST.get('place')
        civilian_model.date_of_event = request.POST.get('date_of_event') or None
        civilian_model.source = request.POST.get('source')
        civilian_model.source_link = request.POST.get('source_link')
        civilian_model.remark = request.POST.get('remark')

        civilian_model.approval = request.user.is_superuser
        civilian_model.save()

        if request.user.is_superuser:
            success_message = 'New civilian victim data added successfully.'
        else:
            success_message = (
                'New civilian victim data added successfully and is pending '
                'approval.'
            )

        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse(
                {
                    'message': 'Success!',
                    'success_message': success_message,
                },
                status=200,
            )
    elif request.method == 'POST' and _is_ajax_request(request):
        return JsonResponse({'success': False, 'message': photo_form.errors['photo'][0]}, status=400)

    administrator = Administrator.objects.get(user=request.user)
    request.user._state.fields_cache["administrator"] = administrator
    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
        'atrocity_choices': Civilian_victims.Perpetrator_Choices,
        'woreda_list': get_admin_civilian_woreda_names(),
        'success_message': success_message,
        'photo_form': photo_form,
    }

    return render(request, 'admin_templates/civilian_victim/add_civilian_victim.html', context)

@login_required(redirect_field_name='authentication_required')
def civilian_data_management(request):
    administrator = Administrator.objects.get(user=request.user)
    request.user._state.fields_cache["administrator"] = administrator
    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
    }

    return render(request, 'admin_templates/civilian_victim/civilian_data_management.html', context)


@login_required(redirect_field_name='authentication_required')
@require_GET
def civilian_data_management_data(request):
    administrator = Administrator.objects.get(user=request.user)
    request.user._state.fields_cache["administrator"] = administrator
    if not (request.user.is_superuser or administrator.civilian_role):
        return JsonResponse(
            {"detail": "You do not have permission to access this data."},
            status=403,
        )
    return JsonResponse(build_civilian_management_payload(request))


@login_required(redirect_field_name='authentication_required')
@require_GET
def civilian_data_management_export(request, export_format):
    if not request.user.is_superuser:
        return JsonResponse(
            {"detail": "Only superusers can export civilian victim data."},
            status=403,
        )
    if export_format not in SUPPORTED_EXPORT_FORMATS:
        raise Http404("Unsupported civilian export format.")
    return build_civilian_export_response(
        export_format,
        request.user,
        request.GET,
    )


@login_required(redirect_field_name='authentication_required')
@require_GET
def civilian_data_management_export_data(request):
    if not request.user.is_superuser:
        return JsonResponse(
            {"detail": "Only superusers can export civilian victim data."},
            status=403,
        )
    return JsonResponse(
        build_civilian_export_payload(request.user, request.GET)
    )


class Update_Civilian_Victim(
    LoginRequiredMixin,
    UserPassesTestMixin,
    SuccessMessageMixin,
    UpdateView,
):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/civilian_victim/update_civilian_victim.html'
    model = Civilian_victims
    form_class = Civilian_Victim_Form
    success_message = 'Civilian victim informatiom updated successfully'

    def test_func(self):
        return can_edit_civilian_victims(self.request.user)

    def get_queryset(self):
        return super().get_queryset().select_related('woreda')

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # Approval is intentionally not editable from this update endpoint.
        form.fields.pop('approval', None)
        return form

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['Administrator'] = getattr(self.request.user, 'administrator', None)
        context['pending_count'] = get_admin_pending_count()
        return context

    def get_success_url(self):

        return reverse('civilian-data-management')


def _admin_delete_response(request, message, management_route, *, can_return_to_pending=False):
    payload = {'message': message}
    return_to = request.POST.get('return_to_management')
    if return_to == '1' or (return_to == 'pending' and can_return_to_pending):
        destination = 'pending-posts-management' if return_to == 'pending' else management_route
        messages.success(request, message)
        payload['redirect_url'] = reverse(destination)
    return JsonResponse(payload)


@login_required(redirect_field_name='authentication_required')
@require_POST
def delete_civilian_victim_item(request, pk):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'Only superusers can delete civilian victim data.'},
            status=403,
        )

    civilian_victim = get_object_or_404(Civilian_victims, id=pk)
    victim_name = civilian_victim.full_name
    civilian_victim.delete()

    return _admin_delete_response(
        request,
        f'{victim_name} was deleted successfully.',
        'civilian-data-management',
        can_return_to_pending=True,
    )

@login_required(redirect_field_name='authentication_required')
def Add_unverified_civilian(request):
    success_message = ''

    if request.method == 'POST':
        unverified_model = Unverified_civilian()
        unverified_model.location = request.POST.get('location')
        unverified_model.number_of_civilian = request.POST.get('number_of_civilian')
        unverified_model.perpetrator = request.POST.get('perpetrator')
        woreda_obj = Tigray_woreda.objects.only(
            'woreda_name',
            'zone',
        ).get(woreda_name=canonical_woreda_name(request.POST.get('woreda', '')))
        unverified_model.woreda = woreda_obj
        unverified_model.zone = woreda_obj.zone
        unverified_model.source = request.POST.get('source')
        unverified_model.source_link = request.POST.get('source_link')
        unverified_model.remark = request.POST.get('remark')

        unverified_model.save()

        # Add success message to context
        success_message = 'New unidentified civilian victims data added successfully.'

        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            # If the request is AJAX, return JSON response with success message
            return JsonResponse({'message': 'Success!', 'success_message': success_message}, status=200)

    administrator = Administrator.objects.get(user=request.user)
    request.user._state.fields_cache["administrator"] = administrator
    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
        'atrocity_choices': Unverified_civilian.Perpetrator_Choices,
        'woreda_list': get_admin_civilian_woreda_names(),
    }

    return render(request, 'admin_templates/civilian_victim/unverified_add_data.html', context)
    
@login_required(redirect_field_name='authentication_required')
def Unverified_civilian_data_management(request):
    administrator = Administrator.objects.get(user=request.user)
    request.user._state.fields_cache["administrator"] = administrator

    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
    }

    return render(request, 'admin_templates/civilian_victim/unverified_civilian_data_management.html', context)


@login_required(redirect_field_name='authentication_required')
@require_GET
def unverified_civilian_data_management_data(request):
    if not request.user.is_superuser:
        return JsonResponse(
            {"detail": "Only superusers can access this data."},
            status=403,
        )
    return JsonResponse(build_unverified_management_payload(request))


@login_required(redirect_field_name='authentication_required')
@require_GET
def unverified_civilian_data_management_export_data(request):
    if not request.user.is_superuser:
        return JsonResponse(
            {"detail": "Only superusers can export this data."},
            status=403,
        )
    return JsonResponse(build_unverified_export_payload(request.GET))


class Update_unverified_Civilian_Victim(
    LoginRequiredMixin,
    UserPassesTestMixin,
    SuccessMessageMixin,
    UpdateView,
):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/civilian_victim/unverified_update_civilian_victim.html'
    model = Unverified_civilian
    form_class = Unverified_civilian_form
    success_message = 'Civilian victim informatiom updated successfully'

    def test_func(self):
        self.administrator = Administrator.objects.filter(
            user=self.request.user,
        ).first()
        if self.administrator is not None:
            self.request.user._state.fields_cache[
                'administrator'
            ] = self.administrator
        return (
            self.request.user.is_superuser
            and self.administrator is not None
        )

    def get_queryset(self):
        return super().get_queryset().select_related('woreda')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['Administrator'] = self.administrator
        context['pending_count'] = get_admin_pending_count()
        return context

    def get_success_url(self):

        return reverse('unverified-civilian-data-management')

@login_required(redirect_field_name='authentication_required')
@require_POST
def delete_unverified_civilian_victim(request, pk):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'Only superusers can delete unverified civilian data.'},
            status=403,
        )

    unverified_civilian_victim = get_object_or_404(Unverified_civilian, id=pk)
    victim_location = unverified_civilian_victim.location
    unverified_civilian_victim.delete()

    return _admin_delete_response(
        request,
        f'Unverified civilian data for {victim_location} was deleted successfully.',
        'unverified-civilian-data-management',
    )


@login_required(redirect_field_name='authentication_required')
def Write_article(request):
    return _save_analysis_article(request, draft=False)



@login_required(redirect_field_name='authentication_required')
def Draft_article(request):
    return _save_analysis_article(request, draft=True)


def _is_ajax_request(request):
    return request.headers.get('x-requested-with') == 'XMLHttpRequest'


def _analysis_article_context(request, form):
    administrator = Administrator.objects.get(user=request.user)
    # The base template also accesses request.user.administrator. Reuse the
    # instance already fetched for the role checks instead of querying twice.
    request.user._state.fields_cache['administrator'] = administrator
    return {
        'pending_count': get_admin_pending_count(),
        'analysis_form': form,
        'Administrator': administrator,
    }


def _analysis_article_error_message(form):
    errors = []
    for field_name, field_errors in form.errors.items():
        label = form.fields[field_name].label if field_name in form.fields else field_name
        errors.extend(f'{label}: {error}' for error in field_errors)
    return '. '.join(errors) if errors else 'Please correct the highlighted fields.'


def _save_analysis_article(request, draft):
    form = AnalysisArticleForm(
        request.POST or None,
        request.FILES or None,
    )

    if request.method == 'POST':
        if form.is_valid():
            article = form.save(commit=False)
            article.author = request.user
            article.approval = request.user.is_superuser
            article.draft = draft
            article.save()

            if draft:
                success_message = 'New analysis article saved to draft...'
            elif request.user.is_superuser:
                success_message = 'New analysis article shared successfully...'
            else:
                success_message = (
                    'New analysis article shared successfully and is pending '
                    'for an approval ...'
                )

            if _is_ajax_request(request):
                return JsonResponse({
                    'success': True,
                    'message': success_message,
                    'article_id': str(article.pk),
                })

            messages.success(request, success_message)
            return redirect('write-article')

        if _is_ajax_request(request):
            return JsonResponse({
                'success': False,
                'message': _analysis_article_error_message(form),
                'errors': form.errors.get_json_data(),
            }, status=400)

    return render(
        request,
        'admin_templates/analysis_article/write_article.html',
        _analysis_article_context(request, form),
    )


@login_required(redirect_field_name='authentication_required')
def Analysis_articles_management(request):
    administrator = Administrator.objects.get(user=request.user)
    request.user._state.fields_cache['administrator'] = administrator

    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
    }

    return render(request, 'admin_templates/analysis_article/article_data_management.html', context)


@login_required(redirect_field_name='authentication_required')
@require_GET
def analysis_article_management_data(request):
    if (
        not request.user.is_superuser
        and not Administrator.objects.filter(
            user=request.user,
            analysis_role=True,
        ).exists()
    ):
        return JsonResponse(
            {"detail": "You do not have permission to manage articles."},
            status=403,
        )

    return JsonResponse(build_article_management_payload(request))



@login_required(redirect_field_name='authentication_required')
def Draft_articles_management(request):
    return redirect('analysis-article-management')


class Update_Article_Analysis(
    LoginRequiredMixin,
    UserPassesTestMixin,
    SuccessMessageMixin,
    UpdateView,
):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/analysis_article/update_analysis_article.html'
    model = Analysis_articles
    form_class = AnalysisArticleForm
    success_message = 'Analysis Article updated successfully'

    def test_func(self):
        self.administrator = Administrator.objects.filter(
            user=self.request.user,
        ).first()
        if self.administrator is not None:
            self.request.user._state.fields_cache[
                'administrator'
            ] = self.administrator
        return self.request.user.is_superuser or bool(
            self.administrator and self.administrator.analysis_role
        )

    def get_queryset(self):
        queryset = super().get_queryset().select_related('author')
        if self.request.user.is_superuser:
            return queryset
        return queryset.filter(author=self.request.user)

    def get_object(self, queryset=None):
        article = super().get_object(queryset)
        self.original_draft_state = article.draft
        return article

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        # Status is controlled only by the action buttons below, never by
        # client-supplied approval or draft fields.
        form.fields.pop('approval', None)
        form.fields.pop('draft', None)
        return form

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['Administrator'] = self.administrator
        context['pending_count'] = get_admin_pending_count()
        return context

    def get_success_url(self):
        return reverse('analysis-article-management')

    def form_valid(self, form):
        if 'save_draft' in self.request.POST:
            form.instance.draft = True
            self.success_message = 'Analysis Article saved to draft successfully'
        elif 'publish' in self.request.POST and self.original_draft_state:
            form.instance.draft = False
            if self.request.user.is_superuser:
                form.instance.approval = True
                self.success_message = 'Analysis Article published successfully'
            else:
                self.success_message = (
                    'Analysis Article submitted for approval successfully'
                )
        else:
            form.instance.draft = self.original_draft_state
        return super().form_valid(form)


@login_required(redirect_field_name='authentication_required')
@require_POST
def delete_analysis_article(request, pk):
    if (
        not request.user.is_superuser
        and not Administrator.objects.filter(
            user=request.user,
            analysis_role=True,
        ).exists()
    ):
        return JsonResponse(
            {'detail': 'You do not have permission to delete articles.'},
            status=403,
        )

    article = get_object_or_404(Analysis_articles, id=pk)
    if (
        not request.user.is_superuser
        and (article.author_id != request.user.id or not article.draft)
    ):
        return JsonResponse(
            {'detail': 'Analysts can delete only their own draft articles.'},
            status=403,
        )

    article_title = article.title
    article.delete()

    return _admin_delete_response(
        request,
        f'{article_title} was deleted successfully.',
        'analysis-article-management',
        can_return_to_pending=True,
    )

@login_required(redirect_field_name='authentication_required')
def Add_webinar_discussion(request):
    template_name = 'admin_templates/analysis_article/add_webinar_discussion.html'

    if not request.user.is_superuser:
        return render(request, template_name, status=403)

    if request.method == 'POST':
        form = Webinar_discussion_Form(request.POST, request.FILES)

        if form.is_valid():
            webinar = form.save(commit=False)
            webinar.author = request.user
            webinar.save()

            messages.success(
                request, 'New webinar discussion shared successfully...')

            return redirect('add-webinar-discussion')
    else:
        form = Webinar_discussion_Form()

    context = {
        'pending_count': get_admin_pending_count(),
        'webinar_form': form,
    }

    return render(request, template_name, context)

@login_required(redirect_field_name='authentication_required')
def Webinar_discussion_management(request):
    template_name = 'admin_templates/analysis_article/webinar_data_management.html'

    if not request.user.is_superuser:
        return render(request, template_name, status=403)

    administrator = Administrator.objects.filter(
        user=request.user,
    ).first()
    if administrator is not None:
        request.user._state.fields_cache['administrator'] = administrator

    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
    }

    return render(request, template_name, context)


@login_required(redirect_field_name='authentication_required')
@require_GET
def webinar_discussion_management_data(request):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'You do not have permission to manage panel discussions.'},
            status=403,
        )

    return JsonResponse(build_webinar_management_payload(request))


class Update_webinar_discussion(
    LoginRequiredMixin,
    UserPassesTestMixin,
    SuccessMessageMixin,
    UpdateView,
):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/analysis_article/update_webinar_discussion.html'
    model = Webinar
    form_class = Webinar_discussion_Form
    success_message = 'Panel discussion updated successfully'

    def test_func(self):
        return self.request.user.is_superuser

    def get_queryset(self):
        return super().get_queryset().only(
            'id',
            'webinar_title',
            'webinar_content',
            'webinar_video_url',
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        administrator = Administrator.objects.filter(
            user=self.request.user,
        ).first()
        if administrator is not None:
            self.request.user._state.fields_cache[
                'administrator'
            ] = administrator
        context['Administrator'] = administrator
        context['pending_count'] = get_admin_pending_count()
        return context

    def get_success_url(self):
        return reverse('webinar-discussion-management')


@login_required(redirect_field_name='authentication_required')
@require_POST
def delete_webinar_discussion(request, pk):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'You do not have permission to delete panel discussions.'},
            status=403,
        )

    webinar = get_object_or_404(
        Webinar.objects.only('id', 'webinar_title'),
        id=pk,
    )
    webinar_title = webinar.webinar_title
    webinar.delete()

    return _admin_delete_response(
        request, f'{webinar_title} was deleted successfully.', 'webinar-discussion-management',
    )

@login_required(redirect_field_name='authentication_required')
def Archive_create_photo(request):
    template_name = 'admin_templates/archive_templates/add_photo_archive.html'

    if not request.user.is_superuser:
        return render(request, template_name, status=403)

    if request.method == 'POST':
        photo_archive_form = Photo_Archive_Form(request.POST, request.FILES)
        if photo_archive_form.is_valid():
            archive_model = photo_archive_form.save(commit=False)
            archive_model.author = request.user
            if photo_archive_form.cleaned_data['categories']:
                with transaction.atomic():
                    archive_model.save()
                    photo_archive_form.save_m2m()
            else:
                archive_model.save()
            messages.success(
                request, 'New photo archive shared successfully...')
            return redirect('add-photo-archive')
    else:
        photo_archive_form = Photo_Archive_Form()

    administrator = Administrator.objects.filter(user=request.user).first()
    if administrator is not None:
        request.user._state.fields_cache['administrator'] = administrator

    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
        'woreda_list': get_admin_civilian_woreda_names(),
        'photo_archive_form': photo_archive_form,
    }

    return render(request, template_name, context)

@login_required(redirect_field_name='authentication_required')
def Archive_manage_photo(request):
    template_name = 'admin_templates/archive_templates/photo_archive_management.html'

    if not request.user.is_superuser:
        return render(request, template_name, status=403)

    administrator = Administrator.objects.filter(
        user=request.user,
    ).first()
    if administrator is not None:
        request.user._state.fields_cache['administrator'] = administrator

    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
    }

    return render(request, template_name, context)


@login_required(redirect_field_name='authentication_required')
@require_GET
def photo_archive_management_data(request):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'You do not have permission to manage photo archives.'},
            status=403,
        )

    return JsonResponse(build_photo_archive_management_payload(request))


class Update_photo_archive(
    LoginRequiredMixin,
    UserPassesTestMixin,
    SuccessMessageMixin,
    UpdateView,
):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/archive_templates/update_photo_archive.html'
    model = Photo_archive
    form_class = Photo_Archive_Form
    success_message = 'Photo Archive updated successfully'

    @transaction.atomic
    def form_valid(self, form):
        return super().form_valid(form)

    def test_func(self):
        return self.request.user.is_superuser

    def get_queryset(self):
        return super().get_queryset().only(
            'id',
            'location',
            'woreda',
            'date_of_event',
            'description',
            'photo',
            'graphic',
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        administrator = Administrator.objects.filter(
            user=self.request.user,
        ).first()
        if administrator is not None:
            self.request.user._state.fields_cache[
                'administrator'
            ] = administrator
        context['Administrator'] = administrator
        context['pending_count'] = get_admin_pending_count()
        context['woreda_list'] = get_admin_civilian_woreda_names()
        return context

    def get_success_url(self):
        return reverse('manage-photo-archive')


@login_required(redirect_field_name='authentication_required')
@require_POST
def delete_photo_archive(request, pk):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'You do not have permission to delete photo archives.'},
            status=403,
        )

    photo_archive = get_object_or_404(
        Photo_archive.objects.only('id', 'location'),
        id=pk,
    )
    archive_label = photo_archive.location or 'Photo archive'
    photo_archive.delete()

    return _admin_delete_response(
        request, f'{archive_label} was deleted successfully.', 'manage-photo-archive',
    )

@login_required(redirect_field_name='authentication_required')
def Archive_create_video(request):
    template_name = 'admin_templates/archive_templates/add_video_archive.html'

    if not request.user.is_superuser:
        return render(request, template_name, status=403)

    if request.method == 'POST':
        video_archive_form = Video_Archive_Form(request.POST)
        if video_archive_form.is_valid():
            archive_model = video_archive_form.save(commit=False)
            archive_model.author = request.user
            archive_model.save()
            messages.success(
                request, 'New Video archive shared successfully...')
            return redirect('add-video-archive')
    else:
        video_archive_form = Video_Archive_Form()

    administrator = Administrator.objects.filter(user=request.user).first()
    if administrator is not None:
        request.user._state.fields_cache['administrator'] = administrator

    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
        'woreda_list': get_admin_civilian_woreda_names(),
        'video_archive_form': video_archive_form,
    }

    return render(request, template_name, context)


@login_required(redirect_field_name='authentication_required')
def Archive_manage_video(request):
    template_name = 'admin_templates/archive_templates/video_archive_management.html'

    if not request.user.is_superuser:
        return render(request, template_name, status=403)

    administrator = Administrator.objects.filter(
        user=request.user,
    ).first()
    if administrator is not None:
        request.user._state.fields_cache['administrator'] = administrator

    context = {
        'pending_count': get_admin_pending_count(),
        'Administrator': administrator,
    }

    return render(request, template_name, context)


@login_required(redirect_field_name='authentication_required')
@require_GET
def video_archive_management_data(request):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'You do not have permission to manage video archives.'},
            status=403,
        )

    return JsonResponse(build_video_archive_management_payload(request))


class Update_video_archive(
    LoginRequiredMixin,
    UserPassesTestMixin,
    SuccessMessageMixin,
    UpdateView,
):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/archive_templates/update_video_archive.html'
    model = Video_archive
    form_class = Video_Archive_Form
    success_message = 'Video archive updated successfully'

    def test_func(self):
        return self.request.user.is_superuser

    def get_queryset(self):
        return super().get_queryset().only(
            'id',
            'location',
            'woreda',
            'date_of_event',
            'description',
            'online_link',
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        administrator = Administrator.objects.filter(
            user=self.request.user,
        ).first()
        if administrator is not None:
            self.request.user._state.fields_cache[
                'administrator'
            ] = administrator
        context['Administrator'] = administrator
        context['pending_count'] = get_admin_pending_count()
        context['woreda_list'] = get_admin_civilian_woreda_names()
        return context

    def get_success_url(self):
        return reverse('manage-video-archive')


@login_required(redirect_field_name='authentication_required')
@require_POST
def delete_video_archive(request, pk):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'You do not have permission to delete video archives.'},
            status=403,
        )

    video_archive = get_object_or_404(
        Video_archive.objects.only('id', 'location'),
        id=pk,
    )
    archive_label = video_archive.location or 'Video archive'
    video_archive.delete()

    return _admin_delete_response(
        request, f'{archive_label} was deleted successfully.', 'manage-video-archive',
    )

@login_required(redirect_field_name='authentication_required')
def Create_admin_account(request):

    # get available pending posts
    pending_count = Civilian_victims.objects.filter(approval = False).count() + Analysis_articles.objects.filter(approval=False, draft=False).count()

    # generate random password for administrator
    ascii_alphabets = string.printable[:67]

    context = {
        'pending_count': pending_count,
        'Administrator': Administrator.objects.get(user=request.user)
    }

    administrator_model = Administrator()

    if request.method == 'POST':

        check_username = User.objects.filter(
            username=request.POST.get('admin_username'))

        if not check_username:

            
            random_andom_password = ''
            for i in range(0, 8):
                random_andom_password += random.choice(ascii_alphabets)

            first_name = request.POST.get('admin_first_name')
            last_name = request.POST.get('admin_last_name')
            email = request.POST.get('admin_email')
            username = request.POST.get('admin_username')
            password = make_password(random_andom_password)

            if request.POST.get('super_admin'):
                is_superuser = True
            else:
                is_superuser = False

            email_subject = "Your System Administration Account Created Successfully"
            email_body = '''
                <!DOCTYPE html
    PUBLIC "-//W3C//DTD XHTML 1.0 Transitional //EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:o="urn:schemas-microsoft-com:office:office"
    xmlns:v="urn:schemas-microsoft-com:vml" lang="en">

<head>
    <link rel="stylesheet" type="text/css" hs-webfonts="true"
        href="https://fonts.googleapis.com/css?family=Lato|Lato:i,b,bi">
    <title>Email template</title>
    <meta property="og:title" content="Email template">

    <meta http-equiv="Content-Type" content="text/html; charset=UTF-8">

    <meta http-equiv="X-UA-Compatible" content="IE=edge">

    <meta name="viewport" content="width=device-width, initial-scale=1.0">


</head>

<body bgcolor="#F5F8FA"
    style="width: 100%; margin: auto 0; padding:0; font-family:Lato, sans-serif; font-size:18px; color:#33475B; word-break:break-word">

    <! View in Browser Link -->

        <div id="email" style="margin: auto;
        width: 600px;
        background-color: white;">
            <table align="right" role="presentation">
                <tr>
                    <td style="vertical-align: top;">
                        <a class="subtle-link" style="text-decoration: underline;
        color: inherit;
        font-weight: bold;
        color: #253342; font-size: 9px; 
        text-transform:uppercase; 
        letter-spacing: 1px;
        color: #CBD6E2;" href="#">View in Browser</a>
                    </td>
                <tr>
            </table>


            <! Banner -->
                <table role="presentation" width="100%">
                    <tr>

                        <td bgcolor="black" align="center" style="color: white;vertical-align: top;">

                            <h3><i>System Admin Account </h3>

                        </td>
                </table>




                <! First Row -->

                    <table role="presentation" border="0" cellpadding="0" cellspacing="10px"
                        style="padding: 30px 30px 30px 60px;">
                        <tr>
                            <td style="vertical-align: top;">
                                <p style="font-weight: 100;">
                                    Your system administration account has been created successfully.
                                </p>
                                <ul>
                                    <li>
                                        <p style="text-weight: normal; font-weight: 100;">🔐 Username: <b
                                                style="color: blue">{}</b></p>
                                    </li>
                                    <li>
                                        <p style="text-weight: normal; font-weight: 100;">🔐 Password: <b
                                                style="color: blue">{}</b></p>
                                    </li>

                                </ul>
                                <p>👉 You can change your username and password once you log in with this one.</p>
                                <br>
                                <div style="text-align: center">
                                    <a href="{}">
                                        <button style="font: inherit;
        background-color: #FF7A59;
        border: none;
        padding: 10px;
        text-transform: uppercase;
        letter-spacing: 2px;
        font-weight: 900; 
        color: white;
        border-radius: 5px; 
        box-shadow: 3px 3px #d94c53;">
                                        Sign in to your account.
                                    </button>
                                    </a>
                                </div>
                            </td>
                        </tr>
                    </table>

                    <! Banner Row -->
                        <table role="presentation" bgcolor="#EAF0F6" width="100%" style="margin-top: 50px;">
                            <tr>
                                <td align="center" style="padding: 30px 30px;">

                                    <h2 style="font-size: 28px;
        font-weight: 900; "> Tigray Genocide </h2>
                                    <p style="font-weight: 100; text-decoration: none">
                                        www.tigraygenocide.com

                                    </p>
                                </td>
                            </tr>
                        </table>

        </div>
</body>

</html>
            '''.format(username, random_andom_password, request.build_absolute_uri(reverse('admin-login')))
            
            email_from = settings.EMAIL_HOST_USER
            email_to = [email]

            msg = EmailMessage(email_subject, email_body, email_from, email_to)
            msg.content_subtype = "html"  # Set the content type to HTML

            # Send the email
            msg.send()

            admin = User.objects.create(first_name=first_name, last_name=last_name,
                                        email=email, username=username, password=password, is_staff=is_superuser, is_superuser=is_superuser)

            admin.save()

            get_admin_obj = User.objects.get(username=username)

            # send account email to the user
            # get_admin_obj.email_user(
            #         'Your System Administration Account Created Successfully',
            #         f'<h5>Username: <span style="colore:red">{username}</span></h5><p>This is a paragraph.</p>',
            #         'eminemmerne@gmail.com'
            #     )
                
            # save admin permission

            administrator_model.user = get_admin_obj

            if request.POST.get('civilian_victim_role'):
                administrator_model.civilian_role = True
            if request.POST.get('analysis_article_role'):
                administrator_model.analysis_role = True

            administrator_model.save()

            messages.success(
                request, 'New admin account created successfully...')

        else:

            messages.error(
                request, 'Username available...')

        return render(request, 'admin_templates/account_templates/create_account.html', context)

    else:

        return render(request, 'admin_templates/account_templates/create_account.html', context)


@login_required(redirect_field_name='authentication_required')
def Manage_admin_account(request):

    pending_count = Civilian_victims.objects.filter(approval = False).count() + Analysis_articles.objects.filter(approval=False, draft=False).count()

    context = {
        'pending_count': pending_count,
        'is_notsuperuser': User.objects.filter(is_superuser=False, is_active=True)
    }

    return render(request, 'admin_templates/account_templates/account_management.html', context)

class Update_admin_permissions(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/account_templates/update_admin_permission.html'
    model = Administrator
    form_class = Administrator_form
    success_message = 'Account permission successfully changed'

    def get_object(self, *args, **kwargs):
        get_id = self.kwargs.get('admin_id')
        return get_object_or_404(Administrator, user=User.objects.get(id = get_id))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['Administrator'] = Administrator.objects.get(
            user=self.request.user)
        context['pending_count'] = Civilian_victims.objects.filter(approval = False).count() + Analysis_articles.objects.filter(approval=False, draft=False).count()
        return context

    def get_success_url(self):

        return reverse('manage-admin-account')
        
@login_required(redirect_field_name='authentication_required')
def Deactivate_admin_account(request, admin_id):
    if not request.user.is_superuser:
        return JsonResponse(
            {'detail': 'Only superusers can deactivate administrator accounts.'},
            status=403,
        )

    account = get_object_or_404(User, id=admin_id, is_superuser=False, is_active=True)

    if request.method == 'POST':
        account.is_active = False
        account.save(update_fields=['is_active'])

        message = 'Admin account deactivated successfully.'
        if _is_ajax_request(request) and request.POST.get('return_to_management') == '1':
            return _admin_delete_response(request, message, 'manage-admin-account')
        messages.success(request, message)
        return redirect('manage-admin-account')

    return render(
        request,
        'admin_templates/account_templates/deactivate_admin_account.html',
        {'pending_count': get_admin_pending_count()},
    )

        
@login_required(redirect_field_name='authentication_required')
def Pending_posts_management(request):

    pending_count = Civilian_victims.objects.filter(approval = False).count() + Analysis_articles.objects.filter(approval=False, draft=False).count()

    pending_civilian_victims = Civilian_victims.objects.filter(approval=False)
    pending_analysis_articles = Analysis_articles.objects.filter(
        approval=False, draft=False)

    context = {
        'pending_count': pending_count,
        'pending_civilian_victims': pending_civilian_victims,
        'pending_analysis_articles': pending_analysis_articles
    }

    return render(request, 'admin_templates/pending_templates/pending.html', context)


class Approve_Civilian_Victim(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/pending_templates/approve_civilian_victim.html'
    model = Civilian_victims
    form_class = Approve_Civilian_Victim_Form
    success_message = 'Civilian victim informatiom approved successfully'

    def get_object(self, *args, **kwargs):
        id_ = self.kwargs.get('pk')
        return get_object_or_404(Civilian_victims, id=id_, approval=False)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['Administrator'] = Administrator.objects.get(
            user=self.request.user)
        context['pending_count'] = Civilian_victims.objects.filter(approval = False).count() + Analysis_articles.objects.filter(approval=False, draft=False).count()
        return context

    def get_success_url(self):

        return reverse('pending-posts-management')


class Approve_Article_Analysis(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    redirect_field_name = 'authentication_required'
    template_name = 'admin_templates/pending_templates/approve_analysis_articles.html'
    model = Analysis_articles
    form_class = Approve_Analysis_Form
    success_message = 'Analysis article approved successfully'

    def get_object(self, *args, **kwargs):
        id_ = self.kwargs.get('pk')
        return get_object_or_404(Analysis_articles, id=id_, approval=False)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['Administrator'] = Administrator.objects.get(
            user=self.request.user)
        context['pending_count'] = Civilian_victims.objects.filter(approval = False).count() + Analysis_articles.objects.filter(approval=False, draft=False).count()
        return context

    def get_success_url(self):

        return reverse('pending-posts-management')


@login_required(redirect_field_name='authentication_required')
def Account_settings(request):

    pending_count = Civilian_victims.objects.filter(approval = False).count() + Analysis_articles.objects.filter(approval=False, draft=False).count()

    current_user = User.objects.get(username = request.user.username)

    context = {
        'profile_form': ProfilePictureForm(),
        'pending_count': pending_count,
        'Administrator': Administrator.objects.get(user=request.user),
        'webinar_password': Webmail_password_manager.objects.all().count()
    }

    if request.method == 'POST':
        current_user.first_name = request.POST['new_first_name']
        current_user.last_name = request.POST['new_last_name']
        current_user.username = request.POST['new_username']
        current_user.save()
        messages.success(request, 'Account Updated Successfully')

        return redirect('account-settings')

    return render(request, 'admin_templates/admin_settings/settings.html', context)


@login_required(redirect_field_name='authentication_required')
def Password_settings(request):

    pending_count = Civilian_victims.objects.filter(approval = False).count() + Analysis_articles.objects.filter(approval=False, draft=False).count()

    current_user = User.objects.get(username = request.user.username)

    context = {
        'profile_form': ProfilePictureForm(),
        'pending_count': pending_count,
        'Administrator': Administrator.objects.get(user=request.user)
    }

    if request.method == 'POST':
        is_valid_password = current_user.check_password(request.POST['old_password'])
        if is_valid_password:
            if request.POST['new_password'] == request.POST['confirm_new_password']:
                # Update the user's password
                current_user.set_password(request.POST['new_password'])
                current_user.save()
                messages.success(request, 'Password has been successfully changed')
            else:
                messages.error(request, 'New password and confirm password does not match')
        else:
            messages.error(request, 'Old password is not correct')

        return redirect('account-settings')

    return render(request, 'admin_templates/admin_settings/settings.html', context)



@login_required(redirect_field_name='authentication_required')
def Profile_picture_settings(request):
    if request.method == 'POST':
        form = ProfilePictureForm(request.POST, request.FILES)
        if not form.is_valid():
            messages.error(request, form.errors['new_profile_picture'][0])
            return redirect('account-settings')
        profile = Administrator.objects.get(user=request.user)
        profile.admin_photo = form.cleaned_data['new_profile_picture']
        profile.save(update_fields=['admin_photo'])
        messages.success(request, 'Profile picture has been successfully changed')

    return redirect('account-settings')



@login_required(redirect_field_name='authentication_required')
def Webmail_password_setting(request):

    if request.method == 'POST':
        
        if Webmail_password_manager.objects.all().count() > 0:
            get_first_row = Webmail_password_manager.objects.first()
            if get_first_row.password == request.POST.get("old_webmail_password"):
                if request.POST.get("new_webmail_password") == request.POST.get("confirm_webmail_password"):
                    get_first_row.password = request.POST.get("new_webmail_password")
                    get_first_row.save()
                    messages.success(request, 'Webmail password updated successfully!')
            
                    return redirect('account-settings')
                else:
                    messages.error(request, 'New password doesn\'t match!')
            
                    return redirect('account-settings')
                    
            else:
                messages.error(request, 'Old webinar password is not correct!')
        
                return redirect('account-settings')
        else:
            Webmail_password_manager.objects.create(password = request.POST.get("new_webmail_password"))

            messages.success(request, 'Webmail password saved successfully!')
    
            return redirect('account-settings')

    return render(request, 'admin_templates/admin_settings/settings.html', context)
    
# export database SQL backup
@login_required(redirect_field_name='authentication_required')
def export_database(request):
    database = settings.DATABASES['default']
    current_date = datetime.now().strftime('%m-%d-%Y')
    filename = f'database-Backup-{current_date}.sql'
    filepath = os.path.join(settings.BASE_DIR, filename)
    command = [
        settings.DATABASE_DUMP_EXECUTABLE,
        f'--user={database["USER"]}',
        '--default-character-set=utf8mb4',
        '--single-transaction',
        '--quick',
    ]
    if database['HOST']:
        command.append(f'--host={database["HOST"]}')
    if database['PORT']:
        command.append(f'--port={database["PORT"]}')

    environment = os.environ.copy()
    environment.pop('MYSQL_PWD', None)
    if database['PASSWORD']:
        environment['MYSQL_PWD'] = database['PASSWORD']

    try:
        with TemporaryDirectory(dir=settings.BASE_DIR) as directory:
            temporary_file = os.path.join(directory, filename)
            subprocess.run(
                [*command, f'--result-file={temporary_file}', database['NAME']],
                env=environment,
                check=True,
            )
            with open(temporary_file, 'rb') as dump_file:
                response = HttpResponse(dump_file.read(), content_type='application/sql')
            os.replace(temporary_file, filepath)
    except (OSError, subprocess.CalledProcessError):
        return HttpResponse('Error exporting database.', status=500)

    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
