# 파일럿 앱 빌드 CHECKLIST — 빌드마다 네 줄

> S81(2026-12-22) 작성. 공통 규칙 9(Apple Kids 규칙 선적용). **TestFlight·Play에 올리는 빌드마다** 이 네 줄을 다시 확인하고
> 아래 「빌드 기록」 표에 한 줄을 더한다. 하나라도 "아니오"면 그 빌드는 올리지 않는다.
> 운영 5주(S86~S100) 동안은 결함 수정 빌드만 올린다(공통 규칙 5).

## 네 줄

| # | 확인할 것 | 판정 | 근거(실측 명령·파일) |
| --- | --- | --- | --- |
| 1 | 제3자 분석·광고 SDK 없음 | **예** | `src/mobile/pubspec.lock` 1,271줄에서 firebase·analytics·admob·google_mobile_ads·sentry·crashlytics·amplitude·mixpanel·appsflyer·adjust·facebook·branch·onesignal·segment·datadog **0건**(2026-12-22 `grep -E` 실측). `pubspec.yaml` 직접 의존 16개에도 없다. `core/env.dart`의 `SENTRY_DSN` 상수는 패키지가 없어 쓰이지 않는다 |
| 2 | 앱 안 외부 링크 없음 | **예** | 파일럿 진입점(`lib/main_golden.dart` → `lib/golden/*.dart`)이 import하는 패키지는 `flutter`·`flutter_riverpod`·`dio`·`flutter_math_fork`와 `core/env.dart`뿐 — `url_launcher` 의존 없음 · `webview_flutter`·`image_picker`는 의존에 있으나 골든 진입 경로가 import하지 않는다 · 골든 Dart 파일의 `http(s)://` 문자열은 `main_golden.dart` 주석 1줄뿐(2026-12-22 실측) |
| 3 | 수집 항목 셋뿐 · 권한 요청 없음 | **예(Android · 빌드 실측 2026-12-23) · 미측정(iOS)** | 앱이 받는 개인정보 = 닉네임·생년월(온보딩 화면 `lib/golden/onboarding_screen.dart` — 참여 코드는 개인정보가 아니다) · 보호자 이메일은 앱이 아니라 관리 초대(`POST /pilot/invite`)로만 들어간다. 실명·전화·학교 입력란 없음. **Android 권한**: `AndroidManifest.xml`의 `uses-permission`은 `INTERNET` 1개 · 플러그인 7개(`image_picker_android`·`webview_flutter_android`·`flutter_secure_storage` 등) 매니페스트의 권한 추가 0건 · 병합된 release 매니페스트는 아래 「Android 빌드 실측」. **iOS**: 저장소에 `src/mobile/ios/`가 없어 `Info.plist` 사용 설명 키를 셀 수 없다 — iOS 경로 결정 뒤 첫 빌드에서 잰다(`golden/reports_phase4/S81/런북.md` iOS 절) |
| 4 | 보호자 동의 없는 14세 미만 진행 불가 | **예** | 서버: `POST /pilot/onboard`가 만 14세 미만 · `consented_at` 없음이면 403 「만 14세 미만은 보호자 동의가 끝나야 시작할 수 있어요」(S79 · `tests/golden/pilot/test_consent.py` · Kiki 머신 리허설에서 만 13세 동의 전 403 실측). 앱: 그 문장을 그대로 보이고 등록 화면에 머문다(`src/mobile/test/golden/onboarding_test.dart` ③) · 나이 계산은 서버만 한다 |

## Android 빌드 실측

- 클라우드 세션(2026-12-22): 빌드 못 함 — 이 환경 네트워크가 Android SDK 배포처(`dl.google.com`)를 막는다. 대신 소스 실측: `src/mobile/android/app/src/main/AndroidManifest.xml`의 `uses-permission` = `INTERNET` 1개 · 의존 플러그인 7개의 `android/src/main/AndroidManifest.xml`에 권한 0건.
- Kiki PC 빌드(2026-12-23 · main `2976492b7` · 런북 P1) `aapt dump permissions` 출력 4줄: `package: app.whymath.korean_math_app` · `uses-permission: name='android.permission.INTERNET'` · `permission: app.whymath.korean_math_app.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION` · `uses-permission: name='app.whymath.korean_math_app.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION'`.
- 판정: 사용자에게 묻는 권한은 `INTERNET` 1개 → 3번 **예**. 나머지 둘은 AndroidX Core(1.9+)가 동적 리시버 보호용으로 자동 정의하는 **앱 자기 전용 signature 권한**이다 — 같은 서명의 앱만 쓰고 허용 창이 뜨지 않으며 개인정보에 닿지 않는다. 앞서 적은 "INTERNET 한 줄뿐이어야"는 이 자동 권한을 몰랐던 예상이라 바로잡는다.

## 빌드 기록

| 날짜 | 플랫폼 | 빌드 번호(`version`) | 커밋 | 네 줄 | 올린 곳 | 비고 |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-23 | Android(APK release · 개발 키 서명) | `pubspec.yaml` 그대로 | `2976492b7` | 예·예·예·예 | 스토어 아님 — Kiki 기기 직접 설치(POCO X3 NFC) | sha256 앞 12자 `AC8E638C8655` · 53.9MB · 플래그 `PILOT_ONBOARDING`·`PILOT_ASSESSMENT` · `API_URL=https://pilot.eosfab.com` |
