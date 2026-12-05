"""Séries de numérotation : la dernière facture émise avant la mise en service porte le n° 0113 (cahier des charges du
5 décembre 2026) ; les reçus commencent à REC-2026-0001. Une série déjà présente n'est pas modifiée."""
from django.db import migrations


def forwards(apps, schema_editor):
    Sequence = apps.get_model("billing", "Sequence")
    Sequence.objects.get_or_create(name="invoice", defaults={"last": 113})
    Sequence.objects.get_or_create(name="receipt-2026", defaults={"last": 0})


class Migration(migrations.Migration):
    dependencies = [("billing", "0001_initial")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
