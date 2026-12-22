// 파일럿 온보딩 화면(S81) — 참여 코드 · 닉네임 · 생년월 · 학생 동의 다섯 줄 → 서버 등록.
//
// 언제 나오나: 파일럿 빌드(`--dart-define=PILOT_ONBOARDING=true`)에서 세션이 없을 때 첫 화면.
// 이미 등록한 학생은 "이미 참여 중이에요"로 닉네임 화면(옛 흐름 그대로)으로 간다.
// 등록이 끝나면 닉네임 화면으로 가며 닉네임 칸을 채워 둔다 — 단원 선택·세션 시작은 옛 화면이 한다.
//
// 서버 계약(S79 · `golden/pilot/consent.py`):
//   GET  /pilot/student-terms → {"lines": [다섯 줄]}
//   POST /pilot/onboard {student_code, nickname, birth_ym "YYYY-MM", agree_terms}
//        403·404·409·422의 `detail`은 학생에게 그대로 보여 줄 수 있는 문장이다.
// 개인정보는 닉네임·생년월뿐이다 — 실명·전화·학교 칸이 없다(공통 규칙 9).
// 만 나이 계산은 서버가 한다 — 앱의 연도 목록은 고르기 편하게 범위만 정한다(판정 아님).

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/env.dart';
import 'golden_api.dart';
import 'nickname_screen.dart';

/// 파일럿 온보딩을 켤지 — 빌드 때 `--dart-define=PILOT_ONBOARDING=true`. 기본은 꺼짐(옛 흐름 그대로).
const bool kPilotOnboarding = bool.fromEnvironment('PILOT_ONBOARDING');

/// 생년월 연도 목록의 폭 — 올해 기준 8~19년 전(서버 허용 범위 8~19세와 같은 폭).
const int kBirthYearMinAge = 8;
const int kBirthYearMaxAge = 19;

/// 온보딩 성공 응답에서 앱이 쓰는 값.
class OnboardResult {
  const OnboardResult({required this.nickname, required this.nextStep});

  final String nickname;

  /// 서버가 알려 주는 다음 단계(예: `assessment_pre`) — 앱은 표시만 하지 않고 흐름은 서버가 정한다.
  final String nextStep;

  factory OnboardResult.fromJson(Map<String, dynamic> json) => OnboardResult(
        nickname: json['nickname'] as String,
        nextStep: json['next_step'] as String? ?? '',
      );
}

/// 온보딩 API 클라이언트 — 골든 API 클래스와 따로 둔다(기존 테스트 가짜가 그대로 컴파일되게).
class OnboardingApi {
  OnboardingApi({Dio? dio})
      : _dio = dio ??
            Dio(
              BaseOptions(
                baseUrl: Env.apiUrl,
                connectTimeout: const Duration(seconds: 5),
                sendTimeout: const Duration(seconds: 10),
                receiveTimeout: const Duration(seconds: 15),
              ),
            );

  final Dio _dio;

  /// 학생 동의 다섯 줄.
  Future<List<String>> terms() async {
    final Map<String, dynamic> json =
        await _call(() => _dio.get<Map<String, dynamic>>('/pilot/student-terms'));
    return <String>[for (final Object? line in json['lines'] as List<dynamic>) line as String];
  }

  /// 등록 — 성공하면 닉네임, 실패하면 서버 문장을 담은 [GoldenApiException].
  Future<OnboardResult> onboard({
    required String studentCode,
    required String nickname,
    required String birthYm,
    required bool agreeTerms,
  }) async {
    final Map<String, dynamic> json = await _call(
      () => _dio.post<Map<String, dynamic>>(
        '/pilot/onboard',
        data: <String, Object>{
          'student_code': studentCode,
          'nickname': nickname,
          'birth_ym': birthYm,
          'agree_terms': agreeTerms,
        },
      ),
    );
    return OnboardResult.fromJson(json);
  }

