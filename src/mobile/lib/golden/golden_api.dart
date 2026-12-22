// 골든 패스 HTTP 클라이언트 — 서버 `golden.api:app`의 엔드포인트 4개만 부른다(S6 · S69 단원 목록).
//
// 옛 `core/api_client.dart`의 `dioProvider`는 쓰지 않는다 — 인증 인터셉터가 붙어 있는데
// 골든 패스는 닉네임만으로 시작하므로 필요 없다. 옛 코드에서 가져오는 것은 베이스 URL
// (`Env.apiUrl`, `--dart-define=API_URL=`) 하나뿐이다.
//
// 수학 로직은 여기에도 없다 — 채점·숙련도 계산은 전부 서버가 하고, 여기서는 받은 JSON을
// Dart 클래스로 옮기기만 한다.

import 'package:dio/dio.dart';

import '../core/env.dart';

/// 서버에 닿지 못했을 때(꺼짐·타임아웃) 화면에 보여줄 문구 — 지시서 S6 그대로.
const String kServerUnreachableMessage = '서버에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.';

/// `POST /golden/session` 응답.
class GoldenSession {
  const GoldenSession({
    required this.sessionId,
    required this.nickname,
    required this.mastery,
  });

  final String sessionId;
  final String nickname;

  /// 숙련도 0.0~1.0 (같은 닉네임이면 서버가 이어받은 값을 준다).
  final double mastery;

  factory GoldenSession.fromJson(Map<String, dynamic> json) => GoldenSession(
        sessionId: json['session_id'] as String,
        nickname: json['nickname'] as String,
        mastery: (json['mastery'] as num).toDouble(),
      );
}

/// 답 유형 — 서버 `answer_kind` 값(S41 응답 필드). 앱은 입력 안내 문구를 고르는 데만 쓴다(판정은 서버).
/// 답 유형은 네 가지로 닫혀 있다(core `ANSWER_TYPES`) — 단원 수와 무관하게 앱 상수도 네 개다(S69).
const String kAnswerKindNumber = 'number';

/// 순서쌍 답 유형(S42 서버 판정 B2).
const String kAnswerKindPair = 'pair';

/// 범위 답 유형(S59 서버 판정 B2).
const String kAnswerKindRange = 'range';

/// 식 답 유형(S41 서버 판정).
const String kAnswerKindExpression = 'expression';

/// 수 문항일 때 입력창 위에 보여 줄 안내 문구(S69). 숫자를 넣지 않는다(아래 범위 문구와 같은 이유).
const String kNumberInputGuide = '수 하나로 입력 (분수는 (분자)/(분모))';

/// 순서쌍 문항일 때 입력창 위에 보여 줄 안내 문구(S43 · 분기 장부 B9 · 데이터).
/// 특정 문자를 적지 않는다(S64R G4) — 서버 채점은 문항 식에 나온 문자의 알파벳 순서로 성분을 읽는다
/// (`core/grade.formula_letters` · S63R). 단원마다 달라야 할 때만 서버(`GET /golden/units`)가 내려준다.
const String kPairInputGuide = '문제에 나온 문자의 알파벳 순서대로 쉼표로 구분해 입력';

/// 범위 문항일 때 입력창 위에 보여 줄 안내 문구(S59 · 분기 장부 B9 · 데이터).
/// 숫자를 넣지 않는다 — 지시문 예 「x > 3 처럼 입력」의 `x > 3`은 확정 30문항 중 실제 정답이라
/// 그 문항에서 정답을 보여 주게 된다(golden/DECISIONS_AUTO.md S59).
/// 특정 문자를 적지 않는다(S64R G4 — 서버는 정답의 문자와 같은지 본다 · S63R).
const String kRangeInputGuide = '문제에 나온 문자와 부등호(>, ≥, <, ≤)로 입력';

/// 식 문항일 때 입력창 위에 보여 줄 안내 문구(S69). 예시 식을 넣지 않는다(정답 노출 방지).
/// 특정 문자를 적지 않는다(S73 — 다항식 단원 30문항 중 17문항의 답에 x 아닌 문자가 있다).
const String kExpressionInputGuide = '문제에 나온 문자를 써서 식으로 정리해 입력';

/// 답 유형 → 입력 안내 문구(S69 · 분기 정리). 문제 화면은 `answer_kind`로 이 표만 찾는다 —
/// 단원마다 조건을 늘리지 않는다. 표에 없는 값이면 안내 줄을 그리지 않는다.
const Map<String, String> kAnswerInputGuides = <String, String>{
  kAnswerKindNumber: kNumberInputGuide,
  kAnswerKindPair: kPairInputGuide,
  kAnswerKindRange: kRangeInputGuide,
  kAnswerKindExpression: kExpressionInputGuide,
};

