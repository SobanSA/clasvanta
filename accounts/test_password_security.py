"""Regression checks for the folded lecturer/password reliability update."""
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.contrib.auth.hashers import make_password
from django.contrib.contenttypes.models import ContentType
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from accounts.password_security import LECTURER_RESET, SELF_CHANGE
from academics.lecturers import RESET_MAX_AGE


class PasswordReliabilityTests(TestCase):
    OLD = 'OriginalLecturer!349'
    NEW = 'NewLecturer!8725'

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('password-admin', password='AdminExample!321')
        cls.other_admin = User.objects.create_user('second-admin', password='AdminExample!321', role='ADMIN')
        cls.teacher = User.objects.create_user('T-Password-1', password=cls.OLD, role='LECTURER')
        cls.other = User.objects.create_user('T-Password-2', password=cls.OLD, role='LECTURER')
        cls.student = User.objects.create_user('S-Password-1', password=cls.OLD, role='STUDENT')

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse('lecturers_manage')
        self.change_url = reverse('password_change')

    def token(self, teacher=None, client=None):
        teacher = teacher or self.teacher
        response = (client or self.client).get(self.url, {'reset': teacher.pk})
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        return response.context['confirmation_token']

    def reset_data(self, token, teacher=None):
        return {'action': 'reset_password', 'lecturer_id': (teacher or self.teacher).pk,
                'confirm': 'yes', 'confirmation_token': token}

    def audit(self, event):
        return LogEntry.objects.filter(content_type=ContentType.objects.get_for_model(User),
                                       object_id=str(self.teacher.pk), change_message=event)

    def assert_original(self):
        self.teacher.refresh_from_db()
        self.assertTrue(self.teacher.check_password(self.OLD))
        self.assertFalse(self.teacher.must_change_password)

    def test_existing_passwords_survive_directory_confirmation_and_edits(self):
        before = self.teacher.password
        other_before = self.other.password
        self.client.get(self.url)
        self.token()
        for data in ({'action': 'update', 'name': 'Updated name'},
                     {'action': 'set_active', 'is_active': '0'},
                     {'action': 'set_active', 'is_active': '1'}):
            data['lecturer_id'] = self.teacher.pk
            self.assertEqual(self.client.post(self.url, data).status_code, 302)
        self.teacher.refresh_from_db(); self.other.refresh_from_db()
        self.assertEqual(self.teacher.password, before)
        self.assertEqual(self.other.password, other_before)
        self.assertTrue(Client().login(username=self.teacher.username, password=self.OLD))
        self.assertFalse(self.audit(LECTURER_RESET).exists())

    def test_legacy_missing_and_forged_confirmations_cannot_reset(self):
        for data, status in (({'action': 'reset_password', 'lecturer_id': self.teacher.pk}, 400),
                             (self.reset_data(''), 409), (self.reset_data('forged'), 409)):
            self.assertEqual(self.client.post(self.url, data).status_code, status)
            self.assert_original()
        self.assertFalse(self.audit(LECTURER_RESET).exists())

    def test_reset_replay_and_two_confirmations_only_one_can_succeed(self):
        old_session = Client()
        self.assertTrue(old_session.login(username=self.teacher.username, password=self.OLD))
        token1, token2 = self.token(), self.token()
        other_hash = self.other.password
        data = self.reset_data(token1)
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 200)
        temp = response.context['temporary_password']
        self.assertIn('no-store', response['Cache-Control'])
        self.assertNotIn(temp, str(dict(self.client.session)))
        self.assertNotContains(self.client.get(self.url), temp)
        self.teacher.refresh_from_db(); self.other.refresh_from_db()
        self.assertTrue(self.teacher.check_password(temp))
        self.assertFalse(self.teacher.check_password(self.OLD))
        self.assertTrue(self.teacher.must_change_password)
        self.assertEqual(self.other.password, other_hash)
        self.assertTrue(self.other.check_password(self.OLD))
        reset_hash = self.teacher.password
        for replay in (data, self.reset_data(token2)):
            blocked = self.client.post(self.url, replay)
            self.assertEqual(blocked.status_code, 409)
            self.assertNotContains(blocked, temp, status_code=409)
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.password, reset_hash)
        self.assertEqual(self.audit(LECTURER_RESET).count(), 1)
        log = self.audit(LECTURER_RESET).get()
        self.assertEqual(log.user_id, self.admin.pk)
        self.assertNotIn(temp, log.change_message + log.object_repr)
        self.assertNotIn(reset_hash, log.change_message + log.object_repr)
        self.assertTrue(old_session.get(reverse('dashboard'))['Location'].startswith(reverse('login')))

    def test_confirmation_bound_to_actor_target_and_expiry(self):
        token = self.token()
        another = Client(); another.force_login(self.other_admin)
        self.assertEqual(another.post(self.url, self.reset_data(token)).status_code, 409)
        self.assertEqual(self.client.post(self.url, self.reset_data(token, self.other)).status_code, 409)
        with patch('django.core.signing.time.time', return_value=1000):
            expired = self.token()
        with patch('django.core.signing.time.time', return_value=1000 + RESET_MAX_AGE + 1):
            self.assertEqual(self.client.post(self.url, self.reset_data(expired)).status_code, 409)
        self.assert_original()
        self.other.refresh_from_db()
        self.assertTrue(self.other.check_password(self.OLD))
        self.assertFalse(self.audit(LECTURER_RESET).exists())

    def test_token_before_teacher_changes_password_cannot_overwrite_it(self):
        token = self.token()
        c = Client(); self.assertTrue(c.login(username=self.teacher.username, password=self.OLD))
        response = c.post(self.change_url, {'old_password': self.OLD,
                                           'new_password1': self.NEW, 'new_password2': self.NEW})
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.teacher.refresh_from_db()
        new_hash = self.teacher.password
        self.assertEqual(self.client.post(self.url, self.reset_data(token)).status_code, 409)
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.password, new_hash)
        self.assertTrue(self.teacher.check_password(self.NEW))
        self.assertFalse(self.audit(LECTURER_RESET).exists())

    def test_reset_then_self_change_keeps_new_password_and_session(self):
        reset = self.client.post(self.url, self.reset_data(self.token()))
        temp = reset.context['temporary_password']
        c = Client(); self.assertTrue(c.login(username=self.teacher.username, password=temp))
        self.assertRedirects(c.get(reverse('dashboard')), self.change_url, fetch_redirect_response=False)
        response = c.post(self.change_url, {'old_password': temp, 'new_password1': self.NEW,
                                           'new_password2': self.NEW})
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.teacher.refresh_from_db()
        self.assertFalse(self.teacher.must_change_password)
        self.assertTrue(self.teacher.check_password(self.NEW))
        self.assertFalse(self.teacher.check_password(temp))
        self.assertEqual(c.session.get('_auth_user_hash'), self.teacher.get_session_auth_hash())
        self.assertTrue(Client().login(username=self.teacher.username, password=self.NEW))
        self.assertEqual(self.audit(SELF_CHANGE).get().user_id, self.teacher.pk)

    def test_invalid_self_change_preserves_exact_hash_and_flag(self):
        before = self.teacher.password
        c = Client(); self.assertTrue(c.login(username=self.teacher.username, password=self.OLD))
        for old, new, confirm in (('bad-password', self.NEW, self.NEW),
                                  (self.OLD, self.NEW, 'different-password'),
                                  (self.OLD, '12345678', '12345678')):
            response = c.post(self.change_url, {'old_password': old, 'new_password1': new,
                                               'new_password2': confirm})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.password, before)
        self.assertFalse(self.teacher.must_change_password)
        self.assertFalse(self.audit(SELF_CHANGE).exists())

    def test_stale_authenticated_request_cannot_overwrite_newer_reset(self):
        c = Client(); self.assertTrue(c.login(username=self.teacher.username, password=self.OLD))
        reset_hash = make_password('ConcurrentReset!348')
        manager = User.objects
        original_lock = manager.select_for_update

        def simulate_reset_before_lock(*args, **kwargs):
            # Deterministically simulate a reset committed after authentication
            # but before the password-change view obtains its row lock.
            manager.filter(pk=self.teacher.pk).update(password=reset_hash, must_change_password=True)
            return original_lock(*args, **kwargs)

        with patch.object(manager, 'select_for_update', side_effect=simulate_reset_before_lock):
            response = c.post(self.change_url, {'old_password': self.OLD, 'new_password1': self.NEW,
                                               'new_password2': self.NEW})
        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.password, reset_hash)
        self.assertTrue(self.teacher.must_change_password)
        self.assertFalse(self.audit(SELF_CHANGE).exists())

    def test_csrf_permissions_and_inactive_account(self):
        token = self.token()
        c = Client(enforce_csrf_checks=True); c.force_login(self.admin)
        self.assertEqual(c.post(self.url, self.reset_data(token)).status_code, 403)
        c = Client(); c.force_login(self.student)
        self.assertEqual(c.get(self.url, {'reset': self.teacher.pk}).status_code, 403)
        self.assertEqual(c.post(self.url, self.reset_data(token)).status_code, 403)
        self.teacher.is_active = False
        self.teacher.save(update_fields=['is_active'])
        self.assertEqual(self.client.post(self.url, self.reset_data(token)).status_code, 409)
        fresh = self.client.post(self.url, self.reset_data(self.token()))
        self.assertEqual(fresh.status_code, 200)
        self.teacher.refresh_from_db()
        self.assertFalse(self.teacher.is_active)
        self.assertTrue(self.teacher.must_change_password)

    def test_privileged_lecturers_cannot_be_reset_using_directory(self):
        self.teacher.is_staff = True
        self.teacher.save(update_fields=['is_staff'])
        self.assertEqual(self.client.get(self.url, {'reset': self.teacher.pk}).status_code, 404)
        self.assertEqual(self.client.post(self.url, self.reset_data('forged')).status_code, 404)
        self.assert_original()

    def test_external_portal_records_are_unchanged_by_reset_and_self_change(self):
        # This tests the External Portal shipped in the GitHub baseline only.
        from external_portal.models import PortalCredential, PortalSettings

        credential = PortalCredential.objects.create(
            user=self.teacher, role='LECTURER', portal_url='https://portal.example.edu.pk/',
            ciphertext='opaque-test-ciphertext',
        )
        before = PortalCredential.objects.filter(pk=credential.pk).values().get()
        settings_before = list(PortalSettings.objects.order_by('pk').values())
        reset = self.client.post(self.url, self.reset_data(self.token()))
        self.assertEqual(reset.status_code, 200)
        temp = reset.context['temporary_password']
        c = Client(); self.assertTrue(c.login(username=self.teacher.username, password=temp))
        response = c.post(self.change_url, {'old_password': temp, 'new_password1': self.NEW,
                                           'new_password2': self.NEW})
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.assertEqual(PortalCredential.objects.filter(pk=credential.pk).values().get(), before)
        self.assertEqual(list(PortalSettings.objects.order_by('pk').values()), settings_before)

    def test_audit_failure_rolls_back_password_reset(self):
        before = self.teacher.password
        token = self.token()
        with patch('academics.lecturers.record_password_change', side_effect=RuntimeError('audit test')):
            with self.assertRaises(RuntimeError):
                self.client.post(self.url, self.reset_data(token))
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.password, before)
        self.assertFalse(self.teacher.must_change_password)
        self.assertFalse(self.audit(LECTURER_RESET).exists())

    def test_student_self_change_remains_supported(self):
        c = Client(); self.assertTrue(c.login(username=self.student.username, password=self.OLD))
        response = c.post(self.change_url, {'old_password': self.OLD, 'new_password1': self.NEW,
                                           'new_password2': self.NEW})
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(self.NEW))
        self.assertFalse(self.student.must_change_password)
