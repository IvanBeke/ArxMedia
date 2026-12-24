from dataclasses import dataclass
from typing import NoReturn

from rest_framework.exceptions import ValidationError


class ImportErrorCode:
    IMPORT_JOB_NOT_FOUND = 'IMPORT_JOB_NOT_FOUND'
    IMPORT_CONFIRM_NOT_ALLOWED = 'IMPORT_CONFIRM_NOT_ALLOWED'
    IMPORT_NOT_READY = 'IMPORT_NOT_READY'
    IMPORT_MODE_INVALID = 'IMPORT_MODE_INVALID'
    IMPORT_SOURCE_UNSUPPORTED = 'IMPORT_SOURCE_UNSUPPORTED'
    IMPORT_SOURCE_FORMAT_MISMATCH = 'IMPORT_SOURCE_FORMAT_MISMATCH'
    IMPORT_INVALID_STATE_TRANSITION = 'IMPORT_INVALID_STATE_TRANSITION'
    IMPORT_CANCEL_NOT_ALLOWED = 'IMPORT_CANCEL_NOT_ALLOWED'


class WetrakrErrorCode:
    WETRAKR_NOT_CONFIGURED = 'WETRAKR_NOT_CONFIGURED'
    WETRAKR_NOT_CONNECTED = 'WETRAKR_NOT_CONNECTED'
    WETRAKR_SYNC_BUSY = 'WETRAKR_SYNC_BUSY'


class AniListErrorCode:
    ANILIST_NOT_CONFIGURED = 'ANILIST_NOT_CONFIGURED'
    ANILIST_NOT_CONNECTED = 'ANILIST_NOT_CONNECTED'
    ANILIST_SYNC_BUSY = 'ANILIST_SYNC_BUSY'
    ANILIST_RATE_LIMITED = 'ANILIST_RATE_LIMITED'


@dataclass
class ImportDomainError(Exception):
    code: str
    message: str
    field: str = 'job'


def raise_import_validation_error(error: ImportDomainError) -> NoReturn:
    raise ValidationError({'error_code': error.code, error.field: error.message})
