from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.contrib import messages
from core.models import UserProfile
from tenants.models import Mall

class MallMiddleware:
    """Middleware to select and store the active mall in session."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            # Query all malls
            request.all_malls = Mall.objects.all()
            
            # Fetch active mall ID from session
            active_mall_id = request.session.get('active_mall_id')
            active_mall = None
            
            if active_mall_id:
                active_mall = Mall.objects.filter(id=active_mall_id).first()
            
            # Default to first mall if none is selected or not active
            if not active_mall:
                active_mall = Mall.objects.first()
                if active_mall:
                    request.session['active_mall_id'] = active_mall.id
            
            request.active_mall = active_mall
        else:
            request.all_malls = []
            request.active_mall = None

        response = self.get_response(request)
        return response


class RolePermissionMiddleware:
    """Middleware to enforce role-based route access controls with user-friendly redirects."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            # 1. Enforce user profile existence
            if not hasattr(request.user, 'profile'):
                UserProfile.objects.create(
                    user=request.user,
                    role='admin' if (request.user.is_superuser or request.user.is_staff) else 'employee'
                )

            # 2. Check if user is a tenant
            is_tenant = hasattr(request.user, 'tenant') and request.user.tenant is not None
            path = request.path

            # Allow tenant dashboard, login/logout/admin views, media and static files
            if is_tenant:
                allowed_tenant_prefixes = [
                    '/locataire/',
                    '/logout/',
                    '/media/',
                    '/static/',
                    '/admin/',  # allow admin login pages if needed, middleware will redirect if they shouldn't be here
                ]
                # If tenant tries to access admin-only pages, redirect to their tenant portal
                is_allowed = False
                for prefix in allowed_tenant_prefixes:
                    if path.startswith(prefix) or path == '/':
                        is_allowed = True
                        break
                
                if not is_allowed:
                    return redirect('tenant_dashboard')

            # 3. Check menu-based permissions for staff users (non-superusers)
            elif not request.user.is_superuser:
                import re
                allowed = set(request.user.profile.get_allowed_menus())
                denied = False
                msg = ""

                # Employees (/employes/)
                if path.startswith('/employes/') and 'employees' not in allowed:
                    denied = True
                    msg = "Vous n'avez pas l'autorisation d'accéder au menu Employés."

                # Finances (/finances/)
                elif path.startswith('/finances/'):
                    if path.startswith('/finances/rapports/'):
                        if 'reports' not in allowed:
                            denied = True
                            msg = "Vous n'avez pas l'autorisation d'accéder aux Rapports & Inventaires."
                    elif path.startswith('/finances/suivi-loyers/'):
                        if 'rent_tracker' not in allowed and 'finance' not in allowed:
                            denied = True
                            msg = "Vous n'avez pas l'autorisation d'accéder au Suivi des Loyers du Mois."
                    elif path == '/finances/factures-salaires/':
                        if 'invoices_salaries' not in allowed and 'finance' not in allowed:
                            denied = True
                            msg = "Vous n'avez pas l'autorisation d'accéder aux Factures & Salaires."
                    elif (
                        path in (
                            '/finances/factures/creer/',
                            '/finances/factures/generer/',
                            '/finances/export/factures/',
                            '/finances/export/locataires/',
                        )
                        or re.match(r'^/finances/factures/\d+/pdf/$', path)
                        or re.match(r'^/finances/factures/\d+/payer/$', path)
                    ):
                        if 'finance' not in allowed and 'invoices_salaries' not in allowed and 'rent_tracker' not in allowed:
                            denied = True
                            msg = "Vous n'avez pas l'autorisation de gérer les factures et paiements de loyer."
                    elif re.match(r'^/finances/factures/\d+/supprimer/$', path):
                        if 'finance' not in allowed and 'invoices_salaries' not in allowed:
                            denied = True
                            msg = "Vous n'avez pas l'autorisation de supprimer des factures."
                    else:
                        if 'finance' not in allowed:
                            denied = True
                            msg = "Vous n'avez pas l'autorisation d'accéder au menu Finances globales."

                # Maintenance (/maintenance/)
                elif path.startswith('/maintenance/') and 'maintenance' not in allowed:
                    denied = True
                    msg = "Vous n'avez pas l'autorisation d'accéder au menu Maintenance."

                # Structural parts (shops, floors, malls)
                elif path.startswith('/locataires/boutiques/') and 'shops' not in allowed:
                    denied = True
                    msg = "Vous n'avez pas l'autorisation d'accéder au Plan des Boutiques."
                elif path.startswith('/locataires/etages/') and 'floors' not in allowed:
                    denied = True
                    msg = "Vous n'avez pas l'autorisation d'accéder à la Gestion des Étages."
                elif re.match(r'^/locataires/centres/\d+/registre/$', path):
                    if 'malls' not in allowed and 'tenants' not in allowed and 'rent_tracker' not in allowed:
                        denied = True
                        msg = "Vous n'avez pas l'autorisation d'imprimer le registre des locataires."
                elif re.match(r'^/locataires/centres/\d+/importer-locataires(/modele)?/$', path):
                    if 'malls' not in allowed and 'tenants' not in allowed:
                        denied = True
                        msg = "Vous n'avez pas l'autorisation d'importer des locataires dans ce centre."
                elif path.startswith('/locataires/centres/') and 'malls' not in allowed:
                    denied = True
                    msg = "Vous n'avez pas l'autorisation d'accéder à la Gestion des Propriétés."

                # General Tenants / Leases list and detail
                elif path.startswith('/locataires/') and 'tenants' not in allowed:
                    denied = True
                    msg = "Vous n'avez pas l'autorisation d'accéder au menu Locataires & Baux."

                # User accounts management
                elif path.startswith('/personnel/utilisateurs/') and 'staff' not in allowed:
                    denied = True
                    msg = "Vous n'avez pas l'autorisation de gérer les Comptes Utilisateurs."

                if denied:
                    messages.error(request, f"Accès refusé : {msg}", fail_silently=True)
                    return redirect('dashboard')

        response = self.get_response(request)
        return response
