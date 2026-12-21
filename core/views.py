from django.views.generic import TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth import logout
from django.shortcuts import redirect, get_object_or_404
from django.views import View
from django.contrib import messages
from django.core.management import call_command
from tenants.models import Shop, Lease, Tenant, Floor, Mall
from maintenance.models import MaintenanceRequest
from parking.models import ParkingSpace, ParkingSubscription
from finance.models import Invoice, Expense, Payment
from employees.models import Employee, Department
from django.db.models import Sum, Q, Count
from django.db.models.functions import TruncMonth
from django.utils import timezone
import datetime
import json
import os
import io


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = 'core/dashboard.html'

    def get(self, request, *args, **kwargs):
        if hasattr(request.user, 'tenant') and request.user.tenant is not None:
            return redirect('tenant_dashboard')
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_menu'] = 'dashboard'

        active_mall = self.request.active_mall
        if not active_mall:
            context['no_mall'] = True
            context['monthly_chart_data'] = json.dumps([])
            return context

        # Basic counts & states (filtered by active mall)
        total_shops = Shop.objects.filter(mall=active_mall).count()
        occupied_shops = Shop.objects.filter(mall=active_mall, status='occupied').count()
        context['occupancy_rate'] = round((occupied_shops / total_shops * 100)) if total_shops > 0 else 0
        
        context['total_maintenance'] = MaintenanceRequest.objects.filter(mall=active_mall, status__in=['new', 'in_progress']).count()
        
        active_tenants = Tenant.objects.filter(
            leases__shop__mall=active_mall,
            leases__status='active'
        ).distinct().count()
        context['active_tenants'] = active_tenants

        # Financial Calculations (current month for active mall)
        today = timezone.now().date()
        start_of_month = today.replace(day=1)
        
        monthly_revenue = Invoice.objects.filter(
            shop__mall=active_mall,
            status='paid',
            paid_date__gte=start_of_month
        ).aggregate(total=Sum('amount'))['total'] or 0

        monthly_expenses = Expense.objects.filter(
            mall=active_mall,
            date__gte=start_of_month
        ).aggregate(total=Sum('amount'))['total'] or 0

        context['monthly_revenue'] = monthly_revenue
        context['monthly_net'] = monthly_revenue - monthly_expenses

        # Recent activities & warnings (filtered by active mall)
        context['recent_requests'] = MaintenanceRequest.objects.filter(mall=active_mall).order_by('-created_at')[:5]
        context['recent_invoices'] = Invoice.objects.filter(shop__mall=active_mall).select_related('tenant').order_by('-issue_date')[:5]
        context['expiring_leases'] = [l for l in Lease.objects.filter(shop__mall=active_mall, status='active').select_related('tenant', 'shop') if l.is_expiring_soon][:5]

        # Monthly income list for visual bar chart
        today = timezone.now().date()
        six_months_ago = (today - datetime.timedelta(days=180)).replace(day=1)

        revenue_by_month = (
            Invoice.objects.filter(shop__mall=active_mall, status='paid', paid_date__gte=six_months_ago)
            .annotate(month=TruncMonth('paid_date'))
            .values('month')
            .annotate(total=Sum('amount'))
            .order_by('month')
        )
        expenses_by_month = (
            Expense.objects.filter(mall=active_mall, date__gte=six_months_ago)
            .annotate(month=TruncMonth('date'))
            .values('month')
            .annotate(total=Sum('amount'))
            .order_by('month')
        )

        # Build a dict for quick lookup
        rev_map = {entry['month'].strftime('%b'): int(entry['total']) for entry in revenue_by_month}
        exp_map = {entry['month'].strftime('%b'): int(entry['total']) for entry in expenses_by_month}

        # Generate the last 6 months labels
        monthly_data = []
        for i in range(5, -1, -1):
            month_date = (today - datetime.timedelta(days=i * 30)).replace(day=1)
            label = month_date.strftime('%b')
            monthly_data.append({
                'month': label,
                'revenue': rev_map.get(label, 0),
                'expenses': exp_map.get(label, 0),
            })

        context['monthly_chart_data'] = json.dumps(monthly_data)

        # ── Suivi des loyers du mois en cours (tous baux actifs) ──────────────
        FRENCH_MONTHS = {
            1: 'Janvier', 2: 'Février', 3: 'Mars', 4: 'Avril',
            5: 'Mai', 6: 'Juin', 7: 'Juillet', 8: 'Août',
            9: 'Septembre', 10: 'Octobre', 11: 'Novembre', 12: 'Décembre'
        }
        context['current_month_label'] = f"{FRENCH_MONTHS[today.month]} {today.year}"
        context['current_month_param'] = today.strftime('%Y-%m')

        active_leases_qs = Lease.objects.filter(
            shop__mall=active_mall,
            status='active'
        ).select_related('tenant', 'shop').order_by('shop__shop_number')

        month_rent_invoices = Invoice.objects.filter(
            shop__mall=active_mall,
            invoice_type='rent',
            issue_date__year=today.year,
            issue_date__month=today.month,
        )
        month_inv_map = {}
        for inv in month_rent_invoices:
            key = (inv.shop_id, inv.tenant_id)
            # Garder en priorité une facture payée, sinon la plus récente
            if key not in month_inv_map or inv.status == 'paid':
                month_inv_map[key] = inv

        month_paid_count = 0
        month_unpaid_count = 0
        month_expected_amount = 0
        month_collected_amount = 0
        month_unpaid_items = []

        for lease in active_leases_qs:
            inv = month_inv_map.get((lease.shop_id, lease.tenant_id))
            expected = int(inv.amount) if inv else int(lease.monthly_rent)
            month_expected_amount += expected
            if inv and inv.status == 'paid':
                month_paid_count += 1
                month_collected_amount += int(inv.amount)
            else:
                month_unpaid_count += 1
                if len(month_unpaid_items) < 10:
                    month_unpaid_items.append({
                        'lease': lease,
                        'tenant': lease.tenant,
                        'shop': lease.shop,
                        'invoice': inv,
                        'amount': expected,
                        'status_label': (
                            'En retard' if (inv and (inv.status == 'overdue' or inv.due_date < today))
                            else ('Facture en attente' if inv else 'Facture non émise')
                        ),
                        'is_overdue': bool(inv and (inv.status == 'overdue' or inv.due_date < today)),
                    })

        context['month_total_leases'] = month_paid_count + month_unpaid_count
        context['month_paid_count'] = month_paid_count
        context['month_unpaid_count'] = month_unpaid_count
        context['month_expected_amount'] = month_expected_amount
        context['month_collected_amount'] = month_collected_amount
        context['month_remaining_amount'] = max(0, month_expected_amount - month_collected_amount)
        context['month_unpaid_items'] = month_unpaid_items

        # ── Loyers en retard (alertes urgentes) ──────────────────────────────
        # On détermine les loyers en retard dynamiquement (status='overdue' OU status='pending' avec date dépassée)
        # sans faire d'écriture en base de données pour éviter de bloquer SQLite
        overdue_invoices = Invoice.objects.filter(
            shop__mall=active_mall
        ).filter(
            Q(status='overdue') | Q(status='pending', due_date__lt=today)
        ).select_related('tenant', 'shop').order_by('due_date')

        # Charger jusqu'à 11 factures pour optimiser le nombre de requêtes SQL
        overdue_list = list(overdue_invoices[:11])
        if len(overdue_list) <= 10:
            context['overdue_invoices_list'] = overdue_list
            context['total_overdue_count'] = len(overdue_list)
            context['total_overdue_amount'] = sum(inv.amount for inv in overdue_list)
        else:
            context['overdue_invoices_list'] = overdue_list[:10]
            stats = overdue_invoices.aggregate(count=Count('id'), total=Sum('amount'))
            context['total_overdue_count'] = stats['count'] or 0
            context['total_overdue_amount'] = stats['total'] or 0

        # ── Masse salariale (infos rapides) ──────────────────────────────────
        emp_stats = Employee.objects.filter(mall=active_mall, status='active').aggregate(
            count=Count('id'),
            total=Sum('salary')
        )
        context['active_employees_count'] = emp_stats['count'] or 0
        context['total_salary_monthly'] = emp_stats['total'] or 0

        # ── Vérifier si loyers et salaires déjà générés ce mois ──────────────
        context['invoices_generated_this_month'] = Invoice.objects.filter(
            shop__mall=active_mall,
            invoice_type='rent',
            issue_date__year=today.year,
            issue_date__month=today.month,
        ).exists()
        context['salaries_paid_this_month'] = Expense.objects.filter(
            mall=active_mall,
            category='salary',
            date__year=today.year,
            date__month=today.month,
        ).exists()

        return context


