from datetime import timedelta

from django.db import migrations, models


def populate_expiration_dates(apps, schema_editor):
    UploadedFile = apps.get_model('filepad', 'UploadedFile')
    database = schema_editor.connection.alias

    files = UploadedFile.objects.using(database).filter(
        expires_at__isnull=True
    )

    batch_size = 500
    batch = []

    for uploaded_file in files.iterator(chunk_size=batch_size):
        uploaded_file.expires_at = (
            uploaded_file.uploaded_at + timedelta(hours=720)
        )
        batch.append(uploaded_file)

        if len(batch) >= batch_size:
            UploadedFile.objects.using(database).bulk_update(
                batch, ['expires_at'], batch_size=batch_size
            )
            batch.clear()

    if batch:
        UploadedFile.objects.using(database).bulk_update(
            batch, ['expires_at'], batch_size=batch_size
        )


class Migration(migrations.Migration):

    dependencies = [
        ('filepad', '0003_alter_userspace_lookup_id_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='uploadedfile',
            name='expires_at',
            field=models.DateTimeField(
                blank=True,
                db_index=True,
                null=True
            ),
        ),
        migrations.RunPython(
            populate_expiration_dates,
            migrations.RunPython.noop
        ),
    ]
