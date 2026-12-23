from django.utils import translation
from django.utils.translation import gettext as _

from ..choices import DataImportMode, DataTransferJobType
from ..import_config import expected_formats_for_source, source_requires_confirmation
from ..import_errors import ImportDomainError, ImportErrorCode
from ..import_state_machine import confirm as confirm_transition
from ..import_state_machine import fail, finish_prepare, start_prepare
from ..models import DataTransferJob
from .provider_registry import get_import_provider


class PrepareImportCommand:
    def __init__(self, job_id: int):
        self.job_id = job_id

    def execute(self) -> dict[str, str]:
        job = DataTransferJob.objects.select_related('user').get(id=self.job_id)
        with translation.override(job.user.language):
            return self._prepare(job)

    def _prepare(self, job: DataTransferJob) -> dict[str, str]:
        start_prepare(job)
        try:
            content = job.input_file.read() if job.input_file else b''
            provider = get_import_provider(job.source, job.data_format)
            report = provider.analyze(content)
            finish_prepare(job, report)
            return {'status': job.status}
        except Exception as exc:
            message = getattr(exc, 'message', None) or str(exc) or exc.__class__.__name__
            fail(job, message)
            return {'status': job.status}


class ConfirmImportCommand:
    def __init__(self, job: DataTransferJob, import_mode: str):
        self.job = job
        self.import_mode = import_mode

    def execute(self):
        self._validate_job_type()
        self._validate_source()
        self._validate_import_mode()

        overwrite_existing = self.import_mode in (DataImportMode.UPDATE_EXISTING, DataImportMode.MIRROR_IMPORTED_SET)
        confirm_transition(self.job, self.import_mode, overwrite_existing)

    def _validate_job_type(self):
        if self.job.job_type == DataTransferJobType.IMPORT:
            return
        raise ImportDomainError(
            code=ImportErrorCode.IMPORT_CONFIRM_NOT_ALLOWED,
            message=_('Only import jobs can be confirmed.'),
        )

    def _validate_source(self):
        expected_formats = expected_formats_for_source(self.job.source)
        if expected_formats is None:
            raise ImportDomainError(
                code=ImportErrorCode.IMPORT_SOURCE_UNSUPPORTED,
                message=_('Import source is not supported.'),
            )
        if self.job.data_format not in expected_formats:
            raise ImportDomainError(
                code=ImportErrorCode.IMPORT_SOURCE_FORMAT_MISMATCH,
                message=_('Import source and format do not match.'),
            )
        if not source_requires_confirmation(self.job.source):
            raise ImportDomainError(
                code=ImportErrorCode.IMPORT_CONFIRM_NOT_ALLOWED,
                message=_('Import source does not support confirmation.'),
            )

    def _validate_import_mode(self):
        if self.import_mode not in DataImportMode.values:
            raise ImportDomainError(
                code=ImportErrorCode.IMPORT_MODE_INVALID,
                message=_('import_mode must be new_items, update_existing, or mirror_imported_set'),
                field='import_mode',
            )
