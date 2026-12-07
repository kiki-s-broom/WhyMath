// 골든 패스 단원 목록 위젯 테스트(S69) — 가짜 API를 Provider로 주입해 서버 없이 돌린다.
//
// ① 단원 선택이 서버 목록(`GET /golden/units`)으로 그려진다 — 목록이 셋이면 칩 셋, 넷이면 넷
// ② 고른 단원 ID가 세션 시작에 그대로 실린다(고르지 않으면 목록의 첫 단원)
// ③ 목록을 못 받아도 시작은 된다 — 안내 한 줄 + 단원 없이 세션(서버 기본 단원)
// ④ 입력 안내는 답 유형 표로만 고른다 — 네 유형 모두 문구가 있고, 표에 없는 값이면 안내 줄 없음
// ⑤ 결과 화면은 단원 ID 대신 목록의 이름을 보인다
//
// 단원 ID·이름은 이 테스트가 지어낸 값이다(실제 단원을 앱이 모른다는 것을 보이려고).

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:korean_math_app/golden/golden_api.dart';
import 'package:korean_math_app/golden/golden_app.dart';
import 'package:korean_math_app/golden/golden_state.dart';

/// 가짜 단원 목록 — 이름은 지어낸 값.
const List<GoldenUnit> _threeUnits = <GoldenUnit>[
  GoldenUnit(unitId: 'unit_a', nameKo: '가 단원', answerTypes: <String>['number']),
  GoldenUnit(unitId: 'unit_b', nameKo: '나 단원', answerTypes: <String>['pair']),
  GoldenUnit(unitId: 'unit_c', nameKo: '다 단원', answerTypes: <String>['range']),
];

/// 가짜 API — 단원 목록·문항 답 유형을 정해 두고, 세션 시작 때 받은 단원을 기록한다.
class _FakeGoldenApi implements GoldenApi {
  _FakeGoldenApi({
    this.units = _threeUnits,
    this.failUnits = false,
    this.answerKind = kAnswerKindNumber,
    this.answers = const <AnswerResult>[],
  });

  final List<GoldenUnit> units;
  final bool failUnits;
  final String answerKind;
  /// 문항의 단원 — 목록 둘째 단원(결과 화면 이름 표시 확인용).
  static const String problemUnit = 'unit_b';
  final List<AnswerResult> answers;

  /// 세션 시작 호출마다 받은 단원(안 보냈으면 null).
  final List<String?> sessionUnits = <String?>[];
  int _next = 0;

  @override
  Future<List<GoldenUnit>> listUnits() async {
    if (failUnits) {
      throw const GoldenApiException(kServerUnreachableMessage);
    }
    return units;
  }

  @override
  Future<GoldenSession> createSession(String nickname, {String? unit}) async {
    sessionUnits.add(unit);
    return GoldenSession(sessionId: 'sid-1', nickname: nickname, mastery: 0.0);
  }

  @override
  Future<GoldenProblem> nextProblem(String sessionId) async => GoldenProblem(
        id: 'Q-01',
        stem: '문제 본문',
        index: 1,
        total: 30,
        answerKind: answerKind,
        unit: problemUnit,
      );

  @override
  Future<AnswerResult> answer(String sessionId, String problemId, String text) async =>
      answers[_next++];
}

/// 가짜 API를 끼운 앱을 띄운다(닉네임 화면 — 단원 목록까지 받은 상태).
Future<void> _openApp(WidgetTester tester, _FakeGoldenApi api) async {
  await tester.pumpWidget(
    ProviderScope(
      overrides: [goldenApiProvider.overrideWithValue(api)],
      child: const GoldenApp(),
    ),
  );
  await tester.pumpAndSettle();
}

