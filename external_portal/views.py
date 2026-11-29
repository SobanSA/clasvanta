"""One super-admin screen and one self-service screen; no remote login/API calls."""
import hmac

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from academics.models import StudentProfile
from accounts.models import User
from .crypto import CredentialUnavailable, parse_key, seal, unseal, unwrap_key, wrap_key
from .csvio import CSVError, MAX_FILE_BYTES, parse_csv
from .models import PortalAudit, PortalCredential, PortalSettings
from .security import access, verify_password, REAUTH_ERROR
from .validation import approved_url, valid_credentials

ROLES = ('STUDENT', 'LECTURER')


class InputError(ValueError):
    pass


@sensitive_variables()
def _save_settings(request, config):
    name = request.POST.get('display_name', '').strip()
    url = request.POST.get('portal_url', '').strip()
    enabled = request.POST.get('enabled') == 'on'
    supplied_key = request.POST.get('encryption_key', '').strip()
    if not name or len(name) > 80:
        raise InputError('Enter a portal name of 1–80 characters.')
    if (url and not approved_url(url)) or (enabled and not url):
        raise InputError('Enter a valid HTTPS login URL for the official portal.')
    existing = PortalCredential.objects.exists()
    if existing and url != config.portal_url:
        raise InputError('Remove existing credentials before changing the login URL.')
    if supplied_key:
        if len(supplied_key) > 100:
            raise InputError('Enter a valid 32-byte Base64 key.')
        key = parse_key(supplied_key)
        if existing:
            # Never strand credentials by replacing the key without notice.
            if not config.wrapped_key or not hmac.compare_digest(key, unwrap_key(config.wrapped_key, settings.SECRET_KEY)):
                raise InputError('Remove existing credentials before replacing the encryption key.')
        else:
            config.wrapped_key = wrap_key(key, settings.SECRET_KEY)
    config.display_name = name
    config.portal_url = url
    config.enabled = enabled
    config.revision += 1
    config.save(update_fields=['display_name', 'portal_url', 'enabled', 'wrapped_key', 'revision'])
    PortalAudit.objects.create(actor=request.user, action='settings_saved')


def _resolve_target(role, identifier):
    # MariaDB collations may match additional spellings; compare casefolded
    # values in Python too. No new accounts, no account-role modifications.
    if role not in ROLES or not identifier or len(identifier) > 150:
        raise InputError('Select a role and enter a valid Clasvanta account ID.')
    found = list(User.objects.select_for_update().filter(
        username__iexact=identifier, role=role, is_active=True, is_superuser=False
    )[:2])
    if len(found) != 1 or found[0].username.casefold() != identifier.casefold():
        raise InputError('No unique active account matches this role and ID.')
    user = found[0]
    if role == 'STUDENT' and not StudentProfile.objects.filter(user=user).exists():
        raise InputError('The account has no student profile.')
    return user


@sensitive_variables()
def _write_credentials(request, config, action):
    if not approved_url(config.portal_url):
        raise InputError('Save the official login URL first.')
    if not config.wrapped_key:
        raise InputError('Save a Base64 encryption key first.')
    key = unwrap_key(config.wrapped_key, settings.SECRET_KEY)
    role = request.POST.get('role', '')
    if role not in ROLES:
        raise InputError('Select Student or Lecturer.')
    if action == 'import':
        upload = request.FILES.get('credentials_csv')
        if not upload or upload.size > MAX_FILE_BYTES:
            raise InputError('Choose a UTF-8 CSV file up to 256 KiB.')
        rows = parse_csv(upload.read(MAX_FILE_BYTES + 1), role)
    else:
        identifier = request.POST.get('account_id', '').strip()
        username = request.POST.get('portal_username', '')
        password = request.POST.get('portal_password', '')
        if not valid_credentials(username, password):
            raise InputError('Enter a valid portal username and password.')
        rows = [(1, identifier, username, password)]
    seen = set()
    for row_number, identifier, username, password in rows:
        try:
            target = _resolve_target(role, identifier)
            if target.pk in seen:
                raise InputError('Duplicate account.')
            seen.add(target.pk)
        except InputError as exc:
            if action == 'import':
                raise InputError(f'CSV row {row_number}: {exc} No credentials were saved.') from None
            raise
        PortalCredential.objects.update_or_create(user=target, defaults={
            'role': role, 'portal_url': config.portal_url,
            'ciphertext': seal(key, target.pk, role, config.portal_url, username, password),
            'expires_at': None,
        })
    PortalAudit.objects.create(actor=request.user, action='credentials_imported' if action == 'import' else 'credential_saved',
                               count=len(rows), target=target if action == 'save_credential' else None)
    return len(rows)


