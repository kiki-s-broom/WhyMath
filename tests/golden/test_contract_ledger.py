"""분기 장부 `core/HISTORY.md` 모양(인용 F-Q1 · S42 PR 전 검토 반려 대책 · S70 이동 — 옛 `golden/CONTRACT.md`).

S53이 「본문 (실제 분기)」 표의 줄로 코드 분기를 센다. 실제 분기 줄이 다른 표에 들어가면 세는 수가
틀린다(2026-12-01 S41·S42가 B1·B2 실제 줄을 「예상」 표에 넣은 사고 — 삽입 앵커가 같은 ID의 예상 줄에
먼저 걸렸다). 그래서 표마다 칸 수와 ID 중복, 본문 줄 수와 「분기 N개」 문구가 맞는지 본다.
"""

from __future__ import annotations

import re
from pathlib import Path

# S70: 장부를 `golden/CONTRACT.md`에서 `src/backend/golden/core/HISTORY.md`로 옮겼다(내용 불변)
_CONTRACT = Path(__file__).resolve().parents[2] / "src/backend/golden/core/HISTORY.md"


def _section_rows(text: str, heading: str) -> list[list[str]]:
    """제목 다음부터 다음 `## ` 제목 전까지의 `| B…` 줄을 칸 목록으로."""
    start = text.index(heading)
    end = text.find("\n## ", start + len(heading))
    body = text[start : end if end != -1 else len(text)]
    rows = []
    for line in body.splitlines():
        if re.match(r"^\| B\d+ \|", line):
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def test_expected_table_is_b1_to_b7_with_five_cells() -> None:
    rows = _section_rows(_CONTRACT.read_text(encoding="utf-8"), "## 예상 분기 B1~B7")
    assert [r[0] for r in rows] == [f"B{n}" for n in range(1, 8)]
    assert all(len(r) == 5 for r in rows)


def test_body_rows_have_seven_cells_unique_ids_and_match_the_count_line() -> None:
    text = _CONTRACT.read_text(encoding="utf-8")
    rows = _section_rows(text, "## 본문 (실제 분기)")
    assert rows, "본문 표에 실제 분기 줄이 하나도 없다"
    assert all(len(r) == 7 for r in rows), [r[0] for r in rows if len(r) != 7]
    ids = [r[0] for r in rows]
    assert len(ids) == len(set(ids))
    match = re.search(r"^- 분기 (\d+)개", text, re.MULTILINE)
    assert match and int(match.group(1)) == len(rows)
    code = sum(1 for r in rows if r[3].startswith("코드"))
    stated = re.search(r"코드 분기 수 (\d+)", text)
    assert stated and int(stated.group(1)) == code
