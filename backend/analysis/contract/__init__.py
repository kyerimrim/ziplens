"""계약서 구조화. 라벨과 정규식으로만 추출하며 원문과 값은 남기지 않는다."""

from backend.analysis.contract.parser import structure_contract

__all__ = ["structure_contract"]