class SwitchMallView(LoginRequiredMixin, View):
    """View to switch active shopping center in session."""
    def post(self, request):
        mall_id = request.POST.get('mall_id')
        if mall_id:
            if Mall.objects.filter(id=mall_id).exists():
                request.session['active_mall_id'] = int(mall_id)
                messages.success(request, "Centre commercial changé avec succès.")
        
        referer = request.META.get('HTTP_REFERER')
        if referer:
            return redirect(referer)
        return redirect('dashboard')


class CustomLogoutView(View):
    """Custom logout view supporting both GET and POST requests to avoid 405 errors."""
    def get(self, request):
        logout(request)
        return redirect('login')

    def post(self, request):
        logout(request)
        return redirect('login')


BACKUP_FILE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data_backup.json')


class ResetDatabaseView(LoginRequiredMixin, View):
    """Sauvegarde les données actuelles puis efface toutes les entrées opérationnelles."""
    def post(self, request):
        if not (request.user.is_staff or request.user.is_superuser):
            messages.error(request, "Permission refusée.")
            return redirect('dashboard')
        try:
            # ── 1. Sauvegarde automatique avant effacement ────────────────
            # Ne pas écraser la sauvegarde principale si la base est déjà vide
            has_core_data = Tenant.objects.exists() or Mall.objects.exists()
            buf = io.StringIO()
            call_command(
                'dumpdata',
                '--natural-foreign',
                '--natural-primary',
                '--exclude=contenttypes',
                '--exclude=auth.permission',
                '--exclude=sessions',
                '--indent=2',
                stdout=buf,
            )
            base_dir = os.path.dirname(BACKUP_FILE_PATH)
            ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            ts_backup = os.path.join(base_dir, f'data_backup_reset_{ts}.json')
            with open(ts_backup, 'w', encoding='utf-8') as f:
                f.write(buf.getvalue())
            if has_core_data or not os.path.exists(BACKUP_FILE_PATH):
                with open(BACKUP_FILE_PATH, 'w', encoding='utf-8') as f:
                    f.write(buf.getvalue())

            # ── 2. Effacement des données opérationnelles ─────────────────
            from core.models import Notification
            Payment.objects.all().delete()
            Invoice.objects.all().delete()
            Expense.objects.all().delete()
            Lease.objects.all().delete()
            Tenant.objects.all().delete()
            Shop.objects.all().delete()
            Floor.objects.all().delete()
            Mall.objects.all().delete()
            Employee.objects.all().delete()
            Department.objects.all().delete()
            MaintenanceRequest.objects.all().delete()
            ParkingSubscription.objects.all().delete()
            ParkingSpace.objects.all().delete()
            Notification.objects.all().delete()

            # Supprimer tous les autres utilisateurs sauf l'utilisateur actuel
            User = request.user.__class__
            User.objects.exclude(pk=request.user.pk).delete()

            messages.success(
                request,
                "✅ Base remise à zéro. Une sauvegarde de vos données a été créée automatiquement "
                "— utilisez le bouton \"Restaurer mes données\" pour les récupérer."
            )
        except Exception as e:
            messages.error(request, f"Erreur lors de la remise à zéro : {str(e)}")
        return redirect('dashboard')


