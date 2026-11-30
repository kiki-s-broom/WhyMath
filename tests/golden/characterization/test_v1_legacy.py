"""S38 특성화 — V1 LaTeX 구조 검사(옛 자산 다섯 걸음 ② · 인용 F-Q2).

대상: 옛 `whymath_backend.l3.equivalent.latex_gate.scan_latex_issue`(옛 `acceptance._evaluate_latex`가
부르는 핵심)와 그 골든 복사본 `golden.content.legacy_checks.scan_latex_issue`.

입력 10개(정상 4 · 결함 5 · 이스케이프 경계 1)는 합성이다. 기대값은 2026-11-30 main `1223eba6`에서
옛 함수를 실제로 돌려 나온 출력이다. 맞는지는 묻지 않고 바뀌지 않는지만 본다 — 복사본이 원본과
다르게 움직이면 이 테스트가 빨개진다.

옛 모듈은 이 테스트에서만 import한다(골든 코드는 import하지 않는다 — LEGACY_MANIFEST).
"""

from __future__ import annotations

import pytest
from golden.content.legacy_checks import scan_latex_issue as golden_scan

from whymath_backend.l3.equivalent.latex_gate import scan_latex_issue as legacy_scan

# (입력, 2026-11-30 옛 함수 출력)
CASES: list[tuple[str, str | None]] = [
    ("", None),
    ("다음 연립방정식을 푸시오.", None),
    ("$x+y=7$, $x-y=3$", None),
    ("$x+y=7", "$ 구분자 불균형(홀수 1개)"),
    ("$\\frac{1}{2}x$", None),
    ("$\\frac{1}{2x$", "중괄호 불균형(열림 2·닫힘 1)"),
    ("$\\left( x \\right)$", None),
    ("$\\left( x$", "\\left/\\right 불균형(1/0)"),
    ("끝이 역슬래시\\", "역슬래시로 문자열이 끝남(미완성 이스케이프)"),
    ("가격 \\$5와 \\{집합\\}", None),
]


@pytest.mark.parametrize(("text", "expected"), CASES)
def test_legacy_scan_is_frozen(text: str, expected: str | None) -> None:
    """옛 함수의 출력이 기록한 값 그대로다(옛 자산이 바뀌면 여기서 드러난다)."""
    assert legacy_scan(text) == expected


@pytest.mark.parametrize(("text", "expected"), CASES)
def test_golden_copy_matches_legacy(text: str, expected: str | None) -> None:
    """골든 복사본이 옛 함수와 같은 입력에 같은 출력을 낸다."""
    assert golden_scan(text) == expected
