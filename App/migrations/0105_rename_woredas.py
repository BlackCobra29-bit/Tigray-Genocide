import re

from django.core.cache import cache
from django.db import migrations, transaction


RENAMES = {
    "Zala Anbesa": "Zalambessa",
    "Tanqua Melashe": "Tanqua Milash",
    "Gulo Mekeda": "Gulomakeda",
    "Kuiha": "Quiha",
    "Laelay Adyabo": "Laelay Adiyabo",
    "Shire Indaselassie": "Shire Endaselassie",
    "Shire Indasilassie": "Shire Endaselassie",
}


def clear_woreda_caches():
    cache.delete_many([
        "public_woreda_list",
        "public_victim_map_version",
        "admin:civilian-woreda-names:v1",
    ])


def rename_woredas(apps, schema_editor):
    db = schema_editor.connection.alias
    woredas = apps.get_model("App", "Tigray_woreda").objects.using(db)
    related = [
        (apps.get_model("App", model).objects.using(db), field)
        for model, field in (
            ("Civilian_victims", "place_of_killing"),
            ("Unverified_civilian", "location"),
            ("Photo_archive", "location"),
            ("Video_archive", "location"),
        )
    ]
    for old, new in RENAMES.items():
        source = woredas.select_for_update().filter(pk=old).first()
        if source is None:
            continue

        # The name is the primary key. Keep both keys valid until all links move.
        metadata = {field: getattr(source, field) for field in ("latitude", "longitude", "zone")}
        target, _ = woredas.get_or_create(pk=new, defaults=metadata)
        if any(getattr(target, key) != value for key, value in metadata.items()):
            raise ValueError(f"Conflicting coordinates or zone for {old} and {new}")

        pattern = re.compile(rf"\b{re.escape(old)}\b", re.IGNORECASE)
        for records, field in related:
            linked = records.filter(woreda_id=source.pk)
            # Keep the locality around a district name, e.g. "Fatsi, Gulo Mekeda District".
            places = linked.filter(**{f"{field}__icontains": old}).values_list("pk", field)
            for pk, place in places:
                corrected = pattern.sub(new, place)
                if corrected != place:
                    linked.filter(pk=pk, **{field: place}).update(**{field: corrected})
            linked.update(woreda_id=target.pk)
        woredas.filter(pk=source.pk).delete()

    transaction.on_commit(clear_woreda_caches, using=db)


class Migration(migrations.Migration):
    dependencies = [
        ("App", "0104_alter_civilian_victims_perpetrator_and_more"),
    ]

    # Multiple historical spellings can converge. A code rollback keeps the corrections.
    operations = [
        migrations.RunPython(rename_woredas, migrations.RunPython.noop, atomic=True),
    ]
