"""특약의 위험 표현을 찾는 규칙 8개 (R5). 문자열만 받는다."""

import re
import unicodedata

from backend.law.statutes import ACT, CIVIL, DECREE

# 규칙 표의 순서가 신호의 순서다. 값은 근거 조문이다.
ARTICLES: dict[str, list[tuple[str, str]]] = {
    "TERM_REGISTRATION": [(ACT, "제3조"), (ACT, "제3조의2"), (ACT, "제10조")],
    "TERM_DEPOSIT_RETURN": [(ACT, "제4조"), (ACT, "제10조")],
    "TERM_RENEWAL": [(ACT, "제6조의3"), (ACT, "제10조")],
    "TERM_PERIOD": [(ACT, "제4조"), (ACT, "제10조")],
    "TERM_RENT_INCREASE": [(ACT, "제7조"), (ACT, "제10조"), (DECREE, "제8조")],
    "TERM_TERMINATION": [(CIVIL, "제640조"), (CIVIL, "제652조")],
    "TERM_REPAIR": [(CIVIL, "제623조")],
    "TERM_REIMBURSEMENT": [
        (CIVIL, "제626조"),
        (CIVIL, "제646조"),
        (CIVIL, "제652조"),
    ],
}

# 숫자 사이의 마침표로는 문장을 나누지 않는다.
_SENTENCE = re.compile(r"(?<!\d)\.|\.(?!\d)|[;\n。]")
# 제한을 부정하는 말은 지우고 본다.
_NEGATED = re.compile(
    r"(?:(?:제한|금지|포기|배제|인상|증액|방해|거부)(?:하|되)?지(?:는|도)?(?:않|아니)"
    r"|해지(?:하지(?:않|아니|못)|할수없))"
)
# 사이 글자 수에 상한을 두어 긴 입력에서도 되돌아가며 읽는 양이 늘지 않게 한다.
_GAP = r"[^,]{0,60}?"
_NO = (
    r"(?:하지(?:않|아니|못|말)|할수없|금지|불가|제한|포기|배제|않기로|아니하기로"
    r"|못한다|안한다|안함)"
)
_REG = r"(?:전입|주민등록|확정일자)"


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text) is not None


def _registration(s: str) -> bool:
    return (
        _has(rf"{_REG}{_GAP}(?:{_NO}|미룬|미루|미뤄|연기|유예|보류)", s)
        or _has(
            rf"{_REG}(?:신고)?(?:는|은|를|을)?{_GAP}(?:이후|다음날|뒤|지난후)(?:에|로)?"
            r"(?:한다|하기|하여야|해야|신고|받)",
            s,
        )
        or _has(
            rf"(?:대출|잔금|근저당|말소|다음날){_GAP}(?:후|이후|뒤|까지)(?:에|부터)?{_REG}",
            s,
        )
    )


def _deposit_return(s: str) -> bool:
    if not (
        _has("보증금|전세금", s) and _has("반환|돌려|내주|내준|내어주|내어준|지급", s)
    ):
        return False
    if not _has("반환|돌려|내주|내준|내어주|내어준|임대인[^,]{0,30}지급", s):
        return False
    return _has(
        r"(?:새로운?|신규|다음|후속|후임)(?:의)?(?:임차인|세입자)"
        rf"{_GAP}(?:후|뒤|때|면|야|까지|받아|받은|구해|구한|입주|계약|조건)",
        s,
    ) or _has(
        rf"(?:매매|매각|팔린|팔리|대출|임차인이구해){_GAP}(?:후|뒤|때|면|야|받아|받은|조건)",
        s,
    )


def _renewal(s: str) -> bool:
    return _has(
        r"갱신(?:요구|청구|을?요청|을요구)(?:권)?"
        rf"{_GAP}(?:{_NO}|행사하지|인정하지|하지않)",
        s,
    )


def _period(s: str) -> bool:
    return _has(
        r"(?:2년|이년|최단(?:존속)?기간|법정(?:임대차)?기간)"
        rf"{_GAP}(?:주장(?:하지(?:않|못|아니|말)|할수없|을?포기|불가)"
        r"|요구하지(?:않|못|아니)|요구할수없|포기|배제)",
        s,
    )


def _rent_increase(s: str) -> bool:
    if not (
        _has("차임|월세|임대료|보증금|전세금", s)
        and _has("인상|증액|올리|올린|올릴|올려|올림|상향", s)
    ):
        return False
    if _has("언제든|임의로|수시로|일방적", s):
        return True
    ratios = [float(n) for n in re.findall(r"(\d+(?:\.\d+)?)(?:%|퍼센트|프로)", s)]
    ratios += [
        float(part) / float(whole) * 100
        for whole, part in re.findall(r"(\d+)분의(\d+(?:\.\d+)?)", s)
        if float(whole)
    ]
    return any(ratio > 5 for ratio in ratios)


def _termination(s: str) -> bool:
    if not (
        _has("차임|월세|임대료", s)
        and _has("연체|미납|밀리|밀릴|밀린|지체", s)
        and _has("해지|퇴거|명도|내보|인도|비워", s)
    ):
        return False
    return not _has(r"(?:[2-9]|\d{2,}|두|세)(?:기|회|번|개월|달|차례)", s)


def _repair(s: str) -> bool:
    if not _has("수선|수리|보수|고장|파손", s) or _has(
        "고의|과실|부주의|소모품|귀책", s
    ):
        return False
    tenant = r"(?:임차인|세입자)"
    charge = r"(?:부담|책임|비용으로|한다)"
    if not (
        _has(rf"{tenant}{_GAP}{charge}", s)
        or _has(rf"(?:수선|수리|보수){_GAP}{tenant}", s)
    ):
        return False
    return _has("모든|모두|일체|전부|전적|불문|관계없이|상관없이", s) or _has(
        r"^(?:(?:주택|건물|목적물)의?)?(?:수선|수리)(?:비|비용|의무)?(?:는|은)", s
    )


def _reimbursement(s: str) -> bool:
    return _has(
        rf"(?:필요비|유익비|부속물){_GAP}"
        r"(?:포기|(?:청구|요구|주장)(?:하지(?:않|못|아니|말)|할수없|불가)"
        r"|(?:청구|요구|상환)불가)",
        s,
    )


_RULES = dict(
    zip(
        ARTICLES,
        (
            _registration,
            _deposit_return,
            _renewal,
            _period,
            _rent_increase,
            _termination,
            _repair,
            _reimbursement,
        ),
        strict=True,
    )
)


def match(text: str) -> list[str]:
    """해당하는 rule_id를 표의 순서로 돌려준다. 대상과 제한은 같은 문장이어야 한다."""
    sentences = [
        _NEGATED.sub("", "".join(part.split()))
        for part in _SENTENCE.split(unicodedata.normalize("NFKC", text))
    ]
    return [
        rule_id
        for rule_id, rule in _RULES.items()
        if any(rule(sentence) for sentence in sentences if sentence)
    ]
