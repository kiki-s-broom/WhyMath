// 파일럿 온보딩 위젯·API 테스트(S81) — 가짜 API를 Provider로 주입해 서버 없이 돌린다.
//
// ① 동의 다섯 줄이 서버 목록으로 그려지고, 체크 전에는 등록 버튼이 꺼져 있다
// ② 등록이 서버 계약 모양(참여 코드·닉네임·생년월 "YYYY-MM"·동의)으로 나가고, 성공하면 닉네임 화면에
//    닉네임이 채워진다
// ③ 서버가 준 문장(403 · 만 14세 미만 동의 전)을 그대로 보인다
// ④ "이미 참여 중이에요"는 빈 닉네임 화면으로 간다
// ⑤ Dio 오류 → 문구: detail이 있으면 그대로 · 없으면 HTTP 코드 · 닿지 못하면 고정 문구
// ⑥ 골든 API: 점검 중(503 · maintenance true)과 참여 중단(403)은 서버 문장을 그대로, 그 밖 422는 코드 한 줄
//
// 참여 코드·닉네임은 테스트가 지어낸 값이다(개인정보 없음).

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:korean_math_app/golden/golden_api.dart';
import 'package:korean_math_app/golden/golden_state.dart';
import 'package:korean_math_app/golden/onboarding_screen.dart';

const List<String> _fiveLines = <String>['한 줄', '두 줄', '세 줄', '네 줄', '다섯 줄'];

class _FakeOnboardingApi implements OnboardingApi {
  _FakeOnboardingApi({this.failWith});

  /// 등록 때 던질 서버 문장(없으면 성공).
  final String? failWith;

  /// 받은 등록 요청(참여 코드, 닉네임, 생년월, 동의).
  final List<(String, String, String, bool)> calls = <(String, String, String, bool)>[];

  @override
  Future<List<String>> terms() async => _fiveLines;

  @override
  Future<OnboardResult> onboard({
    required String studentCode,
    required String nickname,
    required String birthYm,
    required bool agreeTerms,
  }) async {
    calls.add((studentCode, nickname, birthYm, agreeTerms));
    if (failWith != null) throw GoldenApiException(failWith!);
    return OnboardResult(nickname: nickname, nextStep: 'assessment_pre');
  }
}

/// 단원 목록만 주는 골든 API 가짜 — 닉네임 화면이 그려질 수 있게(세션은 열지 않는다).
class _FakeGoldenApi implements GoldenApi {
  @override
  Future<List<GoldenUnit>> listUnits() async =>
      const <GoldenUnit>[GoldenUnit(unitId: 'unit_a', nameKo: '가 단원')];

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Future<void> _open(WidgetTester tester, _FakeOnboardingApi api) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        onboardingApiProvider.overrideWithValue(api),
        goldenApiProvider.overrideWithValue(_FakeGoldenApi()),
      ],
      child: const MaterialApp(home: PilotEntry()),
    ),
  );
  await tester.pumpAndSettle();
}

/// 네 칸을 채운다(체크는 하지 않는다).
Future<void> _fill(WidgetTester tester) async {
  await tester.enterText(find.byKey(const Key('onboard_code_field')), 'CODE-1');
  await tester.enterText(find.byKey(const Key('onboard_nickname_field')), '별빛');
  final int year = DateTime.now().year - 13;
  await tester.tap(find.byKey(const Key('onboard_year_field')));
  await tester.pumpAndSettle();
  await tester.tap(find.text('$year년').last);
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const Key('onboard_month_field')));
  await tester.pumpAndSettle();
  await tester.tap(find.text('3월').last);
  await tester.pumpAndSettle();
}

ElevatedButton _submitButton(WidgetTester tester) =>
    tester.widget<ElevatedButton>(find.byKey(const Key('onboard_submit_button')));