class RestoreBackupView(LoginRequiredMixin, View):
    """Recharge la dernière sauvegarde valide (data_backup_latest.json, data_backup_prod_*.json ou data_backup.json)."""
    def post(self, request):
        if not (request.user.is_staff or request.user.is_superuser):
            messages.error(request, "Permission refusée.")
            return redirect('dashboard')

        import glob
        base_dir = os.path.dirname(BACKUP_FILE_PATH)
        candidates = []
        latest_path = os.path.join(base_dir, 'data_backup_latest.json')
        for p in [latest_path] + sorted(glob.glob(os.path.join(base_dir, 'data_backup_prod_*.json')), reverse=True) + [BACKUP_FILE_PATH]:
            if os.path.exists(p) and p not in candidates:
                candidates.append(p)

        # Choisir en priorité une sauvegarde contenant des locataires
        target_backup = None
        for p in candidates:
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if any(item.get('model') == 'tenants.tenant' for item in data):
                    target_backup = p
                    break
            except Exception:
                continue

        if not target_backup:
            target_backup = next((p for p in candidates if os.path.exists(p)), None)

        if not target_backup:
            messages.error(
                request,
                "❌ Aucune sauvegarde disponible. La sauvegarde est créée automatiquement "
                "lors d'une remise à zéro ou d'un nettoyage."
            )
            return redirect('dashboard')

        try:
            from django.contrib.auth import login as auth_login
            from django.contrib.auth.models import User as AuthUser
            from django.contrib.sessions.models import Session
            from core.models import Notification, UserProfile

            current_username = request.user.username

            with transaction.atomic():
                # Vider toutes les tables concernées pour éviter tout conflit de clé primaire/unique
                Payment.objects.all().delete()
                Invoice.objects.all().delete()
                Expense.objects.all().delete()
                Lease.objects.all().delete()
                Tenant.objects.all().delete()
                Shop.objects.all().delete()
                Floor.objects.all().delete()
                Mall.objects.all().delete()
                Employee.objects.all().delete()
                Department.objects.all().delete()
                MaintenanceRequest.objects.all().delete()
                ParkingSubscription.objects.all().delete()
                ParkingSpace.objects.all().delete()
                Notification.objects.all().delete()
                UserProfile.objects.all().delete()
                Session.objects.all().delete()
                AuthUser.objects.all().delete()

                # Recharger la sauvegarde
                call_command('loaddata', target_backup, verbosity=0)

            # Reconnecter l'utilisateur courant si son compte existe dans la sauvegarde
            restored_user = (
                AuthUser.objects.filter(username=current_username).first()
                or AuthUser.objects.filter(is_superuser=True).first()
                or AuthUser.objects.first()
            )
            if restored_user:
                auth_login(request, restored_user, backend='django.contrib.auth.backends.ModelBackend')

            tenants_count = Tenant.objects.count()
            malls_count = Mall.objects.count()
            messages.success(
                request,
                f"✅ Vos données ont été restaurées avec succès ({malls_count} propriété(s), {tenants_count} locataire(s)) !"
            )
        except Exception as e:
            messages.error(request, f"Erreur lors de la restauration : {str(e)}")
        return redirect('dashboard')


