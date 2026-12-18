-- 사용량(S82) — 학생별 세션 수·문항 수. 상승 분석(S103)의 사용량 축 입력.
--
-- 학생 = 파일럿 대장(golden.pilot_student) 전원(중단 포함 · active 열로 구분). 닉네임은 내보내지 않고
--        student_id로만 낸다(평가 결과 assessment_result와 같은 키).
-- sessions          = 그 학생의 골든 세션 수(세션 = 문제 1개 이상을 연 것 · golden.sessions 1행).
-- problems_graded   = 판정까지 간 문항 수(golden.turns kind='graded' — 주간 리포트의 "푼 문항"과 같다).
-- problems_attempted = 답을 1번 이상 낸 문항 수(세션 × 문항의 서로 다른 쌍 · 판정 전 이탈 포함).
-- 기간 제한 없음(온보딩부터 지금까지). 결과는 golden/pilot/analysis/out/에 파일로 남긴다.
select
    ps.student_id,
    ps.cohort,
    to_char(date_trunc('week', ps.onboarded_at at time zone 'Asia/Seoul'), 'YYYY-MM-DD')
        as onboarding_week,
    ps.active,
    (
        select count(*)
        from golden.sessions as s
        where s.nickname = ps.nickname
    ) as sessions,
    (
        select count(*)
        from golden.turns as t
        join golden.sessions as s on s.session_id = t.session_id
        where s.nickname = ps.nickname and t.kind = 'graded'
    ) as problems_graded,
    (
        select count(distinct (t.session_id, t.problem_id))
        from golden.turns as t
        join golden.sessions as s on s.session_id = t.session_id
        where s.nickname = ps.nickname
    ) as problems_attempted
from golden.pilot_student as ps
order by onboarding_week, ps.cohort, ps.student_id;
