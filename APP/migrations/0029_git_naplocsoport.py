from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('APP', '0028_git_hazicsoport'),
        ('app_naplo', '0008_naplocsoport_dolgozat_naplocsoport_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='git',
            name='naplocsoport',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='tanulok', to='app_naplo.naplocsoport'),
        ),
    ]