class RestoreDatabaseView(LoginRequiredMixin, View):
    """Charge les données de démonstration via la commande seed_data."""
    def post(self, request):
        if not (request.user.is_staff or request.user.is_superuser):
            messages.error(request, "Permission refusée.")
            return redirect('dashboard')
        try:
            call_command('seed_data')
            messages.success(
                request,
                "✅ Données de démonstration chargées."
            )
        except Exception as e:
            messages.error(request, f"Erreur lors de la restauration démo : {str(e)}")
        return redirect('dashboard')


class CleanDemoDataView(LoginRequiredMixin, View):
    """Supprime uniquement les données fictives (factures, paiements, dépenses, employés, maintenance, parking, notifications) tout en conservant Utilisateurs, Centres, Boutiques, Locataires et Baux."""
    def post(self, request):
        if not (request.user.is_staff or request.user.is_superuser):
            messages.error(request, "Permission refusée.")
            return redirect('dashboard')
        try:
            keep_employees = request.POST.get('keep_employees') == '1'
            call_command('clean_demo_data', yes=True, keep_employees=keep_employees)
            messages.success(
                request,
                "✅ Logiciel prêt pour le client ! Toutes les données fictives ont été supprimées. "
                "Les Utilisateurs, Centres Commerciaux, Boutiques, Locataires et Baux ont été conservés "
                "(une sauvegarde a été enregistrée automatiquement)."
            )
        except Exception as e:
            messages.error(request, f"Erreur lors du nettoyage : {str(e)}")
        return redirect('dashboard')


class MarkNotificationReadView(LoginRequiredMixin, View):
    """Mark a single notification as read and redirect to appropriate page or referer."""
    def get(self, request, pk):
        from core.models import Notification
        notification = get_object_or_404(Notification, pk=pk, user=request.user)
        notification.is_read = True
        notification.save()
        
        referer = request.META.get('HTTP_REFERER')
        if referer:
            return redirect(referer)
        return redirect('dashboard')


class MarkAllNotificationsReadView(LoginRequiredMixin, View):
    """Mark all unread notifications of the logged in user as read."""
    def post(self, request):
        from core.models import Notification
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        messages.success(request, "Toutes les notifications ont été marquées comme lues.")
        
        referer = request.META.get('HTTP_REFERER')
        if referer:
            return redirect(referer)
        return redirect('dashboard')


