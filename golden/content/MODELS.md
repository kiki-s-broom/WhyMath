# 문항 파이프라인 모델 좌석 (S36 · 2026-11-29 · 하네스 GOLD-45)

> **제안값이다(Kiki 확인 전).** 지시문 S36 할 일 10은 Kiki에게 좌석을 묻고, 답이 없으면 제안값으로 두고 "제안값"이라고 적으라고 했다. 이 세션은 예약 실행(`golden/AUTO_RUN.md`)이라 묻고 기다리지 않고 제안값으로 두었다(`golden/DECISIONS_AUTO.md` S36 줄). Kiki가 바꾸면 이 표와 환경변수만 바꾸면 된다.

| 역할 | 환경변수 | 제안 좌석 | 실제 모델(2026-11-29 저장소 기준) | 경유 |
| --- | --- | --- | --- | --- |
| 생성 A | `GOLDEN_GEN_MODEL_A` | `cloud_mid` | OpenRouter `deepseek/deepseek-v4.1-flash`(공급사 deepinfra 고정 · `config.py` `openrouter_model_mid`) | `build_cloud_provider()` + `Router.route` |
| 생성 B | `GOLDEN_GEN_MODEL_B` | 로컬 Ollama 확정 모델 | `qwen2.5:7b`(1단계 S18이 확정한 학생 모델 · `golden/sim/student.py` `DEFAULT_STUDENT_MODEL`) | `OllamaProvider`(로컬) |
| 검토 A | `GOLDEN_REVIEW_MODEL_A` | `cloud_high` | OpenRouter `deepseek/deepseek-v4-pro`(`openrouter_model_high` · CLAUDE.md 스택 표가 "미확인 핀 · 단가 미등재"로 적은 좌석) | `build_cloud_provider()` + `Router.route` |
| 검토 B | `GOLDEN_REVIEW_MODEL_B` | 로컬 다른 모델 | `qwen3:30b-a3b`(L3 라우터 QUALITY 핀 · `l3/router.py`) | `OllamaProvider`(로컬) |

## 최소 조건 확인 (지시문 공통 규칙 9)

- 생성기 둘이 다르다 — `deepseek-v4.1-flash` ≠ `qwen2.5:7b` · 예.
- 검토기 둘이 생성기와 다르다 — `deepseek-v4-pro`·`qwen3:30b-a3b`는 생성기 두 모델과 다르다 · 예.
- 네 모델이 모두 다르다(이상적인 조건)는 충족하지만, 생성 A와 검토 A는 같은 회사(DeepSeek) 계열이다. 서로를 덜 의심할 수 있다는 점을 S38 불일치율을 읽을 때 함께 본다.

## 아직 모르는 것

- **Anthropic 좌석:** 2026-12-31까지 Anthropic API 사용 중단(ARCH-66)이다. 2단계는 2027-01이므로 재개 판정 `G-arch66-anthropic-api-pause-review` 결과에 따라 Claude 좌석을 검토 A로 쓸 수 있다. 지금은 넣지 않았다.
- **`cloud_high` 단가:** 단가가 등재돼 있지 않아 비용 메트릭(S39·S48)의 그 좌석 몫은 "미측정"이 될 수 있다.
- **생성 B와 학생 모델이 같다:** `qwen2.5:7b`는 1단계 시뮬레이터 학생 모델이기도 하다. 그 모델이 만든 문항을 같은 모델 학생이 푸는 셈이라, S40 AI 회귀의 정답률을 읽을 때 이 점을 적는다.
- 테스트와 CI는 실제 LLM을 부르지 않는다(`GOLDEN_FAKE_LLM=1`이면 생성기·검토기 모두 고정 대본).
