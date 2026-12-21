from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from core.models import UserProfile
from core.permissions import ROLE_DEFAULT_MENUS


class CustomMenuPermissionsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('super_admin', 'sa@test.com', 'pass1234')
        UserProfile.objects.create(user=self.admin, role='admin')

    def test_staff_create_with_custom_checked_menus(self):
        client = Client()
        client.force_login(self.admin)

        resp = client.get(reverse('staff_create'))
        self.assertEqual(resp.status_code, 200)

        resp = client.post(reverse('staff_create'), {
            'username': 'agent_loyers',
            'first_name': 'Awa',
            'last_name': 'Ndiaye',
            'email': 'awa@test.com',
            'phone': '771234567',
            'role': 'secretary',
            'password': 'StrongPass123!',
            'confirm_password': 'StrongPass123!',
            'is_active': True,
            'allowed_menus': ['rent_tracker', 'tenants'],
        })
        self.assertEqual(resp.status_code, 302)

        user = User.objects.get(username='agent_loyers')
        self.assertTrue(user.profile.has_custom_menus)
        self.assertEqual(set(user.profile.get_allowed_menus()), {'rent_tracker', 'tenants'})

        # Verify enforcement as agent_loyers
        user_client = Client()
        user_client.force_login(user)

        # Allowed routes
        self.assertEqual(user_client.get(reverse('dashboard')).status_code, 200)
        self.assertEqual(user_client.get(reverse('monthly_rent_tracker')).status_code, 200)
        self.assertEqual(user_client.get(reverse('tenant_list')).status_code, 200)

        # Blocked routes (even though role is 'secretary', these weren't checked)
        for blocked_url in [
            reverse('finance_overview'),
            reverse('maintenance_list'),
            reverse('shop_list'),
            reverse('employee_list'),
            reverse('report_overview'),
            reverse('staff_list'),
        ]:
            blocked_resp = user_client.get(blocked_url)
            self.assertEqual(blocked_resp.status_code, 302, f"Expected redirect for {blocked_url}")

    def test_staff_update_uncheck_all_menus(self):
        usr = User.objects.create_user('limited_user', 'lim@test.com', 'pass1234')
        UserProfile.objects.create(
            user=usr, role='manager', has_custom_menus=True, allowed_menus=['maintenance']
        )

        client = Client()
        client.force_login(self.admin)
        resp = client.post(reverse('staff_update', args=[usr.pk]), {
            'first_name': 'Lim',
            'last_name': 'User',
            'email': 'lim@test.com',
            'phone': '',
            'role': 'manager',
            'password': '',
            'confirm_password': '',
            'is_active': True,
            'allowed_menus': [],
        })
        self.assertEqual(resp.status_code, 302)
        usr.profile.refresh_from_db()
        self.assertTrue(usr.profile.has_custom_menus)
        self.assertEqual(usr.profile.get_allowed_menus(), [])

    def test_legacy_user_uses_role_defaults(self):
        usr = User.objects.create_user('legacy_acc', 'acc@test.com', 'pass1234')
        profile = UserProfile.objects.create(user=usr, role='accountant')
        self.assertFalse(profile.has_custom_menus)
        self.assertEqual(set(profile.get_allowed_menus()), set(ROLE_DEFAULT_MENUS['accountant']))


class RestoreBackupTests(TestCase):
    def test_restore_backup_loads_data_without_user_conflict(self):
        # Create a conflicting local admin user with a different PK than data_backup.json (pk=5)
        local_admin = User.objects.create_superuser('admin', 'local@test.com', 'pass1234')
        UserProfile.objects.create(user=local_admin, role='admin')

        client = Client()
        client.force_login(local_admin)
        resp = client.post(reverse('restore_backup'))
        self.assertEqual(resp.status_code, 302)

        from tenants.models import Mall, Tenant
        self.assertGreater(Tenant.objects.count(), 0)
        self.assertGreater(Mall.objects.count(), 0)