from django.views.generic import ListView, CreateView, UpdateView, DeleteView
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.models import User
from core.models import UserProfile
from core.forms import StaffUserForm
from django.db import transaction
from django.urls import reverse_lazy

class AdminRequiredMixin(UserPassesTestMixin):
    """Enforces that the user is a superuser, admin, or explicitly has access to 'staff' menu."""
    def test_func(self):
        return self.request.user.is_authenticated and (
            self.request.user.is_superuser or 
            (hasattr(self.request.user, 'profile') and (
                self.request.user.profile.role == 'admin' or
                self.request.user.profile.has_menu_access('staff')
            ))
        )

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, "Accès refusé : Seuls les Administrateurs ont accès à cette page.")
            return redirect('dashboard')
        return redirect('login')


def _staff_form_extra_context():
    from core.permissions import MENU_DESCRIPTIONS, ROLE_DEFAULT_MENUS
    return {
        'menu_descriptions_json': json.dumps(MENU_DESCRIPTIONS),
        'role_presets_json': json.dumps(ROLE_DEFAULT_MENUS),
    }


class StaffListView(LoginRequiredMixin, AdminRequiredMixin, ListView):
    model = User
    template_name = 'core/staff_list.html'
    context_object_name = 'staff_users'
    paginate_by = 20

    def get_queryset(self):
        queryset = User.objects.all().select_related('profile').order_by('username')
        q = self.request.GET.get('q')
        if q:
            queryset = queryset.filter(
                Q(username__icontains=q) |
                Q(first_name__icontains=q) |
                Q(last_name__icontains=q) |
                Q(email__icontains=q)
            )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_menu'] = 'staff'
        return context


class StaffCreateView(LoginRequiredMixin, AdminRequiredMixin, CreateView):
    model = User
    form_class = StaffUserForm
    template_name = 'core/staff_form.html'
    success_url = reverse_lazy('staff_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_menu'] = 'staff'
        context['title'] = "Créer un Compte Utilisateur"
        context.update(_staff_form_extra_context())
        return context

    @transaction.atomic
    def form_valid(self, form):
        user = form.save(commit=False)
        password = form.cleaned_data.get('password')
        if password:
            user.set_password(password)
        user.save()

        # Create or update profile with explicit checked menus
        role = form.cleaned_data.get('role')
        phone = form.cleaned_data.get('phone')
        allowed_menus = form.cleaned_data.get('allowed_menus', [])
        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'role': role,
                'phone': phone,
                'has_custom_menus': True,
                'allowed_menus': list(allowed_menus),
            }
        )

        messages.success(self.request, f"Le compte utilisateur '{user.username}' a été créé avec {len(allowed_menus)} menu(s) autorisé(s).")
        return redirect(self.success_url)


class StaffUpdateView(LoginRequiredMixin, AdminRequiredMixin, UpdateView):
    model = User
    form_class = StaffUserForm
    template_name = 'core/staff_form.html'
    success_url = reverse_lazy('staff_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_menu'] = 'staff'
        context['title'] = f"Modifier le Compte : {self.object.username}"
        context.update(_staff_form_extra_context())
        return context

    @transaction.atomic
    def form_valid(self, form):
        user = form.save(commit=False)
        password = form.cleaned_data.get('password')
        if password:
            user.set_password(password)
        user.save()

        # Update profile with explicit checked menus
        role = form.cleaned_data.get('role')
        phone = form.cleaned_data.get('phone')
        allowed_menus = form.cleaned_data.get('allowed_menus', [])
        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'role': role,
                'phone': phone,
                'has_custom_menus': True,
                'allowed_menus': list(allowed_menus),
            }
        )

        messages.success(self.request, f"Le compte utilisateur '{user.username}' a été mis à jour ({len(allowed_menus)} menu(s) autorisé(s)).")
        return redirect(self.success_url)


class StaffDeleteView(LoginRequiredMixin, AdminRequiredMixin, DeleteView):
    model = User
    template_name = 'core/staff_confirm_delete.html'
    success_url = reverse_lazy('staff_list')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_menu'] = 'staff'
        return context

    def post(self, request, *args, **kwargs):
        user_to_delete = self.get_object()
        if user_to_delete == request.user:
            messages.error(request, "Erreur : Vous ne pouvez pas supprimer votre propre compte connecté.")
            return redirect('staff_list')
        
        messages.success(request, f"Le compte utilisateur '{user_to_delete.username}' a été supprimé.")
        return super().post(request, *args, **kwargs)


