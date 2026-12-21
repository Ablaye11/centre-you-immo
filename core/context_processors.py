"""
Context processors for the core app.
Provides global context variables to all templates.
"""
from tenants.models import Shop, Lease
from maintenance.models import MaintenanceRequest
from finance.models import Invoice
from core.permissions import ALL_MENU_KEYS


def global_context(request):
    """Add global context variables available in all templates."""
    context = {
        'app_name': 'Gestion Immobilière YOU IMMO',
        'app_short_name': 'YOU IMMO',
        'user_menus': {},
    }

    if request.user.is_authenticated:
        active_mall = getattr(request, 'active_mall', None)
        context['active_mall'] = active_mall
        context['all_malls'] = getattr(request, 'all_malls', [])

        if request.user.is_superuser:
            allowed_list = ALL_MENU_KEYS
        elif hasattr(request.user, 'profile'):
            allowed_list = request.user.profile.get_allowed_menus()
        else:
            allowed_list = []
        context['user_menus'] = {key: (key in allowed_list) for key in ALL_MENU_KEYS}

        from core.models import Notification
        unread_notifs = list(Notification.objects.filter(user=request.user, is_read=False).order_by('-created_at')[:11])
        if len(unread_notifs) <= 10:
            context['unread_notifications'] = unread_notifs
            context['unread_notifications_count'] = len(unread_notifs)
        else:
            context['unread_notifications'] = unread_notifs[:10]
            context['unread_notifications_count'] = Notification.objects.filter(user=request.user, is_read=False).count()

        if active_mall:
            context['pending_maintenance'] = MaintenanceRequest.objects.filter(
                mall=active_mall,
                status__in=['new', 'in_progress']
            ).count()
            from django.db.models import Q
            from django.utils import timezone
            today = timezone.now().date()
            context['overdue_invoices'] = Invoice.objects.filter(
                shop__mall=active_mall
            ).filter(
                Q(status='overdue') | Q(status='pending', due_date__lt=today)
            ).count()

            # Nombre de baux actifs n'ayant pas encore payé leur loyer ce mois-ci
            active_leases = Lease.objects.filter(
                shop__mall=active_mall,
                status='active'
            ).values_list('shop_id', 'tenant_id')
            paid_pairs = set(
                Invoice.objects.filter(
                    shop__mall=active_mall,
                    invoice_type='rent',
                    status='paid',
                    issue_date__year=today.year,
                    issue_date__month=today.month,
                ).values_list('shop_id', 'tenant_id')
            )
            context['unpaid_month_count'] = sum(
                1 for pair in active_leases if pair not in paid_pairs
            )
        else:
            context['pending_maintenance'] = 0
            context['overdue_invoices'] = 0
            context['unpaid_month_count'] = 0
    else:
        context['active_mall'] = None
        context['all_malls'] = []
        context['pending_maintenance'] = 0
        context['overdue_invoices'] = 0
        context['unpaid_month_count'] = 0

    return context
