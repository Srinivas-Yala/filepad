from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from filepad.models import UserSpace, UploadedFile, user_directory_path


class UserSpaceModelTests(TestCase):

    def setUp(self):
        self.user_space = UserSpace.objects.create(
            lookup_id="test-lookup-id",
            password_verifier="test-password-verifier"
        )

    def test_vault_uuid_is_generated(self):
        self.assertIsNotNone(self.user_space.vault_uuid)

    def test_each_vault_has_a_unique_uuid(self):
        another_vault = UserSpace.objects.create(
            lookup_id="another-lookup-id",
            password_verifier="another-password-verifier"
        )

        self.assertNotEqual(
            self.user_space.vault_uuid,
            another_vault.vault_uuid
        )

    def test_file_upload_path_uses_vault_uuid(self):
        uploaded_file = UploadedFile(
            user_space=self.user_space
        )

        path = user_directory_path(uploaded_file, "document.pdf")

        expected_path = (
            f"filepad/{self.user_space.vault_uuid}/document.pdf"
        )

        self.assertEqual(path, expected_path)

    def test_deleting_vault_deletes_file_metadata(self):
        uploaded_file = UploadedFile.objects.create(
            user_space=self.user_space,
            file="filepad/test/document.pdf",
            original_filename="document.pdf",
            file_size=1024,
            file_type="application/pdf"
        )

        self.assertEqual(self.user_space.files.count(), 1)

        self.user_space.delete()

        self.assertFalse(
            UploadedFile.objects.filter(id=uploaded_file.id).exists()
        )


class FileExpirationTests(TestCase):

    def setUp(self):
        self.user_space = UserSpace.objects.create(
            lookup_id="expiration-test-vault",
            password_verifier="test-password-verifier"
        )

    def create_file(self, **kwargs):
        defaults = {
            "user_space": self.user_space,
            "file": "filepad/test/document.pdf",
            "original_filename": "document.pdf",
            "file_size": 1024,
            "file_type": "application/pdf",
        }
        defaults.update(kwargs)
        return UploadedFile.objects.create(**defaults)

    @override_settings(FILE_RETENTION_HOURS=720)
    def test_new_file_gets_automatic_expiration(self):
        uploaded_file = self.create_file()

        expected_seconds = 720 * 60 * 60
        actual_seconds = (
            uploaded_file.expires_at - uploaded_file.uploaded_at
        ).total_seconds()

        self.assertAlmostEqual(
            actual_seconds,
            expected_seconds,
            delta=2
        )

    def test_cleanup_selects_expired_files(self):
        expired_file = self.create_file(
            expires_at=timezone.now() - timedelta(hours=1)
        )

        output = StringIO()

        with patch.object(
            UploadedFile, "delete", autospec=True
        ) as mock_delete:
            call_command("cleanup_expired_files", stdout=output)

        self.assertTrue(
            any(
                call.args[0].pk == expired_file.pk
                for call in mock_delete.call_args_list
            )
        )

    @override_settings(FILE_RETENTION_HOURS=720)
    def test_cleanup_selects_expired_legacy_files(self):
        legacy_file = self.create_file()

        UploadedFile.objects.filter(pk=legacy_file.pk).update(
            expires_at=None,
            uploaded_at=timezone.now() - timedelta(days=31)
        )

        output = StringIO()

        with patch.object(
            UploadedFile, "delete", autospec=True
        ) as mock_delete:
            call_command("cleanup_expired_files", stdout=output)

        self.assertTrue(
            any(
                call.args[0].pk == legacy_file.pk
                for call in mock_delete.call_args_list
            )
        )

    def test_cleanup_retains_record_when_deletion_fails(self):
        expired_file = self.create_file(
            expires_at=timezone.now() - timedelta(hours=1)
        )

        output = StringIO()

        with patch.object(
            UploadedFile,
            "delete",
            autospec=True,
            side_effect=OSError("Simulated storage failure")
        ):
            call_command("cleanup_expired_files", stdout=output)

        self.assertTrue(
            UploadedFile.objects.filter(pk=expired_file.pk).exists()
        )
        self.assertIn("Failed: 1", output.getvalue())
    def test_expired_file_download_returns_gone(self):
        from unittest.mock import patch

        from filepad.views import download_file

        expired_file = self.create_file(
            expires_at=timezone.now() - timedelta(hours=1)
        )

        request = RequestFactory().get(
            f"/api/files/{expired_file.pk}/download/"
        )

        with patch(
            "filepad.views.get_authenticated_user_space",
            return_value=self.user_space
        ):
            response = download_file(request, expired_file.pk)

        self.assertEqual(response.status_code, 410)