@sensitive_variables()
@sensitive_post_parameters()
@access(superadmin=True)
@require_http_methods(['GET', 'POST'])
def settings_page(request):
    if request.method == 'POST':
        if settings.DEBUG:
            messages.error(request, 'Set production DEBUG=false before managing external credentials.')
            return redirect('external_portal:settings')
        action = request.POST.get('action', '')
        if action not in ('settings', 'save_credential', 'import', 'remove', 'remove_all'):
            messages.error(request, 'Invalid action.')
            return redirect('external_portal:settings')
        password = request.POST.get('current_password', '')
        if not password or len(password) > 4096 or not verify_password(request, password):
            messages.error(request, REAUTH_ERROR)
            return redirect('external_portal:settings')
        try:
            with transaction.atomic():
                config = PortalSettings.objects.select_for_update().get(pk=1)
                if action == 'settings':
                    _save_settings(request, config)
                    result = 'Portal settings saved.'
                elif action in ('save_credential', 'import'):
                    count = _write_credentials(request, config, action)
                    result = f'{count} credential record(s) saved.'
                elif action == 'remove':
                    raw_id = request.POST.get('credential_id', '')
                    if (not raw_id.isascii() or not raw_id.isdigit() or len(raw_id) > 19
                            or int(raw_id) > 2**63 - 1):
                        raise InputError('Invalid credential record.')
                    record = PortalCredential.objects.filter(pk=int(raw_id)).first()
                    if not record:
                        raise InputError('Credential record not found.')
                    PortalAudit.objects.create(actor=request.user, target_id=record.user_id, action='credential_removed', count=1)
                    record.delete()
                    result = 'External credentials removed. Clasvanta account unchanged.'
                else:
                    if request.POST.get('confirmation') != 'REMOVE ALL':
                        raise InputError('Type REMOVE ALL exactly to remove all saved external credentials.')
                    count, _ = PortalCredential.objects.all().delete()
                    PortalAudit.objects.create(actor=request.user, action='credentials_removed', count=count)
                    result = f'{count} external credential record(s) removed. Clasvanta accounts unchanged.'
            messages.success(request, result)
        except (InputError, CSVError, CredentialUnavailable) as exc:
            messages.error(request, str(exc))
        return redirect('external_portal:settings')
    config = PortalSettings.objects.get(pk=1)
    query = request.GET.get('q', '').strip()[:150]
    # Never load ciphertext or wrapped key into an admin template. Only display metadata.
    records = PortalCredential.objects.select_related('user').only(
        'id', 'user', 'user__username', 'user__first_name', 'user__last_name', 'role', 'updated_at'
    ).order_by('role', 'user__username', 'pk')
    if query:
        records = records.filter(Q(user__username__icontains=query) | Q(user__first_name__icontains=query) | Q(user__last_name__icontains=query))
    page = Paginator(records, 50).get_page(request.GET.get('page'))
    return render(request, 'external_portal/settings.html', {
        'portal_name': config.display_name, 'portal_url': config.portal_url,
        'enabled': config.enabled, 'key_set': bool(config.wrapped_key),
        'page': page, 'query': query,
        'student_count': PortalCredential.objects.filter(role='STUDENT').count(),
        'lecturer_count': PortalCredential.objects.filter(role='LECTURER').count(),
    })


def _own_record(user, config):
    # No user ID accepted from GET/POST. Existing rows from the old installer
    # cannot be revealed under the new wrapped-key scheme until reimported.
    return PortalCredential.objects.filter(user_id=user.pk, role=user.role, portal_url=config.portal_url).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    ).first()


@sensitive_variables()
@sensitive_post_parameters()
@access()
@require_http_methods(['GET', 'POST'])
def portal(request):
    config = PortalSettings.objects.get(pk=1)
    if not config.enabled or not approved_url(config.portal_url):
        raise Http404('External portal is disabled.')
    record = _own_record(request.user, config) if config.wrapped_key and not settings.DEBUG else None
    context = {'portal_name': config.display_name, 'portal_url': config.portal_url, 'has_credentials': bool(record)}
    if request.method == 'POST':
        if not record:
            messages.error(request, 'No external credentials are available.')
            return redirect('external_portal:portal')
        password = request.POST.get('current_password', '')
        if not password or len(password) > 4096 or not verify_password(request, password):
            messages.error(request, REAUTH_ERROR)
            return redirect('external_portal:portal')
        try:
            with transaction.atomic():
                fresh = PortalSettings.objects.select_for_update().get(pk=1)
                if not fresh.enabled or fresh.portal_url != config.portal_url or not approved_url(fresh.portal_url):
                    raise CredentialUnavailable('Portal settings have changed. Reopen the page.')
                record = _own_record(request.user, fresh)
                if not record:
                    raise CredentialUnavailable('Credentials are no longer available.')
                key = unwrap_key(fresh.wrapped_key, settings.SECRET_KEY)
                pair = unseal(key, request.user.pk, request.user.role, fresh.portal_url, record.ciphertext)
                PortalAudit.objects.create(actor=request.user, target=request.user, action='credential_revealed', count=1)
            context['credential_pair'] = pair
        except CredentialUnavailable as exc:
            messages.error(request, str(exc))
            return redirect('external_portal:portal')
    return render(request, 'external_portal/portal.html', context)
