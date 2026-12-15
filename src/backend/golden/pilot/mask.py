"""학생 발화 개인정보 마스킹 필터(S80 · 규칙 · 클라우드 LLM 호출 전 훅).

**왜 있나**: 학생 발화는 골든 튜터 프롬프트에 실려 클라우드 LLM(OpenRouter 좌석)으로 간다.
4단계 공통 규칙 8은 "클라우드 LLM으로 가는 발화는 마스킹 필터를 거친 것뿐"이라고 정한다. 이 모듈이
그 필터다 — 결정론 정규식 · LLM 0회 · 실패하지 않는 순수 함수.

**가리는 것**(지시서 S80 할 일 ① · 계획서 §4-3) → 전부 `[가림]` 한 낱말로 바꾼다:

- 이메일 — `a.b@naver.com`·`a @ b.com`·`a골뱅이b.com`
- 주민번호 형식 — `090101-3123456`·`0901013123456`·`090101-3******`
- 전화번호 — `010-1234-5678`·`010.1234.5678`·`010 1234 5678`·`01012345678`·`+82 10-…`·`(02)123-4567`
  ·`공일공-…`(한글 앞자리)
- 학교명 — `○○중학교`·`○○고등학교`·`○○초등학교`·`○○여중`·`○○중`(뒤에 조사·학년이 와도) ·
  `○○고 2학년`·`○○초 다녀`
- 이름 + 부름말 — 한국어 2~4글자 뒤 `이`·`야`·`님`(지시서) + `아`(받침 있는 이름의 부름말 `지훈아`)
  + `가`(받침 없는 이름의 주격 `시우가` — 지시서 목록 밖이지만 누락 쪽이 더 위험해 더했다)

**과잉 허용 · 누락 불허**(지시서): 애매하면 가린다. 그래서 "이름 + 이" 규칙은 거의 모든 `낱말+이`
(주격 조사)에 걸리는데, 튜터가 문제를 읽지 못할 만큼 수학 낱말까지 가리지 않도록 **이름이 아닌
낱말 목록**(`NOT_NAME`)만 비켜 간다. 목록에는 흔한 이름과 겹치는 낱말을 넣지 않는다(`지수`·`정수`·
`상수`·`하나`는 이름이기도 해서 일부러 뺐다 — 그 낱말은 과잉으로 가려진다).

**가리지 않는 것**: 순환소수 숫자열(`0.3333333333`) — 점 뒤 숫자열은 전화·주민번호 규칙이 보지
않는다(유리수와 순환소수 단원). 주소는 지시서 목록 밖이라 이 필터가 가리지 않는다(`LATER.md`).

명령줄 없음. 호출부는 `golden/api.py`의 튜터 되묻기 분기 하나다(`mask`·`mask_turns`).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import replace
from typing import Literal

from golden.store import TurnRow

# 가린 자리에 넣는 낱말(공유 계약 — 지시서 「마스킹 필터」)
MASK = "[가림]"

PiiKind = Literal["email", "rrn", "phone", "school", "name"]

# ── 숫자·연락처 ─────────────────────────────────────────────────────────────
# 이메일 — `@` 앞뒤 공백·전각 `＠`·"골뱅이"도 받는다
_EMAIL = re.compile(
    r"[A-Za-z0-9._%+\-]+\s?(?:@|＠|골뱅이)\s?[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}"
)
# 주민번호 형식 — 앞 6자리 + (구분자) + 성별 1자리 + 6자리(숫자 또는 *)
# 앞이 숫자·점이면 보지 않는다(순환소수 숫자열 보호)
_RRN = re.compile(r"(?<![\d.])\d{6}\s?[-‐–—]?\s?[1-8][\d*＊]{6}(?![\d*])")
# 전화번호 구분자(하이픈 여러 종류·점·공백)
_SEP = r"[-‐–—.\s]{0,3}"
# 전화번호 — 국가번호(+82) 또는 0으로 시작하는 지역·휴대 번호(한글 "공일공"·"영일영" 포함)
_PHONE = re.compile(
    r"(?:\+\s?82" + _SEP + r"\(?0?\)?\s?\(?\d{1,2}\)?"
    r"|(?<![\d.])\(?0\d{1,2}\)?"
    r"|(?:공일공|영일영))" + _SEP + r"\d{3,4}" + _SEP + r"\d{4}(?!\d)"
)

# ── 학교 ────────────────────────────────────────────────────────────────────
# 이름 + 학교 종류(긴 꼴) — 언제나 가린다
_SCHOOL_FULL = re.compile(
    r"[가-힣A-Za-z0-9]{1,12}(?:중고등학교|중학교|고등학교|초등학교|여자중|여자고|여중|여고|고교|초교|중학)"
)
# 이름 + "중"(짧은 꼴) — 끝이거나 조사·학년·학생 낱말이 뒤따를 때
_SCHOOL_JUNG = re.compile(
    r"([가-힣]{2,8})중"
    r"(?=$|[^가-힣]|에서|에|이|은|는|을|를|의|생|다녀|다니|랑|하고|으로|학생|애들|친구|선생)"
)
# 이름 + "고"·"초"(짧은 꼴) — "그리고"·"하고"와 갈리도록 학년·다님·학생 낱말이 뒤따를 때만
_SCHOOL_GO_CHO = re.compile(
    r"([가-힣]{2,8})(?:고|초)(?=\s?(?:[1-6]\s?학년|학년|다녀|다니|학생|애들|친구|선생|에서\s?공부))"
)
# "…중" 앞이 이 낱말로 끝나면 학교가 아니라 "하는 중"이다(가리지 않는다)
_NOT_SCHOOL_PREFIX = (
    "계산",
    "공부",
    "생각",
    "수업",
    "시험",
    "풀이",
    "진행",
    "고민",
    "이해",
    "확인",
    "검산",
    "작성",
    "정리",
    "대화",
    "통화",
    "식사",
    "이동",
    "준비",
)

# ── 이름 + 부름말 ────────────────────────────────────────────────────────────
_NAME_PARTICLES = frozenset("이야님아가")
_HANGUL_RUN = re.compile(r"[가-힣]+")

# 이름이 아닌 낱말(부름말·조사 앞에 와도 가리지 않는다). 흔한 이름과 겹치는 낱말은 넣지 않는다 —
# 넣으면 그 이름이 누락된다(누락 불허). 예: 지수·정수·상수·하나·은수·민정은 일부러 없다.
NOT_NAME: frozenset[str] = frozenset(
    {
        # 수학 낱말(중2 1학기 5단원 · 3단계 glossary와 겹치는 것)
        "일차함수",
        "이차함수",
        "함수",
        "일차식",
        "이차식",
        "방정식",
        "일차방정식",
        "연립방정식",
        "연립일차방정식",
        "부등식",
        "일차부등식",
        "연립부등식",
        "등식",
        "항등식",
        "기울기",
        "절편",
        "그래프",
        "직선",
        "좌표",
        "좌표평면",
        "순서쌍",
        "대입",
        "이항",
        "계수",
        "상수항",
        "미지수",
        "변수",
        "분모",
        "분자",
        "분수",
        "소수",
        "순환소수",
        "유한소수",
        "무한소수",
        "순환마디",
        "유리수",
        "무리수",
        "자연수",
        "양수",
        "음수",
        "단항식",
        "다항식",
        "동류항",
        "거듭제곱",
        "곱셈",
        "나눗셈",
        "덧셈",
        "뺄셈",
        "괄호",
        "등호",
        "부등호",
        "해집합",
        "교점",
        "원점",
        "공식",
        "풀이",
        "과정",
        "전개",
        "인수",
        "약분",
        "통분",
        "비례",
        "정비례",
        "반비례",
        "일차",
        "이차",
        "연립",
        "정답",
        "오답",
        "문제",
        "숫자",
        "부호",
        "계산",
        "결과",
        "개념",
        "증가",
        "감소",
        "평행",
        "이상",
        "이하",
        "미만",
        "초과",
        "나머지",
        "개수",
        "시간",
        "거리",
        "속력",
        "속도",
        "가격",
        # 동사·형용사 꼴("곱해야"·"똑같이"·"괜찮아")
        "대입해",
        "곱해",
        "더해",
        "구해",
        "계산해",
        "정리해",
        "이항해",
        "전개해",
        "약분해",
        "통분해",
        "확인해",
        "생각해",
        "비교해",
        "어떻게해",
        "나눠",
        "풀어",
        "바꿔",
        "옮겨",
        "넣어",
        "찾아",
        "그려",
        "읽어",
        "만들어",
        "알아",
        "똑같",
        "괜찮",
        "가까",
        "깨끗",
        "틈틈",
        "일일",
        "번번",
        # 일상 낱말(부름말·주격이 붙어도 개인정보가 아니다)
        "아니",
        "그냥",
        "진짜",
        "정말",
        "혹시",
        "처음",
        "마지막",
        "이번",
        "다음",
        "이거",
        "그거",
        "저거",
        "무엇",
        "친구",
        "엄마",
        "아빠",
        "동생",
        "선배",
        "후배",
        "튜터",
        "우리",
        "너희",
        "저희",
        "누구",
        "자기",
        "그래서",
        "그러니까",
        "어디",
        "여기",
        "거기",
        "저기",
        "학년",
        "학생",
        "선생",
        "수업",
        "숙제",
        "공부",
        "시험",
        "질문",
        "힌트",
        "설명",
        "대답",
    }
)


def _not_name(stem: str) -> bool:
    """부름말 앞 낱말이 이름이 아닌 낱말인가 — 그대로 같거나 2글자 이상 목록 낱말로 끝나면 참."""
    if stem in NOT_NAME:
        return True
    # 서술격 "이"가 낀 꼴("기울기이야"·"계산중이야") — "이"를 뗀 앞말로 다시 본다
    # ("지훈이야"는 앞말 "지훈"이 목록에 없어 그대로 가려진다)
    if len(stem) >= 2 and stem.endswith("이") and _not_name(stem[:-1]):
        return True
    # "계산중이야"·"푸는중이야" — 학교 규칙이 비켜 간 "하는 중"이면 이름도 아니다
    before = stem[:-1]
    if stem.endswith("중") and (
        not before or before.endswith(_NOT_SCHOOL_PREFIX) or before.endswith("는")
    ):
        return True
    return any(stem.endswith(word) for word in NOT_NAME if len(word) >= 2)


def _name_spans(run: str) -> list[tuple[int, int]]:
    """한글 덩어리 하나 안에서 "2~4글자 + 이/야/님/아" 자리(가릴 구간) 목록.

    부름말 앞이 4글자보다 길면 바로 앞 4글자만 가린다(과잉 쪽 — "우리반민수야" → "우리[가림]").
    """
    spans: list[tuple[int, int]] = []
    for k in range(2, len(run)):
        if run[k] not in _NAME_PARTICLES:
            continue
        stem = run[:k]
        if _not_name(stem):
            continue
        spans.append((max(0, k - 4), k + 1))
    return spans


def _mask_names(text: str) -> tuple[str, bool]:
    """이름 + 부름말을 가린다. (결과, 하나라도 가렸는가)."""
    hit = False

    def repl(m: re.Match[str]) -> str:
        nonlocal hit
        run = m.group(0)
        spans = _name_spans(run)
        if not spans:
            return run
        hit = True
        # 겹치는 구간은 합친다
        merged: list[list[int]] = []
        for start, end in spans:
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        out: list[str] = []
        pos = 0
        for start, end in merged:
            out.append(run[pos:start])
            out.append(MASK)
            pos = end
        out.append(run[pos:])
        return "".join(out)

    return _HANGUL_RUN.sub(repl, text), hit


def _sub(pattern: re.Pattern[str], text: str) -> tuple[str, bool]:
    """정규식 일치를 전부 `[가림]`으로. (결과, 하나라도 가렸는가)."""
    out, count = pattern.subn(MASK, text)
    return out, count > 0


def _mask_school_short(text: str) -> tuple[str, bool]:
    """짧은 꼴 학교명(`○○중`·`○○고 2학년`) — "계산 중"류 앞말이면 비켜 간다."""
    hit = False

    def repl(m: re.Match[str]) -> str:
        nonlocal hit
        prefix = m.group(1)
        if prefix.endswith(_NOT_SCHOOL_PREFIX) or prefix.endswith("는"):
            return m.group(0)
        hit = True
        return MASK

    out = _SCHOOL_JUNG.sub(repl, text)
    out = _SCHOOL_GO_CHO.sub(repl, out)
    return out, hit


def mask_with_kinds(text: str) -> tuple[str, tuple[PiiKind, ...]]:
    """학생 발화 → (가린 글, 가린 종류 코드 목록). 종류 코드만 돌려준다(일치 문자열은 없다).

    순서가 중요하다: 이메일(숫자를 품는다) → 주민번호(13자리) → 전화 → 학교 → 이름.
    같은 글을 두 번 넣어도 결과가 같다(`[가림]`은 어느 규칙에도 다시 걸리지 않는다).
    """
    kinds: list[PiiKind] = []
    out = text
    for kind, pattern in (("email", _EMAIL), ("rrn", _RRN), ("phone", _PHONE)):
        out, hit = _sub(pattern, out)
        if hit:
            kinds.append(kind)  # type: ignore[arg-type]
    out, hit_full = _sub(_SCHOOL_FULL, out)
    out, hit_short = _mask_school_short(out)
    if hit_full or hit_short:
        kinds.append("school")
    out, hit_name = _mask_names(out)
    if hit_name:
        kinds.append("name")
    return out, tuple(kinds)


def mask(text: str) -> str:
    """학생 발화 → 개인정보를 `[가림]`으로 바꾼 글(클라우드 LLM으로 보내기 전에 부른다)."""
    return mask_with_kinds(text)[0]


def detect(text: str) -> tuple[PiiKind, ...]:
    """규칙이 찾은 개인정보 종류 코드(섀도 레코드용 — 원문·일치 문자열은 담지 않는다)."""
    return mask_with_kinds(text)[1]


def mask_turns(history: Sequence[TurnRow]) -> list[TurnRow]:
    """지난 대화의 학생 글을 가린 사본(튜터 프롬프트는 최근 3턴의 학생 글을 다시 싣는다).

    튜터 글은 이미 가린 프롬프트로 만든 LLM 문장이거나 고정 문장이라 그대로 둔다.
    DB의 원래 행은 바꾸지 않는다(사본만 만든다).
    """
    return [replace(turn, student_text=mask(turn.student_text)) for turn in history]
