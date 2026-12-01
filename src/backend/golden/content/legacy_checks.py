"""옛 수용 게이트에서 가져온 LaTeX 구조 검사(S38 · 다섯 걸음 ③ 복사 · 인용 F-Q2).

원본: `src/backend/whymath_backend/l3/equivalent/latex_gate.py`의 `_count_unescaped`·
`scan_latex_issue`(옛 `acceptance._evaluate_latex`가 부르는 핵심 — `golden/HARVEST.md` S38 줄).

왜 import가 아니라 복사인가:
- 원본 모듈은 `golden/LEGACY_MANIFEST.txt`에 있어 골든이 새로 import하지 않는다(GOLD-17).
- `_evaluate_latex(candidate)`는 옛 `schema.Problem` 객체를 받는다. 우리 후보는 dict라
  입력 타입이 맞지 않는다 — 그 안의 문자열 검사 `scan_latex_issue`만 쓴다.
- 원본은 표준 라이브러리만 쓴다(의존 0) — 실행 코드를 그대로 옮겼고(설명문은 다시 씀)
  동작은 특성화 테스트 `tests/golden/characterization/test_v1_legacy.py`가
  입력 10 → 출력 10으로 고정한다.

수식의 뜻은 보지 않고 구조(짝)만 본다: `$` 짝 · 중괄호 짝 · `\\left`/`\\right` 짝 ·
역슬래시로 끝나는 미완성 이스케이프.
"""

from __future__ import annotations

__all__ = ["scan_latex_issue"]


def _count_unescaped(text: str, char: str) -> int:
    """`char` 가운데 `\\<char>` 리터럴 이스케이프가 아닌 것만 센다(원본 그대로).

    `\\{`·`\\}`·`\\$`만 리터럴 이스케이프로 본다(바로 앞이 역슬래시 1개이고 그 앞은
    역슬래시가 아님). `\\frac{`처럼 명령 뒤에 오는 그룹 중괄호는 실제 구분자라 센다.
    """
    count = 0
    for i, ch in enumerate(text):
        if ch != char:
            continue
        if i > 0 and text[i - 1] == "\\" and (i < 2 or text[i - 2] != "\\"):
            continue  # 리터럴 이스케이프 — 구조 문자로 세지 않는다
        count += 1
    return count


def scan_latex_issue(text: str) -> str | None:
    """문자열 하나의 LaTeX 구조 — 문제가 있으면 사유, 없으면 None(원본 그대로)."""
    if not text:
        return None
    dollar = _count_unescaped(text, "$")
    if dollar % 2 != 0:
        return f"$ 구분자 불균형(홀수 {dollar}개)"
    open_brace = _count_unescaped(text, "{")
    close_brace = _count_unescaped(text, "}")
    if open_brace != close_brace:
        return f"중괄호 불균형(열림 {open_brace}·닫힘 {close_brace})"
    left = text.count("\\left")
    right = text.count("\\right")
    if left != right:
        return f"\\left/\\right 불균형({left}/{right})"
    trailing_backslashes = len(text) - len(text.rstrip("\\"))
    if trailing_backslashes % 2 == 1:
        return "역슬래시로 문자열이 끝남(미완성 이스케이프)"
    return None
