from django.db import migrations, models
import django.db.models.deletion


def kapcsolatok_atmasolasa(apps, schema_editor):
    Git = apps.get_model('APP', 'Git')
    db = schema_editor.connection.alias
    for mezo in ('hazicsoport', 'naplocsoport'):
        through = Git._meta.get_field(mezo).remote_field.through
        regi_id = f'regi_{mezo}_id'
        uj_id = f'{mezo}_id'
        kapcsolatok = []
        rekordok = Git.objects.using(db).exclude(**{f'{regi_id}__isnull': True}).values_list('pk', regi_id)
        for git_id, csoport_id in rekordok.iterator():
            kapcsolatok.append(through(git_id=git_id, **{uj_id: csoport_id}))
            if len(kapcsolatok) == 500:
                through.objects.using(db).bulk_create(kapcsolatok)
                kapcsolatok = []
        if kapcsolatok:
            through.objects.using(db).bulk_create(kapcsolatok)


class Migration(migrations.Migration):

    dependencies = [
        ('APP', '0029_git_naplocsoport'),
    ]

    operations = [
        migrations.RenameField(model_name='git', old_name='hazicsoport', new_name='regi_hazicsoport'),
        migrations.RenameField(model_name='git', old_name='naplocsoport', new_name='regi_naplocsoport'),
        migrations.AlterField(
            model_name='git',
            name='regi_hazicsoport',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='APP.hazicsoport'),
        ),
        migrations.AlterField(
            model_name='git',
            name='regi_naplocsoport',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='app_naplo.naplocsoport'),
        ),
        migrations.AddField(
            model_name='git',
            name='hazicsoport',
            field=models.ManyToManyField(blank=True, related_name='tanulok', to='APP.HaziCsoport'),
        ),
        migrations.AddField(
            model_name='git',
            name='naplocsoport',
            field=models.ManyToManyField(blank=True, related_name='tanulok', to='app_naplo.NaploCsoport'),
        ),
        migrations.RunPython(kapcsolatok_atmasolasa),
        migrations.RemoveField(model_name='git', name='regi_hazicsoport'),
        migrations.RemoveField(model_name='git', name='regi_naplocsoport'),
    ]
