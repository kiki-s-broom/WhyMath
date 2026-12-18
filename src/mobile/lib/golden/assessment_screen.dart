// 사전·사후 평가 화면(S82) — 10문항을 순서대로 · 튜터 없음 · 판정은 서버만 · 되돌아가기 없음.
//
// 언제 나오나: 파일럿 빌드(`--dart-define=PILOT_ASSESSMENT=true`)에서 세션을 연 뒤 서버
// `GET /golden/assessment/pending`이 `pre`(온보딩을 마치고 사전 평가 전) 또는 `post`(사후 스위치 켜짐)를
// 주면 문제 화면 대신 이 화면이 먼저 나온다. 그 밖(값이 null · 파일럿 아닌 빌드)이면 아무 일도 없다.
//
// 되돌아가기 없음: 앱바 뒤로 버튼을 그리지 않고(`automaticallyImplyLeading: false`) 시스템 뒤로 가기도
// 막는다(`PopScope(canPop: false)`). 이전 문항 목록·이동 버튼도 없다. 서버도 지금 차례 문항만 받는다(409).
// 시험 중에는 맞음/틀림을 보여 주지 않는다(서버도 주지 않는다) — 끝나면 "끝났어요" 한 줄만.
// 수학 로직 없음 — 입력을 서버로 보내기만 한다.

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/env.dart';
import 'golden_api.dart';
import 'problem_screen.dart' show StemText;

/// 파일럿 평가 화면을 켤지 — 빌드 때 `--dart-define=PILOT_ASSESSMENT=true`. 기본은 꺼짐(옛 흐름 그대로).
const bool kPilotAssessment = bool.fromEnvironment('PILOT_ASSESSMENT');

/// 평가 문항 1개(`GET /golden/assessment/next` · 정답·힌트 없음).
class AssessmentItem {
  const AssessmentItem({
    required this.itemId,
    required this.stem,
    required this.index,
    required this.total,
    this.answerKind = kAnswerKindNumber,
  });

  final String itemId;
  final String stem;
  final int index;
  final int total;
  final String answerKind;

  factory AssessmentItem.fromJson(Map<String, dynamic> json) => AssessmentItem(
        itemId: json['item_id'] as String,
        stem: json['stem'] as String,
        index: json['index'] as int,
        total: json['total'] as int,
        answerKind: json['answer_kind'] as String? ?? kAnswerKindNumber,
      );
}

/// 평가 API 클라이언트 — 골든 API 클래스와 따로 둔다(기존 테스트 가짜가 그대로 컴파일되게).
class AssessmentApi {
  AssessmentApi({Dio? dio})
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

  /// 지금 볼 평가 단계(`pre`·`post`) — 없으면 null.
  Future<String?> pending(String nickname) async {
    final Map<String, dynamic> json = await _call(
      () => _dio.get<Map<String, dynamic>>(
        '/golden/assessment/pending',
        queryParameters: <String, Object>{'nickname': nickname},
      ),
    );
    return json['phase'] as String?;
  }

  /// 평가를 연다(이미 열려 있으면 이어서) → 평가 ID.
  Future<String> start(String nickname, String phase) async {
    final Map<String, dynamic> json = await _call(
      () => _dio.post<Map<String, dynamic>>(
        '/golden/assessment/start',
        data: <String, Object>{'nickname': nickname, 'phase': phase},
      ),
    );
    return json['assessment_id'] as String;
  }

  /// 다음 문항 — 다 풀었으면 null.
  Future<AssessmentItem?> next(String assessmentId) async {
    final Map<String, dynamic> json = await _call(
      () => _dio.get<Map<String, dynamic>>(
        '/golden/assessment/next',
        queryParameters: <String, Object>{'assessment_id': assessmentId},
      ),
    );
    if (json['done'] == true) return null;
    return AssessmentItem.fromJson(json);
  }

  /// 지금 차례 문항의 답을 낸다(판정은 서버 · 결과는 받지 않는다).
  Future<void> answer(String assessmentId, String itemId, String text) async {
    await _call(
      () => _dio.post<Map<String, dynamic>>(
        '/golden/assessment/answer',
        data: <String, Object>{'assessment_id': assessmentId, 'item_id': itemId, 'text': text},
      ),
    );
  }

