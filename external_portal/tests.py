"""Run with config.test_settings (disposable SQLite), not the live database."""
import base64

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from academics.models import StudentProfile
from accounts.models import User
from .crypto import unwrap_key, unseal
from .models import PortalCredential, PortalSettings, ReauthState


@override_settings(DEBUG=False)
class ExternalPortalTests(TestCase):
    PASSWORD = 'clasvanta-test-pass-123'
    KEY = base64.b64encode(bytes(range(32))).decode('ascii')
    URL = 'https://portal.example.edu.pk/login'

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username='super', password=cls.PASSWORD)
        cls.ordinary_admin = User.objects.create_user(username='normal-admin', password=cls.PASSWORD, role='ADMIN')
        cls.accounts = User.objects.create_user(username='accounts', password=cls.PASSWORD, role='ACCOUNTS')
        cls.student = User.objects.create_user(username='S001', password=cls.PASSWORD, role='STUDENT')
        cls.other = User.objects.create_user(username='S002', password=cls.PASSWORD, role='STUDENT')
        cls.lecturer = User.objects.create_user(username='T001', password=cls.PASSWORD, role='LECTURER')
        for user in (cls.student, cls.other):
            StudentProfile.objects.create(user=user, father_name='Example Father', whatsapp_number='+923001234567')

    def setUp(self):
        self.client.force_login(self.admin)
        self.settings_url = reverse('external_portal:settings')
        self.portal_url = reverse('external_portal:portal')

    def post_settings(self, **data):
        defaults = {'action': 'settings', 'display_name': 'University Portal',
                    'portal_url': self.URL, 'enabled': 'on', 'encryption_key': self.KEY,
                    'current_password': self.PASSWORD}
        defaults.update(data)
        return self.client.post(self.settings_url, defaults, secure=True)

    def save_credential(self, account_id='S001', role='STUDENT', **data):
        defaults = {'action': 'save_credential', 'role': role, 'account_id': account_id,
                    'portal_username': 'university-user', 'portal_password': 'university-secret',
                    'current_password': self.PASSWORD}
        defaults.update(data)
        return self.client.post(self.settings_url, defaults, secure=True)

    def configure(self):
        self.assertEqual(self.post_settings().status_code, 302)
        self.assertTrue(PortalSettings.objects.get(pk=1).enabled)

    def test_disabled_by_default_and_direct_url(self):
        self.assertFalse(PortalSettings.objects.get(pk=1).enabled)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.portal_url, secure=True).status_code, 404)

    def test_admin_only_and_https(self):
        for user in (self.ordinary_admin, self.accounts, self.student, self.lecturer):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.settings_url, secure=True).status_code, 403)
            self.assertEqual(self.post_settings().status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.settings_url).status_code, 403)
        self.assertFalse(PortalSettings.objects.get(pk=1).enabled)

    def test_key_wrapped_and_blank_keeps_key(self):
        from django.conf import settings
        self.configure()
        config = PortalSettings.objects.get(pk=1)
        self.assertNotEqual(config.wrapped_key, self.KEY)
        self.assertEqual(unwrap_key(config.wrapped_key, settings.SECRET_KEY), bytes(range(32)))
        first = config.wrapped_key
        self.post_settings(display_name='New Portal', encryption_key='')
        config.refresh_from_db()
        self.assertEqual(config.display_name, 'New Portal')
        self.assertEqual(config.wrapped_key, first)
        response = self.client.get(self.settings_url, secure=True)
        self.assertNotContains(response, self.KEY)
        self.assertNotContains(response, first)

    def test_invalid_url_and_key_rejected(self):
        self.post_settings(portal_url='javascript:alert(1)')
        self.assertFalse(PortalSettings.objects.get(pk=1).enabled)
        self.post_settings(encryption_key='not-a-key')
        self.assertFalse(PortalSettings.objects.get(pk=1).enabled)

    def test_link_only_no_credentials(self):
        self.post_settings(encryption_key='')
        self.client.force_login(self.student)
        response = self.client.get(self.portal_url, secure=True)
        self.assertContains(response, self.URL)
        self.assertContains(response, 'target="_blank"')
        self.assertContains(response, 'No login details have been provided')

    def test_manual_write_encrypted_no_password_change(self):
        from django.conf import settings
        self.configure()
        old_hash = self.student.password
        self.save_credential()
        record = PortalCredential.objects.get(user=self.student)
        self.assertNotIn('university-secret', record.ciphertext)
        self.assertNotIn('university-user', record.ciphertext)
        self.assertIsNone(record.expires_at)
        key = unwrap_key(PortalSettings.objects.get(pk=1).wrapped_key, settings.SECRET_KEY)
        self.assertEqual(unseal(key, self.student.pk, 'STUDENT', self.URL, record.ciphertext),
                         ('university-user', 'university-secret'))
        self.student.refresh_from_db()
        self.assertEqual(self.student.password, old_hash)
        self.save_credential(portal_password='new-external-secret')
        self.assertEqual(PortalCredential.objects.count(), 1)
        response = self.client.get(self.settings_url, secure=True)
        self.assertNotContains(response, 'new-external-secret')
        self.assertNotContains(response, 'university-user')

    def test_reveal_own_only_and_no_cache(self):
        self.configure()
        self.save_credential()
        self.save_credential(account_id='S002', portal_username='other-user', portal_password='other-secret')
        self.client.force_login(self.student)
        response = self.client.get(self.portal_url, secure=True)
        self.assertNotContains(response, 'university-secret')
        self.assertNotContains(response, 'university-user')
        # Follow the relative redirect explicitly over HTTPS. Django's test
        # client may otherwise default the redirected GET to HTTP.
        response = self.client.post(self.portal_url, {'current_password': 'wrong'}, secure=True)
        self.assertRedirects(response, self.portal_url, fetch_redirect_response=False)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(ReauthState.objects.get(user=self.student).failures, 1)
        self.assertEqual(self.client.get(self.portal_url).status_code, 403)
        response = self.client.get(self.portal_url, secure=True)
        self.assertContains(response, 'Password verification failed or temporarily locked.')
        self.assertNotContains(response, 'university-secret')
        self.assertNotContains(response, 'university-user')
        response = self.client.post(self.portal_url, {'current_password': self.PASSWORD, 'user_id': self.other.pk}, secure=True)
        self.assertContains(response, 'university-secret')
        self.assertContains(response, 'university-user')
        self.assertNotContains(response, 'other-secret')
        self.assertIn('no-store', response['Cache-Control'])
        self.assertNotContains(self.client.get(self.portal_url, secure=True), 'university-secret')

    def test_wrong_role_and_csv_atomicity(self):
        self.configure()
        self.save_credential(account_id='T001', role='STUDENT')
        self.assertFalse(PortalCredential.objects.exists())
        raw = b'registration_no,portal_username,portal_password\nS001,u1,p1\nmissing,u2,p2\n'
        self.client.post(self.settings_url, {'action': 'import', 'role': 'STUDENT',
                         'current_password': self.PASSWORD,
                         'credentials_csv': SimpleUploadedFile('credentials.csv', raw)}, secure=True)
        self.assertFalse(PortalCredential.objects.exists())
        raw = b'lecturer_id,portal_username,portal_password\nT001,lecturer-user,lecturer-secret\n'
        self.client.post(self.settings_url, {'action': 'import', 'role': 'LECTURER',
                         'current_password': self.PASSWORD,
                         'credentials_csv': SimpleUploadedFile('credentials.csv', raw)}, secure=True)
        self.client.force_login(self.lecturer)
        response = self.client.post(self.portal_url, {'current_password': self.PASSWORD}, secure=True)
        self.assertContains(response, 'lecturer-secret')

    def test_rotation_and_remove(self):
        self.configure()
        self.save_credential()
        config = PortalSettings.objects.get(pk=1)
        old_key = config.wrapped_key
        self.post_settings(portal_url='https://different.example.edu.pk/login', encryption_key='')
        self.post_settings(encryption_key=base64.b64encode(b'x'*32).decode())
        config.refresh_from_db()
        self.assertEqual(config.portal_url, self.URL)
        self.assertEqual(config.wrapped_key, old_key)
        record = PortalCredential.objects.get(user=self.student)
        self.client.post(self.settings_url, {'action':'remove', 'credential_id':record.pk,
                         'current_password':self.PASSWORD}, secure=True)
        self.assertFalse(PortalCredential.objects.exists())
        self.assertTrue(User.objects.filter(pk=self.student.pk).exists())
        self.post_settings(encryption_key=base64.b64encode(b'x'*32).decode())
        config.refresh_from_db()
        self.assertNotEqual(config.wrapped_key, old_key)

    def test_remove_all_requires_explicit_confirmation(self):
        self.configure()
        self.save_credential()
        data = {'action': 'remove_all', 'current_password': self.PASSWORD, 'confirmation': 'wrong'}
        self.client.post(self.settings_url, data, secure=True)
        self.assertEqual(PortalCredential.objects.count(), 1)
        data['confirmation'] = 'REMOVE ALL'
        self.client.post(self.settings_url, data, secure=True)
        self.assertFalse(PortalCredential.objects.exists())
        self.assertTrue(User.objects.filter(pk=self.student.pk).exists())

    def test_wrong_password_throttles_reveal(self):
        self.configure()
        self.save_credential()
        self.client.force_login(self.student)
        for _ in range(5):
            response = self.client.post(self.portal_url, {'current_password':'wrong'}, secure=True)
            self.assertRedirects(response, self.portal_url, fetch_redirect_response=False)
        state = ReauthState.objects.get(user=self.student)
        self.assertEqual(state.failures, 5)
        self.assertIsNotNone(state.locked_until)
        response = self.client.post(self.portal_url, {'current_password':self.PASSWORD}, secure=True)
        self.assertRedirects(response, self.portal_url, fetch_redirect_response=False)
        self.assertIn('no-store', response['Cache-Control'])
        response = self.client.get(self.portal_url, secure=True)
        self.assertContains(response, 'Password verification failed or temporarily locked.')
        self.assertNotContains(response, 'university-secret')
        self.assertNotContains(response, 'university-user')

    def test_csrf_and_compulsory_password_change(self):
        self.configure()
        self.save_credential()
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.student)
        response = csrf_client.post(self.portal_url, {'current_password': self.PASSWORD}, secure=True)
        self.assertEqual(response.status_code, 403)
        self.student.must_change_password = True
        self.student.save(update_fields=['must_change_password'])
        self.client.force_login(self.student)
        response = self.client.get(self.portal_url, secure=True)
        self.assertRedirects(response, reverse('password_change'), fetch_redirect_response=False)
