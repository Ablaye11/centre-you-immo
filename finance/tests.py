import datetime
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.core.management import call_command
from django.utils import timezone

from core.models import UserProfile, Notification
from tenants.models import Mall, Floor, Shop, Tenant, Lease
from finance.models import Invoice, Payment, Expense
from employees.models import Employee, Department
from maintenance.models import MaintenanceRequest
from parking.models import ParkingSpace


class MonthlyRentTrackerAndCleanupTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin_test', 'admin@test.com', 'pass1234')
        UserProfile.objects.create(user=self.admin, role='admin')

        self.secretary = User.objects.create_user('sec_test', 'sec@test.com', 'pass1234')
        UserProfile.objects.create(user=self.secretary, role='secretary')

        self.mall = Mall.objects.create(name='Centre Test', address='Dakar')
        self.floor = Floor.objects.create(mall=self.mall, name='RDC', level=0)
        self.shop = Shop.objects.create(
            mall=self.mall, name='Boutique A1', shop_number='A1',
            category='other', floor=self.floor, surface=25, status='occupied'
        )
        self.tenant = Tenant.objects.create(
            first_name='Moussa', last_name='Diop', phone='771112233'
        )
        today = timezone.now().date()
        self.lease = Lease.objects.create(
            shop=self.shop,
            tenant=self.tenant,
            start_date=today - datetime.timedelta(days=30),
            end_date=today + datetime.timedelta(days=335),
            monthly_rent=150000,
            deposit=300000,
            status='active',
        )

    def test_dashboard_and_tracker_detect_unpaid_without_invoice(self):
        client = Client()
        client.force_login(self.secretary)

        # Dashboard shows 1 unpaid for current month even without an invoice yet
        resp = client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['month_unpaid_count'], 1)
        self.assertEqual(resp.context['month_paid_count'], 0)

        # Tracker unpaid tab shows Moussa Diop
        resp = client.get(reverse('monthly_rent_tracker') + '?status=unpaid')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['unpaid_count'], 1)
        self.assertEqual(len(resp.context['rows']), 1)
        self.assertEqual(resp.context['rows'][0]['status'], 'not_invoiced')

    def test_quick_rent_action_creates_invoice_and_pays(self):
        client = Client()
        client.force_login(self.secretary)
        today = timezone.now().date()
        month_param = today.strftime('%Y-%m')

        resp = client.post(
            reverse('quick_rent_action', args=[self.lease.pk]),
            {'month': month_param, 'action': 'pay', 'payment_method': 'mobile_money', 'notes': 'Wave'},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Invoice.objects.filter(shop=self.shop, status='paid').count(), 1)
        self.assertEqual(Payment.objects.count(), 1)

        # Now tracker unpaid tab should show 0 unpaid
        resp_unpaid = client.get(reverse('monthly_rent_tracker') + '?status=unpaid')
        self.assertEqual(resp_unpaid.context['unpaid_count'], 0)
        self.assertEqual(resp_unpaid.context['paid_count'], 1)

    def test_finance_views_filters_render(self):
        client = Client()
        client.force_login(self.admin)
        for url_name in ('finance_overview', 'invoices_salaries'):
            resp = client.get(reverse(url_name) + '?status=unpaid')
            self.assertEqual(resp.status_code, 200)

    def test_clean_demo_data_keeps_core_entities_and_wipes_demo_records(self):
        today = timezone.now().date()
        inv = Invoice.objects.create(
            invoice_number='FAC-2026-9001',
            tenant=self.tenant,
            shop=self.shop,
            invoice_type='rent',
            amount=150000,
            issue_date=today,
            due_date=today,
            status='paid',
            paid_date=today,
        )
        Payment.objects.create(invoice=inv, amount=150000, payment_date=today, method='cash')
        Expense.objects.create(mall=self.mall, title='Test Depense', category='other', amount=10000, date=today)
        dept = Department.objects.create(name='Securite')
        Employee.objects.create(
            mall=self.mall, first_name='Test', last_name='Emp', phone='770000000',
            department=dept, position='Gardien', hire_date=today, salary=100000
        )
        MaintenanceRequest.objects.create(mall=self.mall, title='Test Panne', description='Desc', zone='rdc')
        ParkingSpace.objects.create(mall=self.mall, space_number='P01', level='RDC')
        Notification.objects.create(user=self.admin, title='Test Notif', message='Hello')

        call_command('clean_demo_data', yes=True, no_backup=True)

        # Kept
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Mall.objects.count(), 1)
        self.assertEqual(Floor.objects.count(), 1)
        self.assertEqual(Shop.objects.count(), 1)
        self.assertEqual(Tenant.objects.count(), 1)
        self.assertEqual(Lease.objects.count(), 1)

        # Deleted
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(Expense.objects.count(), 0)
        self.assertEqual(Employee.objects.count(), 0)
        self.assertEqual(Department.objects.count(), 0)
        self.assertEqual(MaintenanceRequest.objects.count(), 0)
        self.assertEqual(ParkingSpace.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 0)