/// `GET /golden/units` 응답 한 줄 — 단원 하나(S69). 앱은 단원을 해석하지 않고 서버 값을 보여 주기만 한다.
class GoldenUnit {
  const GoldenUnit({
    required this.unitId,
    required this.nameKo,
    this.answerTypes = const <String>[],
  });

  /// 단원 ID — 세션을 열 때 그대로 돌려보낸다(`POST /golden/session`의 `unit`).
  final String unitId;

  /// 화면에 보일 단원 이름.
  final String nameKo;

  /// 이 단원 문항의 답 유형들(서버가 문항에서 셈한 값).
  final List<String> answerTypes;

  factory GoldenUnit.fromJson(Map<String, dynamic> json) => GoldenUnit(
        unitId: json['unit_id'] as String,
        nameKo: json['name_ko'] as String,
        answerTypes: <String>[
          for (final Object? t in (json['answer_types'] as List<dynamic>? ?? <dynamic>[]))
            t as String,
        ],
      );
}

/// `GET /golden/next` 응답 — 문제 1개. 정답·힌트 필드는 받지 않는다(서버도 평소엔 안 보낸다).
class GoldenProblem {
  const GoldenProblem({
    required this.id,
    required this.stem,
    required this.index,
    required this.total,
    this.answerKind = kAnswerKindNumber,
    this.unit = '',
  });

  /// 문항 ID(서버 값 그대로).
  final String id;

  /// 문제 본문 — 한국어 + 인라인 LaTeX(`$...$`).
  final String stem;

  /// 몇 번째 문제인지(1부터) / 전체 문항 수.
  final int index;
  final int total;

  /// 답 유형(네 가지 중 하나). 옛 서버처럼 필드가 없으면 `number`로 읽는다.
  final String answerKind;

  /// 이 문항의 단원 — 서버 `unit` 값 그대로(S46 · 혼합 세션은 문항마다 다르다).
  /// 결과 화면에 표시만 한다. 옛 서버처럼 필드가 없으면 빈 문자열(표시 안 함).
  final String unit;

  factory GoldenProblem.fromJson(Map<String, dynamic> json) => GoldenProblem(
        id: json['id'] as String,
        stem: json['stem'] as String,
        index: json['index'] as int,
        total: json['total'] as int,
        answerKind: json['answer_kind'] as String? ?? kAnswerKindNumber,
        unit: json['unit'] as String? ?? '',
      );
}

/// `POST /golden/answer` 응답 — 종류가 둘이라 sealed class로 나눈다.
///
/// - [TutorTurn]: 튜터의 되묻기(아직 판정 안 함)
/// - [Graded]: 판정(맞음/틀림)과 갱신된 숙련도
sealed class AnswerResult {
  const AnswerResult();

  factory AnswerResult.fromJson(Map<String, dynamic> json) {
    final Object? kind = json['kind'];
    switch (kind) {
      case 'tutor_turn':
        return TutorTurn(
          message: json['message'] as String,
          turn: json['turn'] as int,
          // 서버가 LLM 장애로 대체 문장을 냈을 때만 붙는 선택 필드(S4).
          degraded: json['degraded'] == true,
        );
      case 'graded':
        return Graded(
          correct: json['correct'] as bool,
          mastery: (json['mastery'] as num).toDouble(),
          turnsUsed: json['turns_used'] as int,
          feedback: json['feedback'] as String,
        );
      default:
        // 계약에 없는 kind — 조용히 넘기지 않고 예외로 알린다.
        throw FormatException('알 수 없는 응답 kind: $kind');
    }
  }
}

/// 튜터 되묻기 1턴.
final class TutorTurn extends AnswerResult {
  const TutorTurn({
    required this.message,
    required this.turn,
    this.degraded = false,
  });

  /// 튜터의 되묻기 1~3문장.
  final String message;

  /// 이 문제에서 몇 번째 튜터 턴인지(1~3).
  final int turn;

  /// 서버가 LLM 대신 대체 문장을 썼는지.
  final bool degraded;
}

/// 판정 결과 — 맞음/틀림은 서버가 정한 값을 그대로 받는다.
final class Graded extends AnswerResult {
  const Graded({
    required this.correct,
    required this.mastery,
    required this.turnsUsed,
    required this.feedback,
  });

  final bool correct;

  /// 갱신된 숙련도 0.0~1.0.
  final double mastery;
  final int turnsUsed;

  /// 서버가 준 한 줄 피드백(결과 화면은 S7에서 쓴다).
  final String feedback;
}

/// API 호출 실패 — 화면에 그대로 보여줄 한국어 문구를 담는다.
class GoldenApiException implements Exception {
  const GoldenApiException(this.message);

  final String message;

  @override
  String toString() => 'GoldenApiException: $message';
}

