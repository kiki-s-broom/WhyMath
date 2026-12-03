# 문항 파이프라인 모델 좌석 (S36 · 2026-11-29 · 하네스 GOLD-45)

> **제안값이다(Kiki 확인 전).** 지시문 S36 할 일 10은 Kiki에게 좌석을 묻고, 답이 없으면 제안값으로 두고 "제안값"이라고 적으라고 했다. 이 세션은 예약 실행(`golden/AUTO_RUN.md`)이라 묻고 기다리지 않고 제안값으로 두었다(`golden/DECISIONS_AUTO.md` S36 줄). Kiki가 바꾸면 이 표와 환경변수만 바꾸면 된다.

| 역할 | 환경변수 | 제안 좌석 | 실제 모델(2026-11-29 저장소 기준) | 경유 |
| --- | --- | --- | --- | --- |
| 생성 A | `GOLDEN_GEN_MODEL_A` | `cloud_mid` | OpenRouter `deepseek/deepseek-v4.1-flash`(공급사 deepinfra 고정 · `config.py` `openrouter_model_mid`) | `build_cloud_provider()` + `Router.route` |
| 생성 B | `GOLDEN_GEN_MODEL_B` | 로컬 강한 모델 | `qwen3-coder:30b`(MoE · 생각 없음) — **S37 진단 뒤 바꿈(2026-11-30)**. 처음 값 `qwen3:30b-a3b`(L3 라우터 QUALITY 핀)는 Kiki 머신 판이 생각 전용이라 `think=False`에도 출력 상한을 생각 글로 다 썼다 | `FixedModelOllamaProvider`(로컬 · 골든 복사본) |
| 검토 A | `GOLDEN_REVIEW_MODEL_A` | `cloud_high` | OpenRouter `deepseek/deepseek-v4-pro`(`openrouter_model_high` · CLAUDE.md 스택 표가 "미확인 핀 · 단가 미등재"로 적은 좌석) | `build_cloud_provider()` + `Router.route` |
| 검토 B | `GOLDEN_REVIEW_MODEL_B` | 로컬 다른 모델 | `qwen3:32b`(생각 끔 `think=False`) — **S57에서 바꿈(2026-12-03 · 아래 「S57 검토 B 교체」)**. 이전 값 `qwen2.5:7b`(1단계 학생 모델 · S37에서 생성 B와 맞바꿈)는 2단계 실측에서 변별력이 없었다 | `FixedModelOllamaProvider`(로컬) |

## 최소 조건 확인 (지시문 공통 규칙 9)

- 생성기 둘이 다르다 — `deepseek-v4.1-flash` ≠ `qwen3-coder:30b` · 예.
- 검토기 둘이 생성기와 다르다 — `deepseek-v4-pro`·`qwen3:32b`(S57부터 · 이전 `qwen2.5:7b`)는 생성기 두 모델(`deepseek-v4.1-flash`·`qwen3-coder:30b`)과 다르다 · 예.
- 네 모델이 모두 다르다(이상적인 조건)는 충족하지만, 생성 A와 검토 A는 같은 회사(DeepSeek) 계열이다. 서로를 덜 의심할 수 있다는 점을 S38 불일치율을 읽을 때 함께 본다.

## 아직 모르는 것

