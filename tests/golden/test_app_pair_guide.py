"""S43 앱 순서쌍 입력 안내(분기 장부 B9 · 데이터 · 인용 F-Q1) — Dart 소스 정적 검사.

이 클라우드 세션에는 Flutter가 없어 `flutter test`로 위젯을 돌리지 못한다(보고에 "미확인"). 그래서
위젯 테스트가 생기기 전까지 최소한의 모양만 여기서 고정한다.
1. 안내 문구는 지시문 그대로("x, y 순서로 쉼표로 구분해 입력")이고 상수 한 곳에 있다.
2. 서버 응답의 `answer_kind`를 읽고, 없으면 `number`(옛 서버 무변경).
3. 문제 화면은 `answerKind == kAnswerKindPair`일 때만 안내를 보인다 — 앱은 판정하지 않는다
   (순서쌍 파싱·비교 코드가 앱에 없다).
"""

from __future__ import annotations

import re
from pathlib import Path

_LIB = Path(__file__).resolve().parents[2] / "src" / "mobile" / "lib" / "golden"
_API = (_LIB / "golden_api.dart").read_text(encoding="utf-8")
_SCREEN = (_LIB / "problem_screen.dart").read_text(encoding="utf-8")


def test_guide_text_is_the_directive_text() -> None:
    assert "const String kPairInputGuide = 'x, y 순서로 쉼표로 구분해 입력';" in _API
    assert "const String kAnswerKindPair = 'pair';" in _API


def test_answer_kind_is_read_from_server_with_number_default() -> None:
    assert "answerKind: json['answer_kind'] as String? ?? kAnswerKindNumber," in _API
    assert "this.answerKind = kAnswerKindNumber," in _API


def test_screen_shows_guide_only_for_pair() -> None:
    guarded = re.search(
        r"if \(problem != null && problem\.answerKind == kAnswerKindPair\)\s*\n\s*Padding\(",
        _SCREEN,
    )
    assert guarded, "안내 문구가 pair 조건 아래에 있지 않다"
    assert _SCREEN.count("kPairInputGuide") == 1
    assert "Key('golden_pair_input_guide')" in _SCREEN


def test_screen_shows_range_guide_only_for_range() -> None:
    """S59(B9 3단원째): 범위 문항 안내 — 같은 꼴의 조건 하나 · 숫자 없는 문구(정답 노출 방지)."""
    assert "const String kAnswerKindRange = 'range';" in _API
    guide = re.search(r"const String kRangeInputGuide = '([^']+)';", _API)
    assert guide and not re.search(r"\d", guide.group(1))
    guarded = re.search(
        r"if \(problem != null && problem\.answerKind == kAnswerKindRange\)\s*\n\s*Padding\(",
        _SCREEN,
    )
    assert guarded, "안내 문구가 range 조건 아래에 있지 않다"
    assert _SCREEN.count("kRangeInputGuide") == 1
    assert "Key('golden_range_input_guide')" in _SCREEN


def test_app_does_not_grade_pairs() -> None:
    """판정은 서버(B2) — 앱 골든 코드에 순서쌍을 쪼개 비교하는 코드가 없다."""
    for path in _LIB.glob("*.dart"):
        text = path.read_text(encoding="utf-8")
        assert "split(','" not in text and "is_correct" not in text, path.name