/// 골든 패스 API 4개를 부르는 클라이언트.
///
/// 위젯 테스트는 이 클래스를 `implements`한 가짜를 Provider로 주입한다(Dart는 모든 클래스가
/// 암묵적 인터페이스라 별도 추상 클래스를 만들지 않는다).
class GoldenApi {
  GoldenApi({Dio? dio})
      : _dio = dio ??
            Dio(
              BaseOptions(
                baseUrl: Env.apiUrl,
                // 서버 꺼짐은 빨리 알아차리고, 튜터 응답(LLM 1회 호출 — S4 실측 3~9초)은 넉넉히 기다린다.
                connectTimeout: const Duration(seconds: 5),
                sendTimeout: const Duration(seconds: 10),
                receiveTimeout: const Duration(seconds: 30),
              ),
            );

  final Dio _dio;

  /// 단원 목록(S69) — 앱 시작 화면의 단원 선택을 이 목록으로 그린다. 세션 없이 부른다.
  Future<List<GoldenUnit>> listUnits() async {
    try {
      final Response<List<dynamic>> res = await _dio.get<List<dynamic>>('/golden/units');
      final List<dynamic>? body = res.data;
      if (body == null) {
        throw const GoldenApiException('서버 응답이 비어 있어요.');
      }
      return <GoldenUnit>[
        for (final Object? row in body) GoldenUnit.fromJson(row as Map<String, dynamic>),
      ];
    } on DioException catch (e) {
      throw GoldenApiException(_messageFor(e));
    }
  }

  /// GP-1 세션 시작 — 닉네임과 (고른 경우) 단원 ID를 보낸다.
  /// 단원을 안 보내면 서버 기본 단원으로 연다(옛 서버·목록을 못 받은 경우).
  Future<GoldenSession> createSession(String nickname, {String? unit}) async {
    final Map<String, dynamic> json = await _call(
      () => _dio.post<Map<String, dynamic>>(
        '/golden/session',
        data: <String, Object>{'nickname': nickname, if (unit != null) 'unit': unit},
      ),
    );
    return GoldenSession.fromJson(json);
  }

  /// GP-2 문제 제시 — 세션의 현재 문제를 받는다.
  Future<GoldenProblem> nextProblem(String sessionId) async {
    final Map<String, dynamic> json = await _call(
      () => _dio.get<Map<String, dynamic>>(
        '/golden/next',
        queryParameters: <String, Object>{'session_id': sessionId},
      ),
    );
    return GoldenProblem.fromJson(json);
  }

  /// GP-3 답변 전송 → 튜터 되묻기 또는 판정.
  Future<AnswerResult> answer(
    String sessionId,
    String problemId,
    String text,
  ) async {
    final Map<String, dynamic> json = await _call(
      () => _dio.post<Map<String, dynamic>>(
        '/golden/answer',
        data: <String, Object>{
          'session_id': sessionId,
          'problem_id': problemId,
          'text': text,
        },
      ),
    );
    return AnswerResult.fromJson(json);
  }

  /// 요청 1회 + 실패를 [GoldenApiException]으로 바꾼다(앱이 죽지 않게).
  Future<Map<String, dynamic>> _call(
    Future<Response<Map<String, dynamic>>> Function() send,
  ) async {
    try {
      final Response<Map<String, dynamic>> res = await send();
      final Map<String, dynamic>? body = res.data;
      if (body == null) {
        throw const GoldenApiException('서버 응답이 비어 있어요.');
      }
      return body;
    } on DioException catch (e) {
      throw GoldenApiException(_messageFor(e));
    }
  }

  /// Dio 오류 종류 → 화면 문구. 서버 꺼짐·타임아웃은 지시서의 고정 문구로 통일한다.
  static String _messageFor(DioException e) {
    if (e.type == DioExceptionType.badResponse) {
      // 서버에는 닿았지만 오류 코드(404 = 모르는 세션·문제, 422 = 입력 형식 등)
      final int? code = e.response?.statusCode;
      // S78/S81: 서버 점검 중(503 · `maintenance: true`)이거나 참여 중단 학생(403)이면 서버 문장을 그대로
      // 보인다 — 둘 다 학생에게 보여 줄 수 있게 쓴 문장이다(golden/pilot/health.py · consent.py).
      final Object? data = e.response?.data;
      if (data is Map && data['detail'] is String && (data['maintenance'] == true || code == 403)) {
        return data['detail'] as String;
      }
      if (code == 404) {
        return '세션이나 문제를 찾지 못했어요. 처음부터 다시 시작해 주세요.';
      }
      return '요청을 처리하지 못했어요 (HTTP $code).';
    }
    // 그 밖(연결 거부·각종 타임아웃·인증서·취소·알 수 없음)은 전부 "서버에 닿지 못함"으로 본다.
    // (Dio 버전마다 오류 종류가 늘어나므로 개별 나열 대신 기본값으로 묶는다)
    return kServerUnreachableMessage;
  }
}