  /// 평가를 끝낸다(10문항을 다 낸 뒤).
  Future<void> finish(String assessmentId) async {
    await _call(
      () => _dio.post<Map<String, dynamic>>(
        '/golden/assessment/finish',
        data: <String, Object>{'assessment_id': assessmentId},
      ),
    );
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
      if (e.type == DioExceptionType.badResponse) {
        throw GoldenApiException('평가를 이어 가지 못했어요 (HTTP ${e.response?.statusCode}).');
      }
      throw const GoldenApiException(kServerUnreachableMessage);
    }
  }
}

/// 평가 화면 상태(불변).
class AssessmentState {
  const AssessmentState({
    this.checked = false,
    this.phase,
    this.assessmentId,
    this.item,
    this.finished = false,
    this.loading = false,
    this.error,
  });

  /// pending 확인을 끝냈는지(끝나기 전에는 문제 화면을 보이지 않는다).
  final bool checked;

  /// 진행 중인 단계(`pre`·`post`) — null이면 평가 없음.
  final String? phase;
  final String? assessmentId;
  final AssessmentItem? item;

  /// 10문항을 다 내고 끝냈는지 — "끝났어요" 화면.
  final bool finished;
  final bool loading;
  final String? error;

  /// 평가 화면을 보여야 하는지(확인 전 · 진행 중 · 끝남 안내).
  bool get showing => !checked || phase != null;
}

/// 평가 API — 테스트는 `assessmentApiProvider.overrideWithValue(가짜)`로 바꾼다.
final Provider<AssessmentApi> assessmentApiProvider =
    Provider<AssessmentApi>((Ref ref) => AssessmentApi());

final NotifierProvider<AssessmentNotifier, AssessmentState> assessmentProvider =
    NotifierProvider<AssessmentNotifier, AssessmentState>(AssessmentNotifier.new);

class AssessmentNotifier extends Notifier<AssessmentState> {
  @override
  AssessmentState build() => const AssessmentState();

  AssessmentApi get _api => ref.read(assessmentApiProvider);

  /// 세션을 연 뒤 한 번 — 볼 평가가 있으면 열고 첫 문항을 받는다.
  Future<void> check(String nickname) async {
    if (state.loading) return;
    state = const AssessmentState(loading: true);
    try {
      final String? phase = await _api.pending(nickname);
      if (phase == null) {
        state = const AssessmentState(checked: true);
        return;
      }
      final String id = await _api.start(nickname, phase);
      final AssessmentItem? item = await _api.next(id);
      state = AssessmentState(checked: true, phase: phase, assessmentId: id, item: item);
      if (item == null) await _finish();
    } on GoldenApiException catch (e) {
      state = AssessmentState(error: e.message);
    } on FormatException {
      state = const AssessmentState(error: '서버 응답을 읽지 못했어요.');
    }
  }

  /// 지금 문항의 답을 내고 다음 문항으로(앞으로만 간다).
  Future<void> submit(String text) async {
    final String body = text.trim();
    final String? id = state.assessmentId;
    final AssessmentItem? item = state.item;
    if (body.isEmpty || id == null || item == null || state.loading) return;
    state = AssessmentState(
      checked: true,
      phase: state.phase,
      assessmentId: id,
      item: item,
      loading: true,
    );
    try {
      await _api.answer(id, item.itemId, body);
      final AssessmentItem? next = await _api.next(id);
      state = AssessmentState(checked: true, phase: state.phase, assessmentId: id, item: next);
      if (next == null) await _finish();
    } on GoldenApiException catch (e) {
      // 어디서 끊겼는지 앱이 추측하지 않는다 — "다시 시도"가 서버에서 지금 차례 문항을 다시 받는다
      state = AssessmentState(error: e.message);
    } on FormatException {
      state = const AssessmentState(error: '서버 응답을 읽지 못했어요.');
    }
  }

  Future<void> _finish() async {
    final String? id = state.assessmentId;
    if (id == null) return;
    await _api.finish(id);
    state = AssessmentState(checked: true, phase: state.phase, assessmentId: id, finished: true);
  }

  /// "문제 풀러 가기" — 평가 화면을 닫는다.
  void close() {
    state = const AssessmentState(checked: true);
  }
}

/// 파일럿 빌드에서만 끼는 문 — 볼 평가가 있으면 평가 화면, 없으면 [child](문제·결과 화면).
class AssessmentGate extends ConsumerStatefulWidget {
  const AssessmentGate({super.key, required this.nickname, required this.child});

