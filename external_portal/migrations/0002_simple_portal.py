from django.db import migrations, models


def disable_previous_configuration(apps, schema_editor):
    # On a fresh install this is already disabled. A deployment of the earlier
    # installer must be reviewed before publishing the revised single URL.
    apps.get_model('external_portal', 'PortalSettings').objects.using(
        schema_editor.connection.alias).filter(pk=1).update(enabled=False)


class Migration(migrations.Migration):
    dependencies = [('external_portal', '0001_initial')]
    operations = [
        migrations.AddField(model_name='portalsettings', name='wrapped_key',
                            field=models.TextField(blank=True, default='', editable=False)),
        migrations.AlterField(model_name='portalcredential', name='expires_at',
                              field=models.DateTimeField(blank=True, null=True, db_index=True)),
        migrations.RunPython(disable_previous_configuration, migrations.RunPython.noop),
    ]
