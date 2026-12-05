"""Charte du réseau (version institutionnelle) et Charte du bénévole, version 1.0, en vigueur. Une version déjà
présente n'est pas modifiée."""
from django.db import migrations

from apps.charters.texts import NETWORK, VOLUNTEER


def forwards(apps, schema_editor):
    CharterVersion = apps.get_model("charters", "CharterVersion")
    for data in (NETWORK, VOLUNTEER):
        _, created = CharterVersion.objects.get_or_create(kind=data["kind"], version=data["version"], defaults={**data, "is_current": True})
        if created:
            CharterVersion.objects.filter(kind=data["kind"]).exclude(version=data["version"]).update(is_current=False)


class Migration(migrations.Migration):
    dependencies = [("charters", "0001_initial")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
