"""공개할 실행 기록에서 웹 검색으로 받은 글을 줄인다. 워커가 근거로 인용한 문장만 남긴다.

    python trim_runs.py      output/ 의 기록을 고친다. 전체 기록은 먼저 local/ 에 복사해 둔다
"""
import json
from pathlib import Path

from checks import plain


def trim(run: dict) -> dict:
    used = {}
    def note(links):
        for l in links:
            used.setdefault(l["id"], set()).add(l.get("evidence", ""))
    note(run.get("raw_links", []))
    for d in run.get("drafts", []):
        note(d.get("links", []))
    for rows in [run.get("web_rows", [])] + [d.get("web_rows", []) for d in run.get("drafts", [])]:
        for r in rows:
            keep = [q for q in sorted(used.get(r["id"], ())) if len(plain(q)) >= 10 and plain(q) in plain(r["content"])]
            r["content"] = " … ".join(keep)
    return run


if __name__ == "__main__":
    for f in sorted((Path(__file__).parent / "output").rglob("*.json")):
        run = json.loads(f.read_text(encoding="utf-8"))
        if "result" in run:
            f.write_text(json.dumps(trim(run), ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
