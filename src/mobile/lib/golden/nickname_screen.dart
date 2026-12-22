// GP-1 닉네임 화면 — 텍스트 필드 1개 + 단원 선택(S69) + 시작 버튼(S6).
//
// 학생 식별자는 닉네임 문자열뿐이다. 실명·학교·학년은 묻지 않는다.
// 단원 선택은 서버 목록(`GET /golden/units`)으로만 그린다 — 앱 코드에 단원 이름·ID가 없다.
// 목록을 못 받으면 선택 없이 시작한다(서버 기본 단원).

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'golden_api.dart';
import 'golden_state.dart';

/// 닉네임 길이 상한 — 서버 계약(1~20자)과 같다.
const int kNicknameMaxLength = 20;

class NicknameScreen extends ConsumerStatefulWidget {
  const NicknameScreen({super.key, this.initialNickname, this.notice});

  /// (S81) 파일럿 온보딩 직후 닉네임 칸을 채워 둘 값 — 없으면 빈 칸(옛 흐름 그대로).
  final String? initialNickname;

  /// (S81) 안내 문구 대신 보일 한 줄(예: 등록 완료) — 없으면 옛 문구.
  final String? notice;

  @override
  ConsumerState<NicknameScreen> createState() => _NicknameScreenState();
}

class _NicknameScreenState extends ConsumerState<NicknameScreen> {
  late final TextEditingController _controller =
      TextEditingController(text: widget.initialNickname ?? '');

  /// 학생이 고른 단원 ID — 고르기 전에는 목록의 첫 단원을 쓴다.
  String? _picked;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  /// 지금 고른 단원 ID — 목록에 없는 값이면(목록이 바뀜) 첫 단원, 목록이 비었으면 null.
  String? _unitFrom(List<GoldenUnit> units) {
    if (units.isEmpty) return null;
    for (final GoldenUnit u in units) {
      if (u.unitId == _picked) return u.unitId;
    }
    return units.first.unitId;
  }

  void _start() {
    final List<GoldenUnit> units =
        ref.read(goldenUnitsProvider).value ?? const <GoldenUnit>[];
    ref.read(goldenProvider.notifier).start(_controller.text, unit: _unitFrom(units));
  }

  @override
  Widget build(BuildContext context) {
    final bool loading =
        ref.watch(goldenProvider.select((GoldenState s) => s.loading));
    final AsyncValue<List<GoldenUnit>> units = ref.watch(goldenUnitsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('와이매스 — 시작하기')),
      body: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Text(widget.notice ?? '닉네임만 입력하면 바로 시작해요.', key: const Key('golden_nickname_notice')),
            const SizedBox(height: 16),
            TextField(
              key: const Key('golden_nickname_field'),
              controller: _controller,
              maxLength: kNicknameMaxLength,
              textInputAction: TextInputAction.go,
              onSubmitted: (_) => _start(),
              decoration: const InputDecoration(
                labelText: '닉네임',
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 8),
            // 단원 선택 — 서버 목록 그대로(S69). 단원 수와 무관한 한 가지 모양이다.
            units.when(
              data: (List<GoldenUnit> list) {
                final String? current = _unitFrom(list);
                return Wrap(
                  key: const Key('golden_unit_list'),
                  spacing: 8,
                  runSpacing: 8,
                  children: <Widget>[
                    for (final GoldenUnit u in list)
                      ChoiceChip(
                        key: Key('golden_unit_${u.unitId}'),
                        label: Text(u.nameKo),
                        selected: u.unitId == current,
                        onSelected: (_) => setState(() => _picked = u.unitId),
                      ),
                  ],
                );
              },
              loading: () => const LinearProgressIndicator(),
              // 목록을 못 받아도 시작은 된다(서버 기본 단원) — 안내 한 줄만
              error: (Object _, StackTrace _) => const Text(
                '단원 목록을 받지 못했어요. 기본 단원으로 시작해요.',
                key: Key('golden_unit_list_error'),
              ),
            ),
            const SizedBox(height: 16),
            ElevatedButton(
              key: const Key('golden_start_button'),
              onPressed: loading ? null : _start,
              child: Text(loading ? '여는 중…' : '시작'),
            ),
          ],
        ),
      ),
    );
  }
}
