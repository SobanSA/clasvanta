from functools import wraps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import logout, update_session_auth_hash
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from .models import User
from .password_security import LockedPasswordChangeForm, SELF_CHANGE, record_password_change


def role_required(*roles):
    def deco(func):
        @login_required
        @wraps(func)
        def wrapped(request, *args, **kwargs):
            user = request.user
            if user.must_change_password:
                return redirect('password_change')
            if not (user.is_superuser or user.role in roles):
                raise PermissionDenied('You cannot access this page.')
            return func(request, *args, **kwargs)
        return wrapped
    return deco


@login_required
def dashboard(request):
    if request.user.must_change_password:
        return redirect('password_change')
    if request.user.is_superuser or request.user.role == 'ADMIN':
        from academics.views import admin_dashboard
        return admin_dashboard(request)
    if request.user.role == 'ACCOUNTS':
        return redirect('students_list')
    if request.user.role == 'LECTURER':
        from attendance.views import lecturer_dashboard
        return lecturer_dashboard(request)
    from academics.views import student_dashboard
    return student_dashboard(request)


@sensitive_post_parameters('old_password', 'new_password1', 'new_password2')
@never_cache
@login_required
@csrf_protect
@require_http_methods(['GET', 'POST'])
@sensitive_variables('form', 'user', 'authenticated_user')
def change_password(request):
    if request.method == 'GET':
        form = LockedPasswordChangeForm(request.user)
        return render(request, 'accounts/change_password.html', {'form': form})

    # The authenticated user was loaded before the lock. A reset could have
    # happened since then. Re-read, compare, validate and write under one lock.
    authenticated_user = request.user
    stale = False
    changed = False
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=authenticated_user.pk).first()
        if (user is None or not user.is_active or
                not constant_time_compare(user.password, authenticated_user.password)):
            stale = True
        else:
            form = LockedPasswordChangeForm(user, request.POST)
            if form.is_valid():
                user = form.save(commit=False)
                user.must_change_password = False
                user.save(update_fields=['password', 'must_change_password'])
                record_password_change(actor=user, target=user, event=SELF_CHANGE)
                changed = True

    if stale:
        logout(request)
        messages.error(request, 'Your account credentials changed. Please sign in again.')
        return redirect('login')
    if changed:
        update_session_auth_hash(request, user)
        messages.success(request, 'Password updated.')
        return redirect('dashboard')
    return render(request, 'accounts/change_password.html', {'form': form})