void main() {
  testWidgets('① 동의 다섯 줄 · 체크 전에는 등록 버튼 꺼짐', (WidgetTester tester) async {
    final _FakeOnboardingApi api = _FakeOnboardingApi();
    await _open(tester, api);
    for (int i = 0; i < 5; i++) {
      expect(find.text('${i + 1}. ${_fiveLines[i]}'), findsOneWidget);
    }
    await _fill(tester);
    expect(_submitButton(tester).onPressed, isNull);
    await tester.tap(find.byKey(const Key('onboard_agree_checkbox')));
    await tester.pump();
    expect(_submitButton(tester).onPressed, isNotNull);
  });

  testWidgets('② 등록 요청 모양 · 성공하면 닉네임 화면에 닉네임이 채워진다', (WidgetTester tester) async {
    final _FakeOnboardingApi api = _FakeOnboardingApi();
    await _open(tester, api);
    await _fill(tester);
    await tester.tap(find.byKey(const Key('onboard_agree_checkbox')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('onboard_submit_button')));
    await tester.pumpAndSettle();
    final int year = DateTime.now().year - 13;
    expect(api.calls, <(String, String, String, bool)>[('CODE-1', '별빛', '$year-03', true)]);
    expect(find.byKey(const Key('golden_nickname_field')), findsOneWidget);
    final TextField field =
        tester.widget<TextField>(find.byKey(const Key('golden_nickname_field')));
    expect(field.controller!.text, '별빛');
    expect(find.text('등록했어요. 단원을 고르고 시작하세요.'), findsOneWidget);
  });

  testWidgets('③ 서버 문장을 그대로 보인다(만 14세 미만 동의 전)', (WidgetTester tester) async {
    const String msg = '만 14세 미만은 보호자 동의가 끝나야 시작할 수 있어요';
    final _FakeOnboardingApi api = _FakeOnboardingApi(failWith: msg);
    await _open(tester, api);
    await _fill(tester);
    await tester.tap(find.byKey(const Key('onboard_agree_checkbox')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('onboard_submit_button')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('onboard_error')), findsOneWidget);
    expect(find.text(msg), findsOneWidget);
    // 화면은 그대로 — 닉네임 화면으로 넘어가지 않는다
    expect(find.byKey(const Key('golden_nickname_field')), findsNothing);
  });

  testWidgets('④ 이미 참여 중이면 빈 닉네임 화면', (WidgetTester tester) async {
    await _open(tester, _FakeOnboardingApi());
    await tester.tap(find.byKey(const Key('onboard_returning_button')));
    await tester.pumpAndSettle();
    final TextField field =
        tester.widget<TextField>(find.byKey(const Key('golden_nickname_field')));
    expect(field.controller!.text, '');
    expect(find.text('닉네임만 입력하면 바로 시작해요.'), findsOneWidget);
  });

  group('⑤⑥ 오류 문구', () {
    DioException bad(int code, Object? data) => DioException(
          requestOptions: RequestOptions(path: '/x'),
          type: DioExceptionType.badResponse,
          response: Response<Object?>(
            requestOptions: RequestOptions(path: '/x'),
            statusCode: code,
            data: data,
          ),
        );

    test('온보딩: detail 그대로 · 없으면 코드 · 닿지 못하면 고정 문구', () {
      expect(onboardingMessageFor(bad(409, <String, Object>{'detail': '이미 쓴 참여 코드예요'})),
          '이미 쓴 참여 코드예요');
      expect(onboardingMessageFor(bad(500, 'oops')), '등록하지 못했어요 (HTTP 500).');
      expect(
        onboardingMessageFor(DioException(
          requestOptions: RequestOptions(path: '/x'),
          type: DioExceptionType.connectionError,
        )),
        kServerUnreachableMessage,
      );
    });

    test('골든 API: 점검 중·참여 중단은 서버 문장 · 그 밖 422는 코드 한 줄', () async {
      Future<String> messageFor(DioException e) async {
        final Dio dio = Dio()..interceptors.add(InterceptorsWrapper(
            onRequest: (RequestOptions o, RequestInterceptorHandler h) => h.reject(e)));
        try {
          await GoldenApi(dio: dio).createSession('별빛');
        } on GoldenApiException catch (x) {
          return x.message;
        }
        return '';
      }

      expect(
        await messageFor(bad(503, <String, Object>{'maintenance': true, 'detail': '지금은 점검 중이에요.'})),
        '지금은 점검 중이에요.',
      );
      expect(await messageFor(bad(403, <String, Object>{'detail': '참여가 중단된 학생이에요'})),
          '참여가 중단된 학생이에요');
      // 점검 표시 없는 503·422는 옛 문구 그대로(detail을 그대로 보이지 않는다)
      expect(await messageFor(bad(503, <String, Object>{'detail': 'x'})), '요청을 처리하지 못했어요 (HTTP 503).');
      expect(await messageFor(bad(422, <String, Object>{'detail': 'x'})), '요청을 처리하지 못했어요 (HTTP 422).');
    });
  });
}
