-- S85 AI 코호트 진행 건수 — 코호트 `ai` 한 줄(개인정보·닉네임·참여 코드·링크 토큰 없음).
-- 완료 기준 ①(등록 수·사전 평가 완료 수)의 근거 쿼리다. 화면·메일에는 이 건수만 낸다.
-- 열 순서는 golden/pilot/deploy/ai_cohort.sh의 표시 순서와 같다(테스트가 못 박는다).
-- 나이는 서버 `consent.full_age`와 같은 보수 규칙 — 태어난 달이 다 지나야 한 살.
with r as (
    select
        gc.consent_id,
        gc.consented_at,
        ps.student_id,
        (to_date(ps.birth_ym || '-01', 'YYYY-MM-DD') + interval '14 years 1 month')::date
            > (ps.agreed_at at time zone 'Asia/Seoul')::date as under14
    from golden.guardian_consent as gc
    left join golden.pilot_student as ps on ps.consent_id = gc.consent_id
    where gc.cohort = 'ai'
)
select
    count(*) as invited,
    count(r.student_id) as registered,
    count(*) filter (where r.under14) as under14_registered,
    -- 0이어야 한다: 등록할 때 만 14세 미만인데 보호자 동의가 없는 학생
    count(*) filter (where r.under14 and r.consented_at is null) as under14_no_consent,
    count(*) filter (where exists (
        select 1 from golden.assessment_result as a
        where a.student_id = r.student_id and a.phase = 'pre' and a.finished_at is not null
    )) as pre_done,
    count(*) filter (where exists (
        select 1 from golden.assessment_result as a
        where a.student_id = r.student_id and a.phase = 'post' and a.finished_at is not null
    )) as post_done,
    (
        select count(*) from golden.report_log as l
        where l.status = 'failed' and l.consent_id in (select consent_id from r)
    ) as mail_failed
from r;
