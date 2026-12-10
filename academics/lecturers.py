"""Admin-facing lecturer directory and account lifecycle (no student data changes)."""
import logging

from django.contrib import messages
from django.contrib.auth.hashers import check_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_http_methods

from accounts.models import User
from accounts.password_security import LECTURER_RESET, record_password_change
from accounts.views import role_required
from .imports import _password
from .models import AcademicTerm, ClassSubject


RESET_SALT = 'clasvanta.lecturer-password-reset.v1'
RESET_MAX_AGE = 600
logger = logging.getLogger(__name__)


def _target(raw_id, *, lock=False):
    try:
        pk = int(raw_id)
        if pk <= 0 or pk > 2**63 - 1:
            raise ValueError
    except (TypeError, ValueError):
        raise Http404('Lecturer not found.') from None
    qs = User.objects.select_for_update() if lock else User.objects.all()
    return get_object_or_404(qs, pk=pk, role=User.Role.LECTURER,
                             is_superuser=False, is_staff=False)


@sensitive_variables('teacher', 'state')
def _reset_payload(actor, teacher):
    state = salted_hmac(
        RESET_SALT,
        '\0'.join((teacher.password, teacher.username, str(teacher.is_active),
                   str(teacher.must_change_password))),
        algorithm='sha256',
    ).hexdigest()
    return {'actor': actor.pk, 'target': teacher.pk, 'state': state}


def _confirmation(request, teacher):
    token = signing.dumps(_reset_payload(request.user, teacher), salt=RESET_SALT)
    return render(request, 'academics/lecturer_password.html', {
        'teacher': teacher, 'confirmation_token': token,
    })


def _reset_error(request, teacher, *, reason, status):
    # Fixed reason codes and IDs only; never log submitted tokens or secrets.
    logger.warning('Lecturer password reset blocked: actor_id=%s target_id=%s reason=%s',
                   request.user.pk, teacher.pk, reason)
    return render(request, 'academics/lecturer_password.html', {
        'teacher': teacher,
        'reset_error': ('Please review a fresh confirmation before resetting this password.'
                        if status == 400 else
                        'This confirmation has expired, was already used, or the account changed. No password was changed by this request.'),
    }, status=status)


@sensitive_variables('temporary', 'token', 'payload', 'teacher')
def _reset_password(request):
    # Resolve the target first; never reset a student, administrator or staff account.
    teacher = _target(request.POST.get('lecturer_id'))
    if request.POST.get('confirm') != 'yes':
        return _reset_error(request, teacher, reason='unconfirmed', status=400)
    token = request.POST.get('confirmation_token', '')
    try:
        if len(token) > 4096:
            raise signing.BadSignature('Invalid confirmation.')
        payload = signing.loads(token, salt=RESET_SALT, max_age=RESET_MAX_AGE)
    except signing.BadSignature:
        return _reset_error(request, teacher, reason='invalid_or_expired', status=409)

    with transaction.atomic():
        teacher = _target(request.POST.get('lecturer_id'), lock=True)
        if payload != _reset_payload(request.user, teacher):
            return _reset_error(request, teacher, reason='stale_or_mismatched', status=409)
        temporary = _password()
        while check_password(temporary, teacher.password):
            temporary = _password()
        teacher.set_password(temporary)
        teacher.must_change_password = True
        teacher.save(update_fields=['password', 'must_change_password'])
        record_password_change(actor=request.user, target=teacher, event=LECTURER_RESET)

    # The new password exists only in the successful non-cacheable response.
    return render(request, 'academics/lecturer_password.html', {
        'teacher': teacher, 'temporary_password': temporary,
    })


@never_cache
@role_required('ADMIN')
@csrf_protect
@require_http_methods(['GET', 'POST'])
@sensitive_variables('password', 'teacher')
def lecturers_manage(request):
    """Lecturer username is the teacher ID (already used by academic CSV imports)."""
    # Do not redisplay temporary passwords left in this browser's old session.
    request.session.pop('lecturer_once_password', None)
    if request.method == 'GET' and 'reset' in request.GET:
        return _confirmation(request, _target(request.GET.get('reset')))

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'reset_password':
            return _reset_password(request)
        try:
            with transaction.atomic():
                if action == 'create':
                    teacher_id = request.POST.get('teacher_id', '').strip()
                    name = request.POST.get('name', '').strip()
                    if not teacher_id or not name:
                        raise ValidationError('Teacher ID and name are required.')
                    if User.objects.filter(username__iexact=teacher_id).exists():
                        raise ValidationError('That teacher ID already belongs to a user.')
                    password = _password()
                    teacher = User(username=teacher_id, first_name=name,
                                   role='LECTURER', is_active=True, must_change_password=True)
                    teacher.set_password(password)
                    teacher.full_clean()
                    teacher.save()
                elif action in ('set_active', 'update'):
                    teacher = get_object_or_404(User.objects.select_for_update(),
                                                pk=int(request.POST['lecturer_id']), role='LECTURER')
                    if action == 'set_active':
                        teacher.is_active = request.POST.get('is_active') == '1'
                        teacher.save(update_fields=['is_active'])
                        messages.success(request, 'Lecturer status updated.')
                    else:
                        name = request.POST.get('name', '').strip()
                        if not name:
                            raise ValidationError('Teacher name is required.')
                        teacher.first_name, teacher.last_name = name, ''
                        teacher.full_clean()
                        teacher.save(update_fields=['first_name', 'last_name'])
                        messages.success(request, 'Lecturer name updated.')
                else:
                    raise ValidationError('Unknown lecturer action.')
            if action == 'create':
                return render(request, 'academics/lecturer_password.html', {
                    'teacher': teacher, 'temporary_password': password, 'created': True,
                })
            return redirect('lecturers_manage')
        except (ValueError, ValidationError, IntegrityError, KeyError) as exc:
            messages.error(request, f'Could not update lecturer: {exc}')

    active = AcademicTerm.objects.filter(is_active=True).first()
    search = request.GET.get('q', '').strip()[:80]
    teachers = User.objects.filter(role='LECTURER').order_by('first_name', 'username')
    if search:
        teachers = teachers.filter(Q(username__icontains=search) | Q(first_name__icontains=search) |
                                   Q(last_name__icontains=search))
    teacher_rows = []
    assignments = ClassSubject.objects.select_related('subject', 'lecturer', 'class_group__term').prefetch_related(
        'class_groups', 'weekly_schedules'
    ).filter(class_group__term=active) if active else ClassSubject.objects.none()
    by_teacher = {}
    for offering in assignments:
        by_teacher.setdefault(offering.lecturer_id, []).append(offering)
    for teacher in teachers:
        sections = by_teacher.get(teacher.pk, [])
        teacher_rows.append({'teacher': teacher, 'sections': sections,
                             'section_count': len(sections),
                             'merged_count': sum(section.class_count > 1 for section in sections)})
    return render(request, 'academics/lecturers.html', {
        'rows': teacher_rows, 'search': search, 'active_term': active,
        'total': User.objects.filter(role='LECTURER').count(),
        'active_count': User.objects.filter(role='LECTURER', is_active=True).count(),
    })
