"""Central definition of navigable menus and default role presets."""

MENU_CHOICES = [
    ('shops', 'Plan des Boutiques'),
    ('floors', 'Gestion des Étages'),
    ('tenants', 'Locataires & Baux'),
    ('rent_tracker', 'Suivi Loyers du Mois'),
    ('finance', 'Finances (Dépenses, Charges & Clôture)'),
    ('invoices_salaries', 'Factures & Salaires'),
    ('employees', 'Employés'),
    ('maintenance', 'Maintenance'),
    ('malls', 'Gestion des Propriétés (Centres / Maisons)'),
    ('reports', 'Rapports & Inventaires'),
    ('staff', 'Comptes Utilisateurs'),
]

MENU_DESCRIPTIONS = {
    'shops': 'Voir, créer et modifier les boutiques / logements',
    'floors': 'Gérer les étages et niveaux des propriétés',
    'tenants': 'Gérer les locataires, baux et impression des contrats',
    'rent_tracker': 'Voir qui a payé / impayés du mois, encaisser et relancer',
    'finance': 'Accès complet aux dépenses, charges, clôture mensuelle',
    'invoices_salaries': 'Consulter et gérer les factures de loyers et fiches de salaires',
    'employees': 'Gérer le personnel et les départements',
    'maintenance': 'Suivre et traiter les demandes de maintenance',
    'malls': 'Créer, modifier les propriétés et imprimer le registre',
    'reports': 'Consulter et exporter les rapports financiers et inventaires',
    'staff': 'Créer, modifier et configurer les comptes utilisateurs',
}

ALL_MENU_KEYS = [key for key, _ in MENU_CHOICES]

ROLE_DEFAULT_MENUS = {
    'admin': list(ALL_MENU_KEYS),
    'manager': [
        'shops', 'floors', 'tenants', 'rent_tracker',
        'finance', 'invoices_salaries', 'employees', 'maintenance', 'malls',
    ],
    'accountant': [
        'tenants', 'rent_tracker', 'finance', 'invoices_salaries', 'reports',
    ],
    'secretary': [
        'shops', 'floors', 'tenants', 'rent_tracker',
        'invoices_salaries', 'maintenance', 'malls',
    ],
    'maintenance': [
        'maintenance',
    ],
    'employee': [],
}
