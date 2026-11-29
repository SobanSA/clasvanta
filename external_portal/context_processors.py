from django.db import OperationalError, ProgrammingError
from .models import PortalSettings
from .validation import approved_url


def portal_navigation(request):
    user = getattr(request, 'user', None)
    if (not user or not user.is_authenticated or not user.is_active or user.is_superuser
            or user.must_change_password or user.role not in ('STUDENT', 'LECTURER')):
        return {}
    try:
        config = PortalSettings.objects.filter(pk=1).only('enabled', 'display_name', 'portal_url').first()
    except (OperationalError, ProgrammingError):
        return {}
    if config and config.enabled and approved_url(config.portal_url):
        return {'external_portal_nav': config.display_name}
    return {}
