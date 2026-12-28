"""주소 문자열을 요소로 나눈다. 비교용 사본에서만 표기를 통일한다 (R6~R8)."""

import re
import unicodedata
from typing import NamedTuple

# (정식 이름, 붙여 써도 되는 표기, 뒤에 공백이 있어야 하는 약칭)
_SIDO = (
    ("서울특별시", "서울특별시|서울시", "서울"),
    ("부산광역시", "부산광역시|부산시", "부산"),
    ("대구광역시", "대구광역시|대구시", "대구"),
    ("인천광역시", "인천광역시|인천시", "인천"),
    ("광주광역시", "광주광역시", "광주"),
    ("대전광역시", "대전광역시|대전시", "대전"),
    ("울산광역시", "울산광역시|울산시", "울산"),
    ("세종특별자치시", "세종특별자치시|세종시", "세종"),
    ("경기도", "경기도", "경기"),
    ("강원특별자치도", "강원특별자치도|강원도", "강원"),
    ("충청북도", "충청북도", "충북"),
    ("충청남도", "충청남도", "충남"),
    ("전북특별자치도", "전북특별자치도|전라북도", "전북"),
    ("전라남도", "전라남도", "전남"),
    ("경상북도", "경상북도", "경북"),
    ("경상남도", "경상남도", "경남"),
    ("제주특별자치도", "제주특별자치도|제주도", "제주"),
)
_SIDO_PATTERNS = [
    (name, re.compile(rf"\s*(?:{long}|{short}(?=\s|$))")) for name, long, short in _SIDO
]
# 번지 뒤에 동·층·호가 오면 번지가 아니다.
_NOT_LOT = r"(?!\d|\s*(?:동|층|호|-))"
_LOT = re.compile(
    r"(?<=[가-힣\d·][동리가])\s*(산)?\s*(\d+)(?:\s*-\s*(\d+))?"
    rf"{_NOT_LOT}(?:\s*번지)?"
)
_MORE_LOT = re.compile(rf"\s*,\s*(?:산\s*)?\d+(?:\s*-\s*\d+)?{_NOT_LOT}")
_MANY_LOTS = re.compile(r"외\s*\d+\s*필지")
# '을지로3가'의 '로3'은 도로명이 아니다.
_ROAD = re.compile(
    r"([가-힣\d·.]*[로길](?:\s*\d+번?[가-힣]?길)?)\s*(지하)?\s*(\d+)"
    r"(?:\s*-\s*(\d+))?(?!\d|가|\s*(?:동|층|호|번|-))"
)
_BASEMENT = r"(지하|지|B|b|비)?"
_DONG = re.compile(
    r"(?<![가-힣A-Za-z\d])제?\s*([A-Za-z]?\d+|[A-Za-z가-힣])\s*동(?![가-힣])"
)
_FLOOR = re.compile(rf"{_BASEMENT}\s*(\d+)\s*층|(지하?)\s*층")
_HO = re.compile(rf"(?<![A-Za-z\d]){_BASEMENT}\s*(\d+(?:-\d+)?|[A-Za-z]\d+)\s*호")
# 구 앞의 시처럼 붙여 쓴 시·군·구를 나눈다.
_GLUED = re.compile(r".+?[시군구](?=.{2,}|$)|.+$")


class Address(NamedTuple):
    """비교용으로 나눈 주소. system은 '지번', '도로명', None(식별 불가)이다."""

    system: str | None = None
    many_lots: bool = False
    sido: str | None = None
    # 시·도를 뺀 지역 글에서 공백을 없앤 것
    region: str = ""
    sigungu: tuple[str, ...] = ()
    eupmyeon: tuple[str, ...] = ()
    dongri: tuple[str, ...] = ()
    road: str = ""
    # 산 또는 지하
    special: bool = False
    main: int | None = None
    sub: int | None = None
    dong: tuple[str, ...] = ()
    floor: tuple[str, ...] = ()
    ho: tuple[str, ...] = ()


def parse(value: str) -> Address:
    text = unicodedata.normalize("NFKC", value)
    text = re.sub(r"\([^()]*\)", " ", text)
    sido = None
    for name, pattern in _SIDO_PATTERNS:
        if match := pattern.match(text):
            sido, text = name, text[match.end() :]
            break
    lots, roads = list(_LOT.finditer(text)), list(_ROAD.finditer(text))
    if bool(lots) == bool(roads):
        return Address()
    found = (lots or roads)[0]
    region = text[: found.start()]
    groups = found.groups()
    special, main, sub = groups[-3:]
    buckets: dict[str, list[str]] = {"sigungu": [], "eupmyeon": [], "dongri": []}
    for token in region.split():
        for part in _GLUED.findall(token):
            kind = {"시": "sigungu", "군": "sigungu", "구": "sigungu"}
            kind |= {"읍": "eupmyeon", "면": "eupmyeon"}
            buckets[kind.get(part[-1], "dongri")].append(part)
    rest = text[found.end() :]
    return Address(
        system="지번" if lots else "도로명",
        many_lots=len(lots or roads) > 1
        or bool(_MANY_LOTS.search(text) or (lots and _MORE_LOT.match(rest))),
        sido=sido,
        region="".join(region.split()),
        road="" if lots else "".join(groups[0].split()),
        special=bool(special),
        main=int(main),
        sub=None if sub is None else int(sub),
        dong=tuple(_DONG.findall(rest)),
        floor=tuple(
            "B1" if bare else f"{'B' if basement else ''}{int(number)}"
            for basement, number, bare in _FLOOR.findall(rest)
        ),
        ho=tuple(
            f"{'B' if basement else ''}{number.upper()}"
            for basement, number in _HO.findall(rest)
        ),
        **{key: tuple(parts) for key, parts in buckets.items()},
    )
