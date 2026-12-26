-- S86 AI 코호트 한 주 건수 — 코호트 `ai`만(개인정보·닉네임·학생 글 없음). 첫 줄 = 전체, 나머지 = 단원별.
-- psql 변수 day = 그 주의 아무 날(YYYY-MM-DD). 주 = 서울 시각 월요일 00:00부터 7일(세션을 연 시각 기준).
-- 열 순서는 golden/pilot/deploy/cohort_mail.sh의 읽기 순서와 같다(테스트가 못 박는다).
-- attempted = 답을 1번 이상 낸 문항 · graded = 판정까지 간 문항 · correct = 그중 정답으로 끝난 문항.
-- 완료율 = graded / attempted, 정답률 = correct / graded. AI 코호트의 값은 설계값이다.
with s as (
    select se.session_id, se.nickname, se.unit
    from golden.sessions as se
    join golden.pilot_student as ps on ps.nickname = se.nickname and ps.cohort = 'ai'
    where se.created_at >= date_trunc('week', (:'day')::timestamp) at time zone 'Asia/Seoul'
      and se.created_at
          < (date_trunc('week', (:'day')::timestamp) + interval '7 days') at time zone 'Asia/Seoul'
)
select
    case when grouping(s.unit) = 1 then '전체' else s.unit end as unit,
    count(distinct s.nickname) as active,
    count(distinct s.session_id) as sessions,
    count(distinct (t.session_id, t.problem_id)) filter (where t.session_id is not null) as attempted,
    count(t.id) filter (where t.kind = 'graded') as graded,
    count(t.id) filter (where t.kind = 'graded' and t.correct) as correct
from s
left join golden.turns as t on t.session_id = s.session_id
group by grouping sets ((), (s.unit))
order by grouping(s.unit) desc, s.unit;
