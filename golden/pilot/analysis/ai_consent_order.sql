-- S85 마무리 확인 — 숫자 셋만 낸다(개인정보·닉네임·참여 코드 없음).
-- 열 순서는 golden/pilot/deploy/ai_cohort.sh `verify`의 읽기 순서와 같다(테스트가 못 박는다).
-- 확인용 초대 = 코호트 `s85-probe`(만 14세 미만 생년월 · 동의도 등록도 되지 않아야 한다 · 지우지 않고 라벨로 남긴다).
select
    -- 등록할 때 만 14세 미만이던 ai 학생 중, 보호자 동의가 등록보다 먼저인 학생(나이 규칙은 ai_cohort.sql과 같다)
    (
        select count(*)
        from golden.guardian_consent as gc
        join golden.pilot_student as ps on ps.consent_id = gc.consent_id
        where gc.cohort = 'ai'
            and gc.consented_at < ps.agreed_at
            and (to_date(ps.birth_ym || '-01', 'YYYY-MM-DD') + interval '14 years 1 month')::date
                > (ps.agreed_at at time zone 'Asia/Seoul')::date
    ) as consent_first,
    count(*) as probes,
    count(*) filter (where p.consented_at is null and p.student_id is null) as probes_blocked
from golden.guardian_consent as p
where p.cohort = 's85-probe';
