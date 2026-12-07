"""Envoie les campagnes dont l'heure est venue. Lancée toutes les 15 minutes par le minuteur du serveur."""
from django.core.management.base import BaseCommand

from apps.campaigns import sender


class Command(BaseCommand):
    help = "Envoie les campagnes d'e-mails programmées dont l'heure est venue."

    def handle(self, *args, **options):
        # Rappel pratique du Grand Week-End (si la Coordination l'a activé) : envoyé par lots, une seule fois par personne
        from apps.events.badges import send_reminders
        reminded = send_reminders()
        from apps.charters.services import remind_and_expire
        charters_reminded, charters_expired = remind_and_expire()
        if charters_reminded or charters_expired:
            self.stdout.write(f"Chartes : {charters_reminded} relance(s), {charters_expired} lien(s) expiré(s)")
        # Message aux participants (ex. report de l'événement) : lot suivant, depuis l'adresse du site
        from apps.core.announcements import send_batch
        announced = send_batch()
        if announced:
            self.stdout.write(f"Message aux participants : {announced} e-mail(s) envoyé(s)")
        if reminded:
            self.stdout.write(f"Rappel du Grand Week-End : {reminded} e-mail(s) envoyé(s)")
        problem = sender.config_problem()
        if problem:
            self.stdout.write(problem)
            return
        report = sender.run()
        if not report:
            self.stdout.write("Aucun envoi dû.")
        for title, n in report.items():
            self.stdout.write(f"{title} : {n} e-mail(s) envoyé(s)")