/// 닉네임을 넣고 시작 버튼을 누른다.
Future<void> _start(WidgetTester tester) async {
  await tester.enterText(find.byKey(const Key('golden_nickname_field')), '테스트학생');
  await tester.tap(find.byKey(const Key('golden_start_button')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('① 단원 선택이 서버 목록으로 그려진다 — 셋이면 칩 셋', (WidgetTester tester) async {
    await _openApp(tester, _FakeGoldenApi());

    expect(find.byKey(const Key('golden_unit_list')), findsOneWidget);
    expect(find.byType(ChoiceChip), findsNWidgets(3));
    for (final GoldenUnit u in _threeUnits) {
      expect(find.byKey(Key('golden_unit_${u.unitId}')), findsOneWidget);
      expect(find.text(u.nameKo), findsOneWidget);
    }
    // 고르기 전에는 첫 단원이 선택돼 있다
    final ChoiceChip first = tester.widget(find.byKey(const Key('golden_unit_unit_a')));
    expect(first.selected, isTrue);
  });

  testWidgets('① 목록이 넷이면 칩 넷 — 앱 코드는 그대로', (WidgetTester tester) async {
    await _openApp(
      tester,
      _FakeGoldenApi(
        units: const <GoldenUnit>[
          ..._threeUnits,
          GoldenUnit(unitId: 'unit_d', nameKo: '라 단원', answerTypes: <String>['expression']),
        ],
      ),
    );

    expect(find.byType(ChoiceChip), findsNWidgets(4));
    expect(find.text('라 단원'), findsOneWidget);
  });

  testWidgets('② 고른 단원 ID가 세션 시작에 실린다', (WidgetTester tester) async {
    final _FakeGoldenApi api = _FakeGoldenApi();
    await _openApp(tester, api);
    await tester.tap(find.byKey(const Key('golden_unit_unit_c')));
    await tester.pump();
    final ChoiceChip picked = tester.widget(find.byKey(const Key('golden_unit_unit_c')));
    expect(picked.selected, isTrue);
    await _start(tester);
    expect(api.sessionUnits, <String?>['unit_c']);
  });

  testWidgets('② 고르지 않으면 목록의 첫 단원으로 시작한다', (WidgetTester tester) async {
    final _FakeGoldenApi api = _FakeGoldenApi();
    await _openApp(tester, api);
    await _start(tester);
    expect(api.sessionUnits, <String?>['unit_a']);
  });

  testWidgets('③ 목록을 못 받아도 시작은 된다 — 안내 한 줄 + 단원 없이 세션',
      (WidgetTester tester) async {
    final _FakeGoldenApi api = _FakeGoldenApi(failUnits: true);
    await _openApp(tester, api);

    expect(find.byKey(const Key('golden_unit_list_error')), findsOneWidget);
    expect(find.byType(ChoiceChip), findsNothing);
    await _start(tester);
    expect(api.sessionUnits, <String?>[null]);
    expect(find.byKey(const Key('golden_answer_field')), findsOneWidget);
  });

  test('④ 답 유형 표는 네 유형 모두 문구가 있고 숫자를 담지 않는다', () {
    expect(
      kAnswerInputGuides.keys.toSet(),
      <String>{kAnswerKindNumber, kAnswerKindPair, kAnswerKindRange, kAnswerKindExpression},
    );
    for (final String guide in kAnswerInputGuides.values) {
      expect(guide, isNotEmpty);
      expect(RegExp(r'\d').hasMatch(guide), isFalse, reason: guide);
    }
  });

  for (final String kind in <String>[
    kAnswerKindNumber,
    kAnswerKindPair,
    kAnswerKindRange,
    kAnswerKindExpression,
  ]) {
    testWidgets('④ 답 유형 $kind 문항이면 그 유형의 안내 한 줄', (WidgetTester tester) async {
      await _openApp(tester, _FakeGoldenApi(answerKind: kind));
      await _start(tester);

      expect(find.byKey(const Key('golden_input_guide')), findsOneWidget);
      expect(find.text(kAnswerInputGuides[kind]!), findsOneWidget);
    });
  }

  testWidgets('④ 표에 없는 답 유형이면 안내 줄이 없다', (WidgetTester tester) async {
    await _openApp(tester, _FakeGoldenApi(answerKind: 'unknown_kind'));
    await _start(tester);

    expect(find.byKey(const Key('golden_input_guide')), findsNothing);
  });

  testWidgets('⑤ 결과 화면은 단원 ID 대신 목록의 이름을 보인다', (WidgetTester tester) async {
    await _openApp(
      tester,
      _FakeGoldenApi(
        answers: const <AnswerResult>[
          Graded(correct: true, mastery: 0.10, turnsUsed: 0, feedback: '맞았어요.'),
        ],
      ),
    );
    await _start(tester);
    await tester.enterText(find.byKey(const Key('golden_answer_field')), '답');
    await tester.tap(find.byKey(const Key('golden_send_button')));
    await tester.pumpAndSettle();

    expect(find.text('단원 나 단원'), findsOneWidget);
    expect(find.textContaining('unit_b'), findsNothing);
  });
}