  Future<Map<String, dynamic>> _call(
    Future<Response<Map<String, dynamic>>> Function() send,
  ) async {
    try {
      final Response<Map<String, dynamic>> res = await send();
      final Map<String, dynamic>? body = res.data;
      if (body == null) throw const GoldenApiException('서버 응답이 비어 있어요.');
      return body;
    } on DioException catch (e) {
      throw GoldenApiException(onboardingMessageFor(e));
    }
  }
}

/// Dio 오류 → 화면 문구. 서버가 준 `detail` 문장이 있으면 그대로(학생용 문장 · S79 계약),
/// 없으면 HTTP 코드 한 줄, 서버에 닿지 못했으면 고정 문구.
String onboardingMessageFor(DioException e) {
  if (e.type != DioExceptionType.badResponse) return kServerUnreachableMessage;
  final Object? data = e.response?.data;
  if (data is Map && data['detail'] is String) return data['detail'] as String;
  return '등록하지 못했어요 (HTTP ${e.response?.statusCode}).';
}

/// 온보딩 API — 테스트는 `onboardingApiProvider.overrideWithValue(가짜)`로 바꾼다.
final Provider<OnboardingApi> onboardingApiProvider =
    Provider<OnboardingApi>((Ref ref) => OnboardingApi());

/// 학생 동의 다섯 줄(화면을 열 때 한 번 받는다).
final FutureProvider<List<String>> studentTermsProvider =
    FutureProvider<List<String>>((Ref ref) => ref.read(onboardingApiProvider).terms());

/// 파일럿 빌드의 첫 화면 — 등록 화면과 닉네임 화면 사이를 오간다.
class PilotEntry extends StatefulWidget {
  const PilotEntry({super.key});

  @override
  State<PilotEntry> createState() => _PilotEntryState();
}

class _PilotEntryState extends State<PilotEntry> {
  /// 닉네임 화면을 보일지(이미 참여 중 · 또는 방금 등록함).
  bool _returning = false;

  /// 방금 등록한 닉네임 — 닉네임 칸을 채워 둔다.
  String? _registered;

  @override
  Widget build(BuildContext context) {
    if (_returning) {
      return NicknameScreen(
        initialNickname: _registered,
        notice: _registered == null ? null : '등록했어요. 단원을 고르고 시작하세요.',
      );
    }
    return OnboardingScreen(
      onRegistered: (String nickname) => setState(() {
        _registered = nickname;
        _returning = true;
      }),
      onReturning: () => setState(() => _returning = true),
    );
  }
}

class OnboardingScreen extends ConsumerStatefulWidget {
  const OnboardingScreen({super.key, required this.onRegistered, required this.onReturning});

  /// 등록 성공 — 서버가 받은 닉네임.
  final ValueChanged<String> onRegistered;

  /// "이미 참여 중이에요".
  final VoidCallback onReturning;

