"""테스트에 쓰는 가상 등기부의 줄."""

from backend.analysis.registry import structure_registry
from backend.analysis.schemas import RegistryExtraction, RegistryFields
from backend.tests.analysis.helpers import make_document

HEADER = "등기사항전부증명서(말소사항 포함) - 집합건물 -"
DISPLAY = "[집합건물] 서울특별시 강남구 가상동 12-3 가상빌라 제2층 제202호"
ADDRESS = "서울특별시 강남구 가상동 12-3 가상빌라 제2층 제202호"
ROAD = "서울특별시 강남구 가상로 12"
TITLE = [
    "【 표 제 부 】 (1동의 건물의 표시)",
    "표시번호 접수 소재지번,건물명칭 및 번호 건물내역 등기원인 및 기타사항",
    "1 2015년3월2일 서울특별시 강남구 가상동 12-3 가상빌라",
    "[도로명주소]",
    ROAD,
    "【 표 제 부 】 (전유부분의 건물의 표시)",
    "1 2015년3월2일 제2층 제202호 철근콘크리트조 59.9㎡",
]
KIM_HOME = "서울특별시 서초구 가상대로 1"
LEE_HOME = "경기도 성남시 분당구 가상길 2"
GAPGU = [
    "1 소유권보존 2015년3월2일 제100호 소유자 김철수 900101-*******",
    KIM_HOME,
    "2 가압류 2021년5월1일 제200호 서울중앙지방법원의 가압류결정 청구금액 금5,000,000원",
    "채권자 박민수",
]
EULGU = [
    "1 근저당권설정 2020년1월2일 제300호 설정계약 채권최고액 금120,000,000원",
    "채무자 김철수 근저당권자 주식회사가상은행 110111-1234567",
    "2 전세권설정 2022년2월2일 제400호 설정계약 전세금 금200,000,000원",
    "전세권자 최지우",
]
ISSUED = "열람일시 : 2026년12월28일 10시20분30초"


def registry_lines(
    gapgu: list[str] | None = GAPGU,
    eulgu: list[str] | None = EULGU,
    summary: list[str] | None = None,
    title: list[str] = TITLE,
    header: str = HEADER,
    display: str | None = DISPLAY,
) -> list[str]:
    """구역을 골라 가상 등기부의 줄을 만든다."""
    lines = [header, *([display] if display else []), *title]
    if gapgu is not None:
        lines += ["【 갑 구 】 (소유권에 관한 사항)", *gapgu]
    if eulgu is not None:
        lines += ["【 을 구 】 (소유권 이외의 권리에 관한 사항)", *eulgu]
    if summary is not None:
        lines += ["주요 등기사항 요약 (참고용)", *summary]
    return [*lines, ISSUED]


def extract(**parts: object) -> RegistryExtraction:
    """가상 등기부를 구조화한다."""
    return structure_registry(make_document("\n".join(registry_lines(**parts))))


def fields_of(**parts: object) -> RegistryFields:
    """가상 등기부의 화면용 결과를 돌려준다."""
    return extract(**parts).fields


def owner_names(fields: RegistryFields) -> list[str]:
    """현재 소유자의 이름을 돌려준다."""
    return [owner.name.value for owner in fields.owners.value]


def statuses(rights: list) -> list[tuple[str, str]]:
    """권리마다 순위번호와 상태를 돌려준다."""
    return [(right.rank_number, right.status.value.value) for right in rights]


def summary_of(
    gapgu: list[str] = (), eulgu: list[str] = (), owner: str = "김철수"
) -> list[str]:
    """요약의 세 항목을 만든다."""
    return [
        "1. 소유지분현황 ( 갑구 )",
        f"{owner} (소유자) 900101-******* 단독소유 {KIM_HOME} 1",
        "2. 소유지분을 제외한 소유권에 관한 사항 ( 갑구 )",
        *(gapgu or ["- 기록사항 없음"]),
        "3. (근)저당권 및 전세권 등 ( 을구 )",
        *(eulgu or ["- 기록사항 없음"]),
    ]
