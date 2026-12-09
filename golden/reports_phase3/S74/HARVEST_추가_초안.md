# HARVEST.md 추가 초안 (S74) — 삭제 PR 머지 때 붙인다

> **아직 HARVEST.md에 붙이지 않는다.** 삭제 전에 붙이면 거짓이 된다. 삭제 PR(`git tag legacy-archive-2027-03` 뒤)이 머지될 때 아래 절을 `golden/HARVEST.md` 끝에 그대로 붙이고, `<머지 기준 main>`·`<날짜>`만 채운다. 숫자의 근거 = `golden/reports_phase3/S74/판정표.md`(판정 기준 `b9f30290` = main `c00bbffe` + S74 착수 기록 2커밋). 삭제 PR이 목록을 바꾸면(예: Kiki 결정으로 ②′ 보존을 뺌) 숫자도 판정표에서 다시 센다.

---

## /legacy 판정·삭제 (S74 · 3단계 · <날짜> · 기준 main `<머지 기준 main>` · 판정 기준 `b9f30290` · 태그 `legacy-archive-2027-03` · 인용 F-Q3)

- **방법:** 세 질문(①지난 12주 golden/이 import했는가 ②LATER.md에 "4·5단계 필요"로 적혀 있는가 ③데이터(문항·오개념·그래프·패턴)인가)을 `golden/LEGACY_MANIFEST.txt` 890개에 적용했다. 보조로 ①′(tests/golden·golden 도구가 직접 씀)와 ②′(4단계 지시서 `spec_phase4.md`가 세션 번호와 함께 재사용을 적음)를 보존 사유로 넣었고, 보존 모듈이 import하는 옛 모듈(보존 폐포)도 남겼다. 측정 `python -m golden.measure_unreferenced` exit 0 — 목록에 있는데 지금 golden이 import하는 모듈 0개.
- **숫자 — 가져온 N · 버린 M · 삭제 K:** N = 21행(옛 자산 14건) · M = 43행(옛 자산 38행) · **K = 492**(백엔드 418모듈 181,203줄 + Flutter 74파일 10,931줄 = 192,134줄). N·M은 이 파일의 `| 가져온 것 | 버린 것 | 이유 | 세션 |` 표 행을 센 값이다(표기 규칙이 없어 추정 · 판정표 6절).
- **보존 398모듈(121,018줄):** ① 94 · ①′ 144(씨앗 17 + 폐포 127) · ② 0 · ②′ 134(씨앗 5 + 폐포 129) · ③ 26(씨앗 7 + 폐포 19). 데이터 파일 `l4/misconception/probes_v1.jsonl`과 `data/corpus/`는 지우지 않았다.
- **복구:** 태그 `legacy-archive-2027-03`에서 `git checkout legacy-archive-2027-03 -- <경로>`로 복구 · 이 파일에 '복구' 한 줄 · 2주 안에 복구 3건을 넘으면 기준부터 고친다.

| 가져온 것 | 버린 것 | 이유 | 세션 |
| --- | --- | --- | --- |
| 없음 | `whymath_backend/app.py`(1모듈 · 1,668줄 · 옛 `create_app`) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | `whymath_backend/l5/`(10모듈 · 1,634줄 · OCR) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | `whymath_backend/whs/`(14모듈 · 3,854줄 · WH-S 솔버) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | `whymath_backend/harness/` 중 142모듈 · 68,887줄(남김 21 — ①′·②′·③과 그 폐포) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님(③ 데이터 3개는 남김) | S74 |
| 없음 | `whymath_backend/l3/` 중 92모듈 · 46,762줄 — `l3/dsl/`·`l3/queue/`·`l3/render/` 통째 + 파일 74개(남김 68) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | `whymath_backend/ops/` 중 33모듈 · 26,166줄(남김 5 — `uptime_probe`와 그 폐포) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | `whymath_backend/l1/` 중 51모듈 · 10,766줄 — `l1/{atom_probe,concept_content,formula_graph,pedagogy,problem_type_graph,skill_graph,strategy_graph}/` 통째 + 파일 24개(남김 45) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님(적재기만 지움 · 데이터 `data/corpus/`는 남음) | S74 |
| 없음 | `whymath_backend/l4/` 중 33모듈 · 10,233줄 — `l4/pedagogy/adaptive/` 통째 + 파일 30개(남김 67) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님(오개념 카탈로그·낭독 사전은 남김) | S74 |
| 없음 | `whymath_backend/api/` 중 27모듈 · 8,502줄(남김 29 — `_crypto`·`_intent_shadow`와 `api/__init__` 폐포) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | `whymath_backend/privacy/` 중 5모듈 · 1,017줄 — `authorize`·`dialogue_content_backfill`·`retention`·`retention_purge_cli`·`student_work_backfill` | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 · **옛 DB 보존 기간 파기와 묶은 Kiki 확인 뒤**(판정표 8절 3) | S74 |
| 없음 | `whymath_backend/schema/` 중 6모듈 · 916줄 — `analytics_event`·`cms_access`·`concept_lifecycle`·`corpus_provenance`·`problem_metadata`·`unit_dsl` | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | `whymath_backend/l2/` 중 3모듈 · 497줄 — `calibrate_items`·`concept_exposure`·`evidence_event_store` | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | `whymath_backend/db/schema_version.py`(1모듈 · 301줄) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님(코드 등록부) | S74 |
| 없음 | Flutter `src/mobile/lib/features/chat/`(24파일 · 4,922줄) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | Flutter `src/mobile/lib/features/{auth,ocr,onboarding,problems,profile,reports,explore,home,verify}/`(37파일 · 4,473줄) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음 | Flutter `src/mobile/lib/core/` 중 6파일 · 828줄(`env.dart`는 골든이 써서 남김) · `shared/`(2파일 · 525줄) · `theme/`(3파일 · 120줄) · `app.dart`(30줄) · `main.dart`(33줄) | 삭제: 12주 미참조, LATER 미기재 · 데이터 아님 | S74 |
| 없음(보존) | 옛 모듈 398개(121,018줄)는 남김 — ① 94 · ①′ 144 · ②′ 134 · ③ 26 | 세 질문 중 하나가 "예"이거나 그 모듈이 import하는 옛 모듈. 목록 = 판정표 부록 · `판정_모듈별.tsv` | S74 |
