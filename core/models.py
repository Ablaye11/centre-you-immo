from django.db import models
from django.contrib.auth.models import User
from core.permissions import ALL_MENU_KEYS, ROLE_DEFAULT_MENUS


class UserProfile(models.Model):
    """Extended user profile with role and granular menu permissions management."""
    ROLE_CHOICES = [
        ('admin', 'Administrateur'),
        ('manager', 'Manager'),
        ('accountant', 'Comptable'),
        ('maintenance', 'Agent de Maintenance'),
        ('secretary', 'Secrétaire'),
        ('employee', 'Employé'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='employee')
    phone = models.CharField(max_length=20, blank=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    has_custom_menus = models.BooleanField(default=False, verbose_name='Permissions personnalisées')
    allowed_menus = models.JSONField(default=list, blank=True, verbose_name='Menus autorisés')

    class Meta:
        verbose_name = 'Profil utilisateur'
        verbose_name_plural = 'Profils utilisateurs'

    def __str__(self):
        return f"{self.user.get_full_name()} ({self.get_role_display()})"

    def get_allowed_menus(self):
        """Return list of allowed menu keys for this user."""
        if self.user.is_superuser:
            return list(ALL_MENU_KEYS)
        if self.has_custom_menus:
            return [m for m in (self.allowed_menus or []) if m in ALL_MENU_KEYS]
        return list(ROLE_DEFAULT_MENUS.get(self.role, []))

    def has_menu_access(self, menu_key):
        """Check whether the user can access a specific menu key."""
        if self.user.is_superuser:
            return True
        return menu_key in self.get_allowed_menus()


class Notification(models.Model):
    """System notifications for users."""
    NOTIF_TYPES = [
        ('info', 'Information'),
        ('warning', 'Avertissement'),
        ('danger', 'Urgent'),
        ('success', 'Succès'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=200)
    message = models.TextField()
    notif_type = models.CharField(max_length=20, choices=NOTIF_TYPES, default='info')
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Notification'
        verbose_name_plural = 'Notifications'

    def __str__(self):
        return self.title
