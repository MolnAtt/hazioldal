from django.db import migrations, models
from django.utils.text import slugify


def git_slugok_feltoltese(apps, schema_editor):
    Git = apps.get_model('APP', 'Git')
    db = schema_editor.connection.alias
    for git in Git.objects.using(db).select_related('user').iterator():
        git.slug = slugify(f'{git.user.last_name} {git.user.first_name}')[:301].rstrip('-_')
        git.save(using=db, update_fields=['slug'])


class Migration(migrations.Migration):
    dependencies = [
        ('APP', '0030_git_csoportok_manytomany'),
    ]

    operations = [
        migrations.AddField(
            model_name='git',
            name='slug',
            field=models.SlugField(blank=True, max_length=301),
        ),
        migrations.RunPython(git_slugok_feltoltese, migrations.RunPython.noop),
    ]
