"""S43 앱 순서쌍 입력 안내(분기 장부 B9 · 데이터 · 인용 F-Q1) — Dart 소스 정적 검사.

이 클라우드 세션에는 Flutter가 없어 `flutter test`로 위젯을 돌리지 못한다(보고에 "미확인"). 그래서
위젯 테스트가 생기기 전까지 최소한의 모양만 여기서 고정한다.
1. 안내 문구는 상수 한 곳에 있고 특정 문자를 적지 않는다(S64R G4 — 옛 문구 「x, y 순서로…」).
2. 서버 응답의 `answer_kind`를 읽고, 없으면 `number`(옛 서버 무변경).
3. 문제 화면은 답 유형 표(`kAnswerInputGuides` · S69가 S43·S59 조건 둘을 정리)로만 안내를 고른다 —
   앱은 판정하지 않는다(순서쌍 파싱·비교 코드가 앱에 없다).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_LIB = Path(__file__).resolve().parents[2] / "src" / "mobile" / "lib" / "golden"
_API = (_LIB / "golden_api.dart").read_text(encoding="utf-8")
_SCREEN = (_LIB / "problem_screen.dart").read_text(encoding="utf-8")


def test_guide_text_is_the_directive_text() -> None:
    # S64R(G4): 문자 이름 「x, y」를 뺐다 — 순서 말(알파벳 순)은 채점기 `formula_letters`와 같은 규칙
    assert (
        "const String kPairInputGuide = '문제에 나온 문자의 알파벳 순서대로 쉼표로 구분해 입력';"
        in _API
    )
    assert "const String kAnswerKindPair = 'pair';" in _API


@pytest.mark.parametrize("name", ["kPairInputGuide", "kRangeInputGuide", "kExpressionInputGuide"])
def test_guides_name_no_letter(name: str) -> None:
    """S64R(G4): 안내가 특정 문자를 적으면 다른 문자의 단원에서 틀린 안내가 된다(S73 식 안내와 같은 갭).

    네 단원 판정: 같은 답 유형인데 안내가 달라야 하는 단원 2개가 없다(순서쌍 1단원 · 범위 1단원 ·
    식 2단원은 이미 문자 없음) — 그래서 서버 칸(Contract 필드)을 만들지 않고 문구에서 문자를 뺀다.
    """
    guide = re.search(rf"const String {name} = '([^']+)';", _API)
    assert guide and not re.search(r"[A-Za-z]", guide.group(1)), name


def test_answer_kind_is_read_from_server_with_number_default() -> None:
    assert "answerKind: json['answer_kind'] as String? ?? kAnswerKindNumber," in _API
    assert "this.answerKind = kAnswerKindNumber," in _API


def test_screen_picks_guide_from_answer_type_table() -> None:
    """S69 분기 정리: 문제 화면은 답 유형 표(`kAnswerInputGuides`)로만 안내를 고른다.

    S43·S59의 `answerKind == …` 조건 두 개를 표 하나로 바꿨다 — 단원·답 유형이 늘어도 화면 조건은 늘지 않는다.
    """
    assert "kAnswerInputGuides[problem.answerKind]" in _SCREEN
    assert "answerKind ==" not in _SCREEN
    assert _SCREEN.count("Key('golden_input_guide')") == 1
    # 옛 안내 키는 남지 않는다(위젯 테스트도 새 키 하나를 본다)
    assert "golden_pair_input_guide" not in _SCREEN and "golden_range_input_guide" not in _SCREEN


def test_answer_type_table_has_exactly_the_four_types() -> None:
    """답 유형 4종(core `ANSWER_TYPES`)마다 문구 상수 하나 — 표는 네 줄이다."""
    from golden.core.contract import ANSWER_TYPES

    table = re.search(r"kAnswerInputGuides = <String, String>\{(.*?)\};", _API, re.S)
    assert table, "답 유형 표가 없다"
    keys = re.findall(r"(kAnswerKind\w+):", table.group(1))
    assert len(keys) == len(ANSWER_TYPES) == 4
    values = set()
    for key in keys:
        found = re.search(rf"const String {key} = '([^']+)';", _API)
        assert found, key
        values.add(found.group(1))
    assert values == set(ANSWER_TYPES)


def test_range_and_new_guides_hold_no_digits() -> None:
    """S59: 범위 문구에 숫자 없음(정답 노출 방지) — S69가 더한 수·식 문구도 같다."""
    for name in ("kRangeInputGuide", "kNumberInputGuide", "kExpressionInputGuide"):
        guide = re.search(rf"const String {name} = '([^']+)';", _API)
        assert guide and not re.search(r"\d", guide.group(1)), name


def test_expression_guide_names_no_letter() -> None:
    """S73 코어 갭: 식 안내가 `x`를 적어 x 아닌 문자의 단원(다항식 17문항)에서 틀린 안내가 됐다."""
    guide = re.search(r"const String kExpressionInputGuide = '([^']+)';", _API)
    assert guide and not re.search(r"[A-Za-z]", guide.group(1))


def test_app_does_not_grade_pairs() -> None:
    """판정은 서버(B2) — 앱 골든 코드에 순서쌍을 쪼개 비교하는 코드가 없다."""
    for path in _LIB.glob("*.dart"):
        text = path.read_text(encoding="utf-8")
        assert "split(','" not in text and "is_correct" not in text, path.name
