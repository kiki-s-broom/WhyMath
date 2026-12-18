-- 리텐션(S82 · 지시서 용어 표 정의 그대로) — 온보딩 주(코호트)별 2·3·4주 리텐션.
--
-- 분모 = 사전 평가까지 마친 학생(golden.assessment_result phase='pre' · finished_at 있음).
--        중단(withdrawn)한 학생도 분모에 그대로 남는다(정의에 없는 제외를 하지 않는다).
-- 분자 = 온보딩 주를 1주차로 세어 N주차에 세션을 1회 이상 시작한 학생.
--        세션 = 문제 1개 이상을 연 것 — 앱은 세션을 열자마자 첫 문제를 받으므로 golden.sessions 1행으로 센다.
-- 주(週) = 서울 시각 월요일 00:00에 시작한다. N주차 창 = 그 주 월요일 00:00 ~ 토요일 00:00(월~금)
--        — 정의의 4주차 날짜(4/12~4/16 = 월~금)를 그대로 따른다. 운영은 월·수·금뿐이다.
-- 코호트 = 온보딩 주(onboarding_week) × 코호트 이름(pilot_student.cohort — A·B·ai).
--        온보딩이 2주차로 밀린 학생은 자기 온보딩 주가 1주차라 자동으로 따로 묶인다.
-- 결과 숫자는 손으로 옮기지 않는다 — 이 쿼리 결과를 golden/pilot/analysis/out/에 파일로 남긴다.
-- AI 코호트 기간의 값은 실행 일정이 정한 설계값이다(실학생 대체 결정 — 게이트 칸에 넣지 않는다).
with pre_done as (
    select distinct ar.student_id
    from golden.assessment_result as ar
    where ar.phase = 'pre' and ar.finished_at is not null
),
base as (
    select
        ps.student_id,
        ps.nickname,
        ps.cohort,
        date_trunc('week', ps.onboarded_at at time zone 'Asia/Seoul') as week1_start
    from golden.pilot_student as ps
    join pre_done on pre_done.student_id = ps.student_id
),
flags as (
    select
        b.student_id,
        b.cohort,
        b.week1_start,
        w.n as week_no,
        exists (
            select 1
            from golden.sessions as s
            where s.nickname = b.nickname
              and (s.created_at at time zone 'Asia/Seoul')
                  >= b.week1_start + (w.n - 1) * interval '7 days'
              and (s.created_at at time zone 'Asia/Seoul')
                  < b.week1_start + (w.n - 1) * interval '7 days' + interval '5 days'
        ) as retained
    from base as b
    cross join (values (2), (3), (4)) as w (n)
)
select
    to_char(week1_start, 'YYYY-MM-DD') as onboarding_week,
    cohort,
    week_no,
    count(*) as denominator,
    count(*) filter (where retained) as retained,
    round(100.0 * count(*) filter (where retained) / count(*), 1) as retention_pct
from flags
group by week1_start, cohort, week_no
order by week1_start, cohort, week_no;
