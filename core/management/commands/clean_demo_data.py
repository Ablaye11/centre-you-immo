import datetime
import json
import os
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.conf import settings
from django.contrib.auth.models import User

from core.models import UserProfile, Notification
from tenants.models import Mall, Floor, Shop, Tenant, Lease
from finance.models import Invoice, Expense, Payment
from employees.models import Employee, Department
from maintenance.models import MaintenanceRequest
from parking.models import ParkingSpace, ParkingSubscription


class Command(BaseCommand):
    help = (
        "Supprime toutes les données fictives/de démonstration (factures, paiements, dépenses, "
        "employés, maintenance, parking, notifications) tout en conservant les Utilisateurs, "
        "Centres Commerciaux, Étages, Boutiques, Locataires et Baux."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Affiche ce qui sera conservé et supprimé sans modifier la base de données.',
        )
        parser.add_argument(
            '--yes',
            action='store_true',
            help='Confirme automatiquement la suppression sans invite interactive.',
        )
        parser.add_argument(
            '--keep-employees',
            action='store_true',
            help='Conserve également les employés et départements si vous avez déjà saisi les vrais.',
        )
        parser.add_argument(
            '--no-backup',
            action='store_true',
            help='Désactive la sauvegarde JSON automatique avant suppression.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        auto_yes = options['yes']
        keep_employees = options['keep_employees']
        no_backup = options['no_backup']

        kept_summary = [
            ('Utilisateurs (User)', User.objects.count()),
            ('Profils utilisateurs', UserProfile.objects.count()),
            ('Centres Commerciaux / Propriétés (Mall)', Mall.objects.count()),
            ('Étages / Niveaux (Floor)', Floor.objects.count()),
            ('Boutiques / Logements (Shop)', Shop.objects.count()),
            ('Locataires (Tenant)', Tenant.objects.count()),
            ('Baux / Contrats (Lease)', Lease.objects.count()),
        ]

        to_delete = [
            ('Paiements (Payment)', Payment.objects.all()),
            ('Factures (Invoice)', Invoice.objects.all()),
            ('Dépenses & Salaires enregistrés (Expense)', Expense.objects.all()),
            ('Demandes de maintenance (MaintenanceRequest)', MaintenanceRequest.objects.all()),
            ('Abonnements parking (ParkingSubscription)', ParkingSubscription.objects.all()),
            ('Places de parking (ParkingSpace)', ParkingSpace.objects.all()),
            ('Notifications (Notification)', Notification.objects.all()),
        ]

        if not keep_employees:
            to_delete.extend([
                ('Employés (Employee)', Employee.objects.all()),
                ('Départements (Department)', Department.objects.all()),
            ])
        else:
            kept_summary.extend([
                ('Employés (Employee)', Employee.objects.count()),
                ('Départements (Department)', Department.objects.count()),
            ])

        self.stdout.write("\n=== DONNÉES QUI SERONT CONSERVÉES ===")
        for label, count in kept_summary:
            self.stdout.write(f"  [GARDER]   {label}: {count}")

        self.stdout.write("\n=== DONNÉES FICTIVES QUI SERONT SUPPRIMÉES ===")
        total_delete_count = 0
        for label, qs in to_delete:
            c = qs.count()
            total_delete_count += c
            self.stdout.write(f"  [SUPPRIMER] {label}: {c}")

        if dry_run:
            self.stdout.write(self.style.WARNING("\nMode --dry-run activé : aucune modification effectuée."))
            return

        if total_delete_count == 0:
            self.stdout.write(self.style.SUCCESS("\nAucune donnée fictive à supprimer. La base est déjà propre !"))
            return

        if not auto_yes:
            confirm = input("\nConfirmez-vous la suppression de ces données pour la mise en production ? [o/N] : ")
            if confirm.strip().lower() not in ('o', 'oui', 'y', 'yes'):
                self.stdout.write(self.style.WARNING("Opération annulée."))
                return

        if not no_backup:
            timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            backup_path = os.path.join(settings.BASE_DIR, f'data_backup_prod_{timestamp}.json')
            latest_backup_path = os.path.join(settings.BASE_DIR, 'data_backup_latest.json')
            default_backup_path = os.path.join(settings.BASE_DIR, 'data_backup.json')
            self.stdout.write(f"\nCréation de la sauvegarde de sécurité : {backup_path} ...")
            with open(backup_path, 'w', encoding='utf-8') as f:
                call_command(
                    'dumpdata',
                    '--natural-foreign',
                    '--natural-primary',
                    '--exclude=contenttypes',
                    '--exclude=auth.permission',
                    '--exclude=sessions',
                    '--indent=2',
                    stdout=f,
                )
            with open(backup_path, 'r', encoding='utf-8') as src:
                backup_content = src.read()
            with open(latest_backup_path, 'w', encoding='utf-8') as dst:
                dst.write(backup_content)
            # Ne pas écraser data_backup.json s'il contient déjà des données et que la base actuelle est vide
            if not os.path.exists(default_backup_path) or Tenant.objects.exists():
                with open(default_backup_path, 'w', encoding='utf-8') as dst:
                    dst.write(backup_content)

        with transaction.atomic():
            for label, qs in to_delete:
                deleted_count, _ = qs.delete()
                self.stdout.write(f"  ✓ {label} : supprimé ({deleted_count} objet(s))")

        self.stdout.write(self.style.SUCCESS(
            "\n✅ Nettoyage terminé ! Le logiciel est prêt pour la mise en production "
            "(Utilisateurs, Centres Commerciaux, Boutiques, Locataires et Baux conservés)."
        ))
