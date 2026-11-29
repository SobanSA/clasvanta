from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def create_default(apps, schema_editor):
    apps.get_model('external_portal', 'PortalSettings').objects.using(
        schema_editor.connection.alias).get_or_create(pk=1)


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name='PortalSettings', fields=[
            ('id', models.PositiveSmallIntegerField(default=1, editable=False, primary_key=True, serialize=False)),
            ('enabled', models.BooleanField(default=False)),
            ('display_name', models.CharField(default='External Portal', max_length=80)),
            ('description', models.CharField(blank=True, default='', max_length=300)),
            ('portal_url', models.URLField(blank=True, default='', max_length=500)),
            ('student_url', models.URLField(blank=True, default='', max_length=500)),
            ('lecturer_url', models.URLField(blank=True, default='', max_length=500)),
            ('recovery_url', models.URLField(blank=True, default='', max_length=500)),
            ('students_enabled', models.BooleanField(default=True)),
            ('lecturers_enabled', models.BooleanField(default=True)),
            ('credentials_enabled', models.BooleanField(default=False)),
            ('revision', models.PositiveIntegerField(default=0)),
        ], options={'constraints': [models.CheckConstraint(condition=models.Q(id=1), name='ext_portal_singleton')]}),
        migrations.CreateModel(name='PortalCredential', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('role', models.CharField(max_length=10)),
            ('portal_url', models.URLField(max_length=500)),
            ('ciphertext', models.TextField(editable=False)),
            ('expires_at', models.DateTimeField(db_index=True)),
            ('updated_at', models.DateTimeField(auto_now=True)),
            ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='external_portal_credential', to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name='ReauthState', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('failures', models.PositiveSmallIntegerField(default=0)),
            ('window_started_at', models.DateTimeField(blank=True, null=True)),
            ('locked_until', models.DateTimeField(blank=True, null=True)),
            ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name='PortalAudit', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('action', models.CharField(max_length=32)),
            ('count', models.PositiveIntegerField(default=0)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('actor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ('target', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
        ], options={'ordering': ['-created_at', '-pk']}),
        migrations.RunPython(create_default, migrations.RunPython.noop),
    ]
