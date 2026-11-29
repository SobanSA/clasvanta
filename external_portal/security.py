from datetime import timedelta
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables

from accounts.models import User
from academics.models import StudentProfile
from .models import PortalAudit, ReauthState


def private_view(view):
    @never_cache
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        # Retain same-origin Referer for Django's HTTPS CSRF checks.
        # External anchors individually use rel=noreferrer.
        response['Referrer-Policy'] = 'same-origin'
        response['Content-Security-Policy'] = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'")
        return response
    return wrapped


def access(superadmin=False):
    def decorate(view):
        @private_view
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            user = request.user
            if not user.is_active or not request.is_secure():
                raise PermissionDenied('HTTPS and an active account are required.')
            if user.must_change_password:
                return redirect('password_change')
            if superadmin:
                if not user.is_superuser:
                    raise PermissionDenied('Super administrator access only.')
            else:
                if user.is_superuser or user.role not in ('STUDENT', 'LECTURER'):
                    raise PermissionDenied('Student or lecturer accounts only.')
                if user.role == 'STUDENT':
                    profile = StudentProfile.objects.filter(user=user).first()
                    if not profile:
                        raise PermissionDenied('Student profile required.')
                    if not profile.contact_details_complete:
                        return redirect('student_complete_profile')
            return view(request, *args, **kwargs)
        return wrapped
    return decorate


@sensitive_variables('password', 'user')
def verify_password(request, password):
    """Five failed attempts/15 minutes per account, across sessions. DB row locks serialize."""
    now = timezone.now()
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)
        if (not user.is_active or user.must_change_password or user.role != request.user.role
                or user.is_superuser != request.user.is_superuser
                or user.get_session_auth_hash() != request.user.get_session_auth_hash()):
            return False
        state, _ = ReauthState.objects.get_or_create(user=user)
        if state.locked_until and state.locked_until > now:
            return False
        if not state.window_started_at or now - state.window_started_at >= timedelta(minutes=15):
            state.window_started_at = now
            state.failures = 0
            state.locked_until = None
        if check_password(password, user.password):
            state.failures = 0
            state.window_started_at = None
            state.locked_until = None
            state.save()
            return True
        state.failures += 1
        if state.failures >= 5:
            state.locked_until = now + timedelta(minutes=15)
        state.save()
        PortalAudit.objects.create(actor=user, action='reauth_failed', count=1)
        return False


REAUTH_ERROR = 'Password verification failed or temporarily locked. Try again after 15 minutes if necessary.'
