"""Password-change primitives shared by the Clasvanta account workflows.

No schema change: successful operations are recorded in Django's existing
admin LogEntry table, in the same transaction as the password update.
"""
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.hashers import check_password
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.views.decorators.debug import sensitive_variables


class LockedPasswordChangeForm(PasswordChangeForm):
    """Validate against the locked user without a side-effecting hash upgrade."""

    @sensitive_variables('old_password')
    def clean_old_password(self):
        old_password = self.cleaned_data['old_password']
        if not check_password(old_password, self.user.password):
            raise ValidationError(
                self.error_messages['password_incorrect'],
                code='password_incorrect',
            )
        return old_password


SELF_CHANGE = 'Clasvanta: password changed by account owner.'
LECTURER_RESET = 'Clasvanta: lecturer password reset by administrator.'


def record_password_change(*, actor, target, event):
    """Store only identity, event and timestamp, never a password or hash."""
    if event not in (SELF_CHANGE, LECTURER_RESET):
        raise ValueError('Unknown password audit event.')
    return LogEntry.objects.create(
        user_id=actor.pk,
        content_type=ContentType.objects.get_for_model(target),
        object_id=str(target.pk),
        object_repr=str(target)[:200],
        action_flag=CHANGE,
        change_message=event,
    )