  final String nickname;
  final Widget child;

  @override
  ConsumerState<AssessmentGate> createState() => _AssessmentGateState();
}

class _AssessmentGateState extends ConsumerState<AssessmentGate> {
  @override
  void initState() {
    super.initState();
    // 첫 프레임 뒤에 확인한다(빌드 중 상태 변경 금지)
    WidgetsBinding.instance.addPostFrameCallback(
      (_) => ref.read(assessmentProvider.notifier).check(widget.nickname),
    );
  }

  @override
  Widget build(BuildContext context) {
    final bool showing = ref.watch(assessmentProvider.select((AssessmentState s) => s.showing));
    return showing ? AssessmentScreen(nickname: widget.nickname) : widget.child;
  }
}

class AssessmentScreen extends ConsumerStatefulWidget {
  const AssessmentScreen({super.key, required this.nickname});

  final String nickname;

  @override
  ConsumerState<AssessmentScreen> createState() => _AssessmentScreenState();
}

class _AssessmentScreenState extends ConsumerState<AssessmentScreen> {
  final TextEditingController _controller = TextEditingController();

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit() {
    final String text = _controller.text;
    if (text.trim().isEmpty) return;
    _controller.clear();
    ref.read(assessmentProvider.notifier).submit(text);
  }

  @override
  Widget build(BuildContext context) {
    final AssessmentState s = ref.watch(assessmentProvider);
    final AssessmentItem? item = s.item;
    final String title = s.phase == 'post' ? '마무리 평가' : '시작 평가';
    final String? guide = item == null ? null : kAnswerInputGuides[item.answerKind];

    Widget body;
    if (s.finished) {
      body = Column(
        mainAxisAlignment: MainAxisAlignment.center,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          const Text('평가를 마쳤어요. 이제 문제를 풀어 볼까요?', key: Key('assessment_done')),
          const SizedBox(height: 16),
          ElevatedButton(
            key: const Key('assessment_close_button'),
            onPressed: () => ref.read(assessmentProvider.notifier).close(),
            child: const Text('문제 풀러 가기'),
          ),
        ],
      );
    } else if (item == null) {
      // 확인 중이거나 오류 — 오류면 다시 시도 버튼 하나
      body = Column(
        mainAxisAlignment: MainAxisAlignment.center,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          if (s.error == null) const LinearProgressIndicator(),
          if (s.error != null) Text(s.error!, key: const Key('assessment_error')),
          if (s.error != null)
            ElevatedButton(
              key: const Key('assessment_retry_button'),
              onPressed: () => ref.read(assessmentProvider.notifier).check(widget.nickname),
              child: const Text('다시 시도'),
            ),
        ],
      );
    } else {
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            '${item.index}/${item.total} · 도움 없이 혼자 풀어요. 낸 답은 고칠 수 없어요.',
            key: const Key('assessment_position'),
            style: Theme.of(context).textTheme.labelMedium,
          ),
          const SizedBox(height: 16),
          StemText(item.stem, key: const Key('assessment_stem')),
          const Spacer(),
          if (s.error != null) Text(s.error!, key: const Key('assessment_error')),
          if (s.loading) const LinearProgressIndicator(),
          if (guide != null)
            Text(guide, style: Theme.of(context).textTheme.labelMedium),
          const SizedBox(height: 8),
          Row(
            children: <Widget>[
              Expanded(
                child: TextField(
                  key: const Key('assessment_answer_field'),
                  controller: _controller,
                  enabled: !s.loading,
                  textInputAction: TextInputAction.done,
                  onSubmitted: (_) => _submit(),
                  decoration: const InputDecoration(
                    hintText: '답을 적어 보세요',
                    border: OutlineInputBorder(),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              ElevatedButton(
                key: const Key('assessment_submit_button'),
                onPressed: s.loading ? null : _submit,
                child: const Text('내기'),
              ),
            ],
          ),
        ],
      );
    }

    // 되돌아가기 없음 — 시스템 뒤로 가기를 막고 앱바에 뒤로 버튼을 그리지 않는다
    return PopScope(
      canPop: false,
      child: Scaffold(
        appBar: AppBar(title: Text(title), automaticallyImplyLeading: false),
        body: SafeArea(
          child: Padding(padding: const EdgeInsets.all(24), child: body),
        ),
      ),
    );
  }
}
