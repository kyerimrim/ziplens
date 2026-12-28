"""등기부 1건을 구조화하는 전체 흐름."""

from backend.analysis.registry.cancellation import _states
from backend.analysis.registry.entries import _entries
from backend.analysis.registry.fields import (
    _issued_date,
    _property_address,
    _road_address,
)
from backend.analysis.registry.owners import _owners
from backend.analysis.registry.rights import _lists, _rights
from backend.analysis.registry.sections import _lines, _split
from backend.analysis.registry.summary import _check, _read
from backend.analysis.schemas import RegistryExtraction, RegistryFields
from backend.document.masking import mask_for_review
from backend.document.schemas import ExtractedDocument


def structure_registry(document: ExtractedDocument) -> RegistryExtraction:
    """등기사항증명서 1건에서 주소, 소유자, 권리를 추출한다."""
    # 마스킹은 긴 글에서 느리므로 한 번만 한다.
    masked = mask_for_review(document)
    unreadable = [p.page_number for p in document.pages if not p.readable]
    parts = _split(_lines(document, masked), len(unreadable))
    sections = {"gapgu": parts.gapgu, "eulgu": parts.eulgu}
    entries = {
        gu: _entries(section.lines) if section else []
        for gu, section in sections.items()
    }
    states, unclear = _states(entries, sections)
    summary = _read(parts.summary)
    owners, identifiers = _owners(
        states, parts.gapgu, document, masked, unclear, summary.owners
    )
    rights = _rights(states)
    _check(rights, summary)
    return RegistryExtraction(
        fields=RegistryFields(
            property_address=_property_address(parts),
            road_address=_road_address(parts),
            owners=owners,
            issued_date=_issued_date(parts),
            unreadable_pages=unreadable,
            **_lists(
                rights, sections, entries, parts.with_cancelled, summary.eulgu_empty
            ),
        ),
        owner_identifiers=identifiers,
    )
