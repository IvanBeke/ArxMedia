from collections.abc import Callable
from dataclasses import dataclass

from django.utils.translation import gettext as _

from ..import_errors import ImportDomainError, ImportErrorCode
from .providers.anilist import analyze_anilist_snapshot, parse_anilist_snapshot
from .providers.arxmedia import analyze_arxmedia_zip, parse_arxmedia_zip
from .providers.trakt import analyze_trakt_zip, parse_trakt_zip
from .providers.wetrakr import analyze_wetrakr_zip, parse_wetrakr_zip
from .providers.wetrakr_api import analyze_wetrakr_api_snapshot, parse_wetrakr_api_snapshot
from .providers.yamtrack import analyze_yamtrack_csv, parse_yamtrack_csv


@dataclass(frozen=True)
class ImportProviderFunctions:
    analyze_fn: Callable[[bytes], dict]
    parse_fn: Callable[[bytes], object]

    def analyze(self, content: bytes) -> dict:
        return self.analyze_fn(content)

    def parse(self, content: bytes):
        return self.parse_fn(content)


# Per source, one provider per data format.
_PROVIDERS: dict[str, dict[str, ImportProviderFunctions]] = {
    'arxmedia': {'zip': ImportProviderFunctions(analyze_arxmedia_zip, parse_arxmedia_zip)},
    'trakt': {'zip': ImportProviderFunctions(analyze_trakt_zip, parse_trakt_zip)},
    'wetrakr': {
        'zip': ImportProviderFunctions(analyze_wetrakr_zip, parse_wetrakr_zip),
        'json': ImportProviderFunctions(analyze_wetrakr_api_snapshot, parse_wetrakr_api_snapshot),
    },
    'yamtrack': {'csv': ImportProviderFunctions(analyze_yamtrack_csv, parse_yamtrack_csv)},
    'anilist': {'json': ImportProviderFunctions(analyze_anilist_snapshot, parse_anilist_snapshot)},
}


def get_import_provider(source: str, data_format: str) -> ImportProviderFunctions:
    providers = _PROVIDERS.get(source)
    if not providers:
        raise ImportDomainError(
            code=ImportErrorCode.IMPORT_SOURCE_UNSUPPORTED,
            message=_('Unsupported import source: %(source)s') % {'source': source},
        )
    if data_format not in providers:
        raise ImportDomainError(
            code=ImportErrorCode.IMPORT_SOURCE_FORMAT_MISMATCH,
            message=_('format must be %(expected)s for source=%(source)s.')
            % {'expected': ' or '.join(providers), 'source': source},
        )
    return providers[data_format]


def get_import_parser(source: str, data_format: str):
    return get_import_provider(source, data_format).parse_fn
