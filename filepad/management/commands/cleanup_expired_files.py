import logging
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from filepad.models import UploadedFile

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Delete expired uploaded files from storage and database."

    def handle(self, *args, **options):
        now = timezone.now()

        legacy_cutoff = now - timedelta(
            hours=settings.FILE_RETENTION_HOURS
        )

        expired_files = UploadedFile.objects.filter(
            Q(expires_at__lte=now)
            | Q(
                expires_at__isnull=True,
                uploaded_at__lte=legacy_cutoff
            )
        ).order_by("expires_at", "uploaded_at")

        deleted = 0
        failed = 0

        self.stdout.write(
            f"Checking expired files at {now.isoformat()}"
        )

        for file_obj in expired_files.iterator(chunk_size=200):
            file_id = file_obj.pk

            try:
                filename = file_obj.original_filename

                # Deletes storage first, then the database record.
                file_obj.delete()

                deleted += 1
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Deleted ID {file_id}: {filename}"
                    )
                )

            except Exception:
                failed += 1
                logger.exception(
                    "Failed to delete expired file ID %s",
                    file_id
                )
                self.stderr.write(
                    self.style.ERROR(
                        f"Failed to delete ID {file_id}; "
                        "record retained for retry."
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Cleanup complete. Deleted: {deleted}, Failed: {failed}"
            )
        )