  @override
  ConsumerState<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends ConsumerState<OnboardingScreen> {
  final TextEditingController _code = TextEditingController();
  final TextEditingController _nickname = TextEditingController();
  int? _year;
  int? _month;
  bool _agree = false;
  bool _loading = false;
  String? _error;

  @override
  void dispose() {
    _code.dispose();
    _nickname.dispose();
    super.dispose();
  }

  bool get _ready =>
      _code.text.trim().isNotEmpty &&
      _nickname.text.trim().isNotEmpty &&
      _year != null &&
      _month != null &&
      _agree &&
      !_loading;

  Future<void> _submit() async {
    if (!_ready) return;
    final String birthYm = '$_year-${_month.toString().padLeft(2, '0')}';
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final OnboardResult result = await ref.read(onboardingApiProvider).onboard(
            studentCode: _code.text.trim(),
            nickname: _nickname.text.trim(),
            birthYm: birthYm,
            agreeTerms: _agree,
          );
      if (!mounted) return;
      widget.onRegistered(result.nickname);
    } on GoldenApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = e.message;
      });
    } on FormatException {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = '서버 응답을 읽지 못했어요.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final int thisYear = DateTime.now().year;
    final AsyncValue<List<String>> terms = ref.watch(studentTermsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('와이매스 — 처음 시작하기')),
      body: ListView(
        padding: const EdgeInsets.all(24),
        children: <Widget>[
          const Text('안내문에 있는 참여 코드를 넣어 주세요.'),
          const SizedBox(height: 12),
          TextField(
            key: const Key('onboard_code_field'),
            controller: _code,
            onChanged: (_) => setState(() {}),
            decoration: const InputDecoration(labelText: '참여 코드', border: OutlineInputBorder()),
          ),
          const SizedBox(height: 12),
          TextField(
            key: const Key('onboard_nickname_field'),
            controller: _nickname,
            maxLength: kNicknameMaxLength,
            onChanged: (_) => setState(() {}),
            decoration: const InputDecoration(
              labelText: '닉네임(실명 말고)',
              border: OutlineInputBorder(),
            ),
          ),
          const SizedBox(height: 4),
          Row(
            children: <Widget>[
              Expanded(
                child: DropdownButtonFormField<int>(
                  key: const Key('onboard_year_field'),
                  initialValue: _year,
                  decoration:
                      const InputDecoration(labelText: '태어난 해', border: OutlineInputBorder()),
                  items: <DropdownMenuItem<int>>[
                    for (int y = thisYear - kBirthYearMinAge;
                        y >= thisYear - kBirthYearMaxAge;
                        y--)
                      DropdownMenuItem<int>(value: y, child: Text('$y년')),
                  ],
                  onChanged: (int? v) => setState(() => _year = v),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: DropdownButtonFormField<int>(
                  key: const Key('onboard_month_field'),
                  initialValue: _month,
                  decoration:
                      const InputDecoration(labelText: '태어난 달', border: OutlineInputBorder()),
                  items: <DropdownMenuItem<int>>[
                    for (int m = 1; m <= 12; m++)
                      DropdownMenuItem<int>(value: m, child: Text('$m월')),
                  ],
                  onChanged: (int? v) => setState(() => _month = v),
                ),
              ),
            ],
          ),
          const SizedBox(height: 20),
          const Text('읽고 체크해 주세요'),
          const SizedBox(height: 8),
          terms.when(
            data: (List<String> lines) => Column(
              key: const Key('onboard_terms'),
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                for (int i = 0; i < lines.length; i++)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Text('${i + 1}. ${lines[i]}'),
                  ),
                CheckboxListTile(
                  key: const Key('onboard_agree_checkbox'),
                  contentPadding: EdgeInsets.zero,
                  value: _agree,
                  onChanged: (bool? v) => setState(() => _agree = v ?? false),
                  title: const Text('위 다섯 줄을 읽었고 동의해요'),
                ),
              ],
            ),
            loading: () => const LinearProgressIndicator(),
            // 동의 문구를 못 받으면 등록할 수 없다 — 다시 시도 버튼 하나
            error: (Object _, StackTrace _) => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                const Text('동의 문구를 받지 못했어요.', key: Key('onboard_terms_error')),
                TextButton(
                  onPressed: () => ref.invalidate(studentTermsProvider),
                  child: const Text('다시 시도'),
                ),
              ],
            ),
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(
                _error!,
                key: const Key('onboard_error'),
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          const SizedBox(height: 16),
          ElevatedButton(
            key: const Key('onboard_submit_button'),
            onPressed: _ready && terms.hasValue ? _submit : null,
            child: Text(_loading ? '등록하는 중…' : '등록하고 시작하기'),
          ),
          TextButton(
            key: const Key('onboard_returning_button'),
            onPressed: _loading ? null : widget.onReturning,
            child: const Text('이미 참여 중이에요'),
          ),
        ],
      ),
    );
  }
}
