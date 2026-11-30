from django.db import migrations, models


def restore_default_pictures(apps, schema_editor):
    victim_model = apps.get_model('App', 'Civilian_victims')
    victim_model.objects.using(schema_editor.connection.alias).filter(
        models.Q(picture='') | models.Q(picture__isnull=True),
    ).update(
        picture=models.Case(
            models.When(gender='Male', then=models.Value('civilian_victims_pic/default.png')),
            default=models.Value('civilian_victims_pic/default_female.jpg'),
        ),
    )


class Migration(migrations.Migration):
    dependencies = [
        ('App', '0101_preserve_char32_uuid'),
    ]

    operations = [
        migrations.RunPython(restore_default_pictures, migrations.RunPython.noop),
    ]
