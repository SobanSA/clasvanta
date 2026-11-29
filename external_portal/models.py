"""Separate, additive models. Intentionally not registered in Django admin."""
from django.conf import settings
from django.db import models
from django.db.models import Q


class PortalSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    enabled = models.BooleanField(default=False)
    display_name = models.CharField(max_length=80, default='External Portal')
    description = models.CharField(max_length=300, blank=True, default='')
    portal_url = models.URLField(max_length=500, blank=True, default='')
    student_url = models.URLField(max_length=500, blank=True, default='')
    lecturer_url = models.URLField(max_length=500, blank=True, default='')
    recovery_url = models.URLField(max_length=500, blank=True, default='')
    students_enabled = models.BooleanField(default=True)
    lecturers_enabled = models.BooleanField(default=True)
    credentials_enabled = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=0)
    wrapped_key = models.TextField(blank=True, default='', editable=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name='ext_portal_singleton')]

    def url_for(self, role):
        if role == 'STUDENT':
            return self.student_url or self.portal_url
        if role == 'LECTURER':
            return self.lecturer_url or self.portal_url
        return ''

    def role_enabled(self, role):
        return self.enabled and ((role == 'STUDENT' and self.students_enabled) or
                                 (role == 'LECTURER' and self.lecturers_enabled))


class PortalCredential(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='external_portal_credential')
    role = models.CharField(max_length=10)
    portal_url = models.URLField(max_length=500)
    ciphertext = models.TextField(editable=False)
    expires_at = models.DateTimeField(db_index=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class ReauthState(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    failures = models.PositiveSmallIntegerField(default=0)
    window_started_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)


class PortalAudit(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                              null=True, blank=True, related_name='+')
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                               null=True, blank=True, related_name='+')
    action = models.CharField(max_length=32)
    count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
