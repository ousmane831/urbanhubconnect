"""Cahier des charges du 5 décembre 2026 : « Le programme en un coup d'œil » (intitulés complets des quatre panels,
Village du Pôle sur les deux journées, Gala avec Youssou Ndour). Seules les sections du programme, de la présentation et
du Gala sont remplacées ; les dossiers et les autres textes ne changent pas."""
from django.db import migrations

from apps.core.seed_event_content import SECTIONS

EVENT_SLUG = "grand-week-end-du-pole-2026"
UPDATED = {"presentation", "programme-vendredi", "programme-samedi", "gala"}


def forwards(apps, schema_editor):
    Event, EventSection = apps.get_model("events", "Event"), apps.get_model("events", "EventSection")
    event = Event.objects.filter(slug=EVENT_SLUG).first()
    if not event:
        return
    for order, (slug, title, body) in enumerate(SECTIONS, start=1):
        if slug in UPDATED:
            EventSection.objects.update_or_create(event=event, slug=slug, defaults={"title": title, "body": body, "order": order,
                                                                                    "is_published": True})


class Migration(migrations.Migration):
    dependencies = [("events", "0014_lot5dec")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
