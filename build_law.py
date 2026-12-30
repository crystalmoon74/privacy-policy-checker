"""국가법령정보센터에서 법과 시행령을 받아 항 단위 조문 자료(data/law.json)를 만든다.

    python build_law.py            받아 둔 원문(data/raw)이 있으면 그것을 쓴다
    python build_law.py --refresh  원문을 새로 받는다
"""
import argparse
import html
import json
import re
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "law.json"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"

LAWS = {
    "LAW": ("개인정보 보호법", "개인정보보호법",
            ["15", "17", "18", "21", "22", "22의2", "23", "24", "24의2", "26", "28의2", "28의8", "29",
             "30", "30의2", "31", "31의2", "35", "36", "37", "37의2", "38", "64의2", "75"]),
    "DEC": ("개인정보 보호법 시행령", "개인정보보호법시행령", ["14의2", "17", "28", "30", "31", "31의2", "44의4"]),
}


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")


def fetch(prefix: str, slug: str) -> dict:
    """현재 시행 중인 본문과 시행일을 받는다."""
    page = get("https://www.law.go.kr/" + urllib.parse.quote(f"법령/{slug}"))
    pick = lambda name: re.search(rf'name="{name}" value="([^"]+)"', page).group(1)
    seq, eff = pick("lsiSeq"), pick("efYd")
    body = get(f"https://www.law.go.kr/LSW/lsInfoR.do?lsiSeq={seq}&chrClsCd=010202&urlMode=lsInfoP&efYd={eff}&ancYnChk=0")
    body = re.sub(r"<script.*?</script>", "", body, flags=re.S)
    body = re.sub(r"<br\s*/?>|</(p|div|li|tr)>", "\n", body)
    text = html.unescape(re.sub(r"<[^>]+>", "", body))
    data = {"effective": f"{eff[:4]}-{eff[4:6]}-{eff[6:]}", "retrieved": date.today().isoformat(),
            "text": "\n".join(re.sub(r"[ \t\xa0]+", " ", l).strip() for l in text.split("\n") if l.strip())}
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"{prefix}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def clean(line: str) -> str:
    """<개정 …>, [본조신설 …] 같은 연혁 표기만 뺀다. 조문 문장은 고치지 않는다."""
    line = re.sub(r"<(개정|신설|전문개정|타법개정|본조신설)[^>]*>", "", line)
    line = re.sub(r"\[(본조신설|전문개정|제목개정|종전|시행일)[^\]]*\]|\[[^\]]*이동[^\]]*\]", "", line)
    return re.sub(r"\s+", " ", line).strip()


def articles(text: str) -> dict:
    """본문을 조 단위로 나눈다. 부칙(제1조(시행일))부터는 읽지 않는다."""
    out, cur = {}, None
    for line in text.split("\n"):
        m = re.match(r"^제(\d+조(?:의\d+)?)\((.*?)\)\s*(.*)$", line)
        if m:
            if m.group(1) == "1조" and "시행일" in m.group(2):
                break
            cur = m.group(1).replace("조", "", 1)
            out[cur] = (m.group(2), [m.group(3)])
        elif re.match(r"^제\d+(장|절)(의\d+)?\s", line):
            cur = None
        elif cur:
            out[cur][1].append(line)
    return out


def paragraphs(lines: list) -> list:
    """(항 번호, 글) 목록. 항이 없는 조는 0번 항 하나로 둔다."""
    out = []
    for line in map(clean, lines):
        if not line or re.match(r"^\d+(의\d+)?\.\s*삭제(\s*<[^>]*>)?$", line):
            continue
        if line[0] in CIRCLED:
            out.append([CIRCLED.index(line[0]) + 1, line[1:].strip()])
        elif out:
            out[-1][1] += "\n" + line
        else:
            out.append([0, line])
    return [(n, t) for n, t in out if not re.match(r"^삭제(\s*<[^>]*>)?$", t)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    refresh = ap.parse_args().refresh
    rows = []
    for prefix, (name, slug, picks) in LAWS.items():
        raw = RAW / f"{prefix}.json"
        data = json.loads(raw.read_text(encoding="utf-8")) if raw.exists() and not refresh else fetch(prefix, slug)
        arts = articles(data["text"])
        for no in picks:
            title, lines = arts[no]
            art = f"제{no.split('의')[0]}조" + (f"의{no.split('의')[1]}" if "의" in no else "")
            for n, text in paragraphs(lines):
                rows.append({"id": f"{prefix}-{no.replace('의', '_')}-{n}",
                             "label": f"{name} {art}({title})" + (f" 제{n}항" if n else ""),
                             "text": text, "effective": data["effective"], "retrieved": data["retrieved"],
                             "url": "https://www.law.go.kr/" + urllib.parse.quote(f"법령/{slug}/{art}")})
        print(name, "시행", data["effective"], "조문", sum(r["id"].startswith(prefix) for r in rows), "개")
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "조문 ID가 겹친다"
    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("합계", len(rows), "개,", sum(len(r["text"]) for r in rows), "자 →", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
