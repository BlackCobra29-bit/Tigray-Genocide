from django.db.models import Exists, OuterRef, Subquery
from django.urls import reverse
from django.utils.formats import date_format
from django.utils.html import conditional_escape, format_html, urlize

from .models import Photo_archive, PhotoCategory
from .text_search import case_insensitive_contains


MAX_PHOTO_ARCHIVE_TABLE_PAGE_SIZE = 100
NO_CATEGORY = "Uncategorized"

PHOTO_ARCHIVE_ORDER_FIELDS = {
    2: "description",
    3: "first_category",
    4: "location",
    5: "date_of_event",
    6: "author__last_name",
    7: "date_created",
}


def _bounded_int(value, default, minimum=0, maximum=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default

    number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number


def _base_photo_archive_queryset():
    return Photo_archive.objects.select_related("author").only(
        "id",
        "author__first_name",
        "author__last_name",
        "author__username",
        "location",
        "date_of_event",
        "description",
        "photo",
        "graphic",
        "date_created",
    )


def _assigned_categories():
    return PhotoCategory.objects.filter(photo_archive=OuterRef("pk"))


def _search_photo_archive_queryset(queryset, search):
    if not search:
        return queryset

    # A photo can have several matching categories but must only appear once.
    category_match = Exists(
        _assigned_categories().filter(case_insensitive_contains(search, "name"))
    )
    if search.casefold() in NO_CATEGORY.casefold():
        category_match |= ~Exists(_assigned_categories())

    return queryset.filter(
        case_insensitive_contains(
            search,
            "location",
            "description",
            "author__first_name",
            "author__last_name",
            "author__username",
        ) | category_match
    )


def _ordered_photo_archive_queryset(queryset, params):
    order_column = _bounded_int(params.get("order[0][column]"), 7)
    direction = "-" if params.get("order[0][dir]") == "desc" else ""
    order_field = PHOTO_ARCHIVE_ORDER_FIELDS.get(order_column)

    if order_field == "first_category":
        queryset = queryset.alias(
            first_category=Subquery(_assigned_categories().values("name")[:1])
        )

    if order_field:
        return queryset.order_by(
            f"{direction}{order_field}",
            "-date_created",
        )

    return queryset.order_by("-date_created")


def _photo_archive_action(photo_archive):
    archive_label = photo_archive.location or "Photo archive"

    return format_html(
        '<a href="{}" data-toggle="tooltip" data-placement="top" '
        'title="Update Item"><i class="bi bi-pencil-fill"></i></a>'
        "&nbsp; "
        '<a href="#" class="photo-archive-delete-trigger admin-delete-trigger" '
        'data-delete-url="{}" data-delete-title="{}" data-delete-label="{}" '
        'data-delete-photo-location="{}" data-delete-photo-url="{}" data-delete-photo-graphic="{}" '
        'data-toggle="tooltip" data-placement="top" '
        'title="Delete Item" aria-label="Delete {}">'
        '<i class="bi bi-trash"></i></a>',
        reverse("update-photo-archive", args=[photo_archive.id]),
        reverse("delete-photo-archive", args=[photo_archive.id]),
        archive_label,
        archive_label,
        photo_archive.location,
        photo_archive.thumbnail_url(),
        "true" if photo_archive.graphic else "false",
        archive_label,
    )


def _photo_archive_preview(photo_archive):
    url = photo_archive.display_url()
    if not url:
        return "Unavailable"

    label = photo_archive.location or "Archive photo"
    return format_html(
        '<button type="button" class="btn btn-link photo-archive-preview" '
        'data-photo-url="{}" data-photo-alt="{}" aria-haspopup="dialog" '
        'aria-label="View image: {}{}" title="{}">'
        '<i class="bi bi-eye" aria-hidden="true"></i> View</button>',
        url,
        label,
        label,
        " (graphic content)" if photo_archive.graphic else "",
        "View graphic image" if photo_archive.graphic else "View image",
    )


def _photo_archive_row(photo_archive):
    if photo_archive.author:
        author_name = " ".join(
            part
            for part in (
                photo_archive.author.first_name,
                photo_archive.author.last_name,
            )
            if part
        ) or photo_archive.author.username
    else:
        author_name = "Unknown"

    location = (
        conditional_escape(photo_archive.location)
        if photo_archive.location
        else format_html("<i>{}</i>", "Unknown")
    )
    date_of_event = (
        date_format(photo_archive.date_of_event, "d-M-Y")
        if photo_archive.date_of_event
        else format_html("<i>{}</i>", "Undated")
    )

    categories = ", ".join(category.name for category in photo_archive.categories.all())
    return [
        _photo_archive_action(photo_archive),
        _photo_archive_preview(photo_archive),
        urlize(
            photo_archive.description or "",
            nofollow=True,
            autoescape=True,
        ),
        format_html('<span class="archive-categories">{}</span>', categories or NO_CATEGORY),
        location,
        date_of_event,
        conditional_escape(author_name),
        date_format(photo_archive.date_created, "F d, Y"),
    ]


def build_photo_archive_management_payload(request):
    draw = _bounded_int(request.GET.get("draw"), 0)
    start = _bounded_int(request.GET.get("start"), 0)
    length = _bounded_int(
        request.GET.get("length"),
        10,
        minimum=1,
        maximum=MAX_PHOTO_ARCHIVE_TABLE_PAGE_SIZE,
    )
    search = request.GET.get("search[value]", "").strip()

    base_queryset = _base_photo_archive_queryset()
    records_total = base_queryset.count()
    filtered_queryset = _search_photo_archive_queryset(
        base_queryset,
        search,
    )
    records_filtered = (
        records_total if not search else filtered_queryset.count()
    )
    photo_archives = _ordered_photo_archive_queryset(
        filtered_queryset,
        request.GET,
    )[start : start + length].prefetch_related("categories")

    return {
        "draw": draw,
        "recordsTotal": records_total,
        "recordsFiltered": records_filtered,
        "data": [
            _photo_archive_row(photo_archive)
            for photo_archive in photo_archives
        ],
    }
