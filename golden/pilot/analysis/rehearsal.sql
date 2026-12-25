-- S84 리허설 진행 표 — 코호트 `rehearsal`의 초대 1건 = 1줄. 분석(S102·S103)에서 이 이름으로 가려 뺀다
-- (retention.sql·usage.sql은 스스로 빼지 않는다).
--
-- 개인정보를 내지 않는다: 닉네임·생년월·이메일·참여 코드·링크 토큰은 열에 없다. 나이는 「만 14세
-- 미만인가」만 낸다(서버 `consent.full_age`와 같은 보수 규칙 — 태어난 달이 다 지나야 한 살).
-- session_ids는 REHEARSAL.md의 「로그 날짜·세션 ID」 칸에 옮길 값이다(개인정보 아님).
-- weekly_sent = 그 보호자에게 주간 리포트를 보낸 수(메일 서버가 받은 것까지 · 수신은 메일함에서 본다).
-- ready = 동의(리허설은 만 14세 이상도 밟는다) · 등록 · 사전 평가 · 서로 다른 문항 5개 판정.
-- done = ready + 주간 리포트 1통 이상.
with r as (
    select
        row_number() over (order by gc.created_at, gc.consent_id) as no,
        gc.consent_id,
        gc.consented_at,
        ps.student_id,
        ps.nickname,
        ps.active,
        case when ps.birth_ym is null then null else
            (to_date(ps.birth_ym || '-01', 'YYYY-MM-DD') + interval '14 years 1 month')::date
                > (now() at time zone 'Asia/Seoul')::date
        end as under14
    from golden.guardian_consent as gc
    left join golden.pilot_student as ps on ps.consent_id = gc.consent_id
    where gc.cohort = 'rehearsal'
),
m as (
    select
        r.*,
        exists (
            select 1 from golden.assessment_result as ar
            where ar.student_id = r.student_id and ar.phase = 'pre' and ar.finished_at is not null
        ) as pre_done,
        (
            select count(distinct t.problem_id) from golden.turns as t
            join golden.sessions as s on s.session_id = t.session_id
            where s.nickname = r.nickname and t.kind = 'graded'
        ) as graded,
        (
            select count(*) from golden.report_log as l
            where l.consent_id = r.consent_id and l.kind = 'weekly' and l.status = 'sent'
        ) as weekly_sent,
        (
            select string_agg(l.kind || ':' || coalesce(l.error_type, '?'), ',' order by l.id)
            from golden.report_log as l
            where l.consent_id = r.consent_id and l.status = 'failed'
        ) as mail_errors,
        (
            select string_agg(
                to_char(s.created_at at time zone 'Asia/Seoul', 'YYYY-MM-DD') || '/' || s.session_id,
                ',' order by s.created_at
            )
            from golden.sessions as s where s.nickname = r.nickname
        ) as session_ids
    from r
)
select
    no,
    consented_at is not null as consented,
    student_id is not null as onboarded,
    coalesce(under14::text, '-') as under14,
    pre_done,
    graded,
    weekly_sent,
    (consented_at is not null and student_id is not null and active
        and pre_done and graded >= 5) as ready,
    (consented_at is not null and student_id is not null and active
        and pre_done and graded >= 5 and weekly_sent >= 1) as done,
    coalesce(mail_errors, '-') as mail_errors,
    coalesce(session_ids, '-') as session_ids
from m
order by no;
