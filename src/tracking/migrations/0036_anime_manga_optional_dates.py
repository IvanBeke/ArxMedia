from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tracking', '0035_remove_recurrentimport_last_run')]

    operations = [
        migrations.RemoveField(model_name='animemangaentry', name='source_updated_at'),
        migrations.AlterField(
            model_name='animemangaentry',
            name='created_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='animemangaentry',
            name='updated_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