- **Anthropic 좌석:** 2026-12-31까지 Anthropic API 사용 중단(ARCH-66)이다. 2단계는 2027-01이므로 재개 판정 `G-arch66-anthropic-api-pause-review` 결과에 따라 Claude 좌석을 검토 A로 쓸 수 있다. 지금은 넣지 않았다.
- **`cloud_high` 단가:** 단가가 등재돼 있지 않아 비용 메트릭(S39·S48)의 그 좌석 몫은 "미측정"이 될 수 있다.
- **S37에서 생성 B와 검토 B를 맞바꿨다(2026-11-29 · 세션이 Kiki에게 추천 · 따로 말씀 없으면 적용한다고 알림 · `golden/DECISIONS_AUTO.md` S37 줄).** 이유 둘: ①문항 만들기는 루브릭 0/1 채점보다 어렵다 — F-Q2를 공정하게 재려면 생성기가 강해야 한다(7b로 만들면 수율이 "AI가 못 한다"가 아니라 "작은 모델을 골랐다"를 잰다) ②`qwen2.5:7b`는 1단계 시뮬레이터 학생 모델이다 — 같은 모델이 만든 문항을 같은 모델 학생이 풀면 S40 정답률이 오염된다. 검토 쪽은 S40과 겹치지 않는다.
- **계열 겹침:** 어떻게 짜도 DeepSeek 둘·Qwen 둘이다(라우터에 등록된 계열이 둘뿐). S38은 검토기마다 자기 계열이 만든 후보의 통과율을 따로 센다.
- 테스트와 CI는 실제 LLM을 부르지 않는다(`GOLDEN_FAKE_LLM=1`이면 생성기·검토기 모두 고정 대본).
- **S37 진단으로 생성 B를 바꿨다(2026-11-30 · `golden/reports_phase2/S37/보고.md` 8절 · `golden/DECISIONS_AUTO.md` S37 진단 줄).** Kiki 머신 진단(후보 1개 요청 한 번씩): `qwen3:30b-a3b` 36.2초·출력 2048토큰 상한에서 잘림·읽힌 후보 0(생각 전용 판) · `qwen3:32b` 22.5초·후보 1 · `qwen3:8b` 6.7초·후보 1이나 칸 모양 틀림 · `qwen2.5:14b` 12.8초·후보 1(검토 B·학생 모델과 같은 계열) · `qwen3-coder:30b` 4.2초·후보 1. 60초 제한 안에서 3개 묶음에 여유가 가장 크고, 생각을 하지 않으며, 학생 모델 계열과 다른 `qwen3-coder:30b`를 골랐다. 코드 특화 모델이라 문항 품질은 S38 V1~V4가 잰다. 다른 좌석을 쓰려면 `GOLDEN_GEN_MODEL_B`만 바꾸면 된다(`qwen3:32b`면 3개 묶음이 60초에 닿을 수 있다).
- **S57 검토 B 교체(2026-12-03 · Kiki 결정 ① · 파이프라인 부분 재설계).** 2단계 실측(`golden/content/verify_report.json` · V4 도달 68 · 합의 14 · 불일치 54 · 불일치율 79.4%)에서 검토기별 만점(5/5) 비율이 갈렸다 — 검토 A `deepseek-v4-pro`는 생성 A 후보 12/43(27.9%)·생성 B 후보 3/25(12%), 검토 B `qwen2.5:7b`는 생성 A 42/43(97.7%)·생성 B 15/25(60%). 검토 B가 거의 다 통과시켜 불일치의 대부분이 "A는 깎고 B는 만점"이었다 — 불일치율의 뿌리는 검토 B의 변별력이다. 그래서 **좌석만** 바꾼다: 검토 B 기본값 `qwen3:32b`(`src/backend/golden/content/verify.py` `DEFAULT_REVIEW_SEATS`). 고른 까닭 셋: ①S37 Kiki 머신 진단(위 줄)에서 22.5초·후보 1 정상(생각 끔) — 검토는 출력이 짧아 60초 제한에 여유가 있다 ②학생 모델(`qwen2.5:7b`) 계열과 다르다(S40 정답률 오염 없음) ③생성기 두 모델과 다르다. **바꾸지 않은 것:** 합의 규칙(`classify` · 둘 다 5/5 합의 · 둘 다 3 이하 탈락) · 임계값 · 검토 프롬프트(2단계 연립방정식 프롬프트는 바이트까지 같다 — 해시를 테스트가 동결). 계열 겹침은 남는다(검토 B·생성 B 모두 Qwen3 계열 — 보고의 `reviewer_full_rate_by_gen_seat`로 계속 본다). 효과는 S57 실제 실행(세 번째 단원)의 검토기별 만점 비율·불일치율로 S58이 판정한다. 되돌리려면 `GOLDEN_REVIEW_MODEL_B=qwen2.5:7b`.
