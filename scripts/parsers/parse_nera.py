#!/usr/bin/env python3
"""Parse NERA 2026 (Aarhus) official abstract books.
Book 1 (papers & posters, 1666 pp.): one entry per page —
  para0 = submission ID, para1 = title, para2 = authors, then
  'Presentation' marker -> type paragraph ('Paper presentation' etc.).
Book 2 (symposia/roundtables/workshops, 167 pp.): entry starts on a page with
  title lines followed by 'Submission ID: N', 'Presentation type: X',
  'Chair: ...', 'Discussant(s): ...'.
Output: nera_2026_full.json [{type, speaker, titleOrig}]
"""
import re, json, pathlib

D = pathlib.Path(__file__).parent

def paras(page_text):
    out = []
    for chunk in re.split(r"\n\s*\n", page_text):
        lines = [l.strip() for l in chunk.split("\n") if l.strip()]
        if lines:
            out.append(lines)
    return out

AFFIL_LINE = re.compile(r"(University|Institute|College|Universit|Høgskole|Högskole|OsloMet|NTNU|UiT|UiB|UiO|NMBU|School|Academy|Centre|Center|Museum|Hospital|Kommune|Municipality|Norway|Sweden|Finland|Denmark|Iceland|Estonia|Latvia|Lithuania|Germany|Netherlands|Kingdom|Ireland|Canada|Australia|Zealand|USA|United States|Poland|Spain|Italy|France|Belgium|Austria|Switzerland|Portugal|Greece|Turkey|Israel|Japan|China|India|Brazil|Africa|Chile|Mexico)\b")

def authors_from_chunk(lines):
    """Author lines precede the affiliation block inside the authors paragraph."""
    keep = []
    for l in lines:
        if re.fullmatch(r"\d{1,2}", l) or AFFIL_LINE.search(l):
            break
        keep.append(l)
    return " ".join(keep)

def clean_authors(s):
    s = re.sub(r"(\D)\d+(?=[,\s]|$)", r"\1", s)   # superscript digits
    s = re.sub(r"\s+", " ", s).strip(" ,")
    s = re.sub(r"\s+,", ",", s)
    return s

items = []

# ---------- Book 1: papers & posters ----------
txt = (D / "nera_pp.txt").read_text(encoding="utf-8", errors="replace")
pages = txt.split("\f")
n_entries = 0
for page in pages:
    raw_lines = [l.strip() for l in page.split("\n")]
    nonempty = [l for l in raw_lines if l]
    if not nonempty or not re.fullmatch(r"\d{1,4}", nonempty[0]):
        continue
    ps = paras(page)
    if len(ps) < 3:
        continue
    # ps[0] is the ID (digit-only paragraph), ps[1] title, ps[2] authors+affiliation
    if len(ps[0]) != 1 or not re.fullmatch(r"\d{1,4}", ps[0][0]):
        continue
    title = " ".join(ps[1])
    authors = authors_from_chunk(ps[2])
    if "...." in title or title.lower().startswith("network:"):
        continue
    flat = [" ".join(p) for p in ps]
    typ = "Paper"
    for k, p in enumerate(flat):
        if p == "Presentation" and k + 1 < len(flat):
            t = flat[k + 1]
            if "Poster" in t:
                typ = "Poster"
            elif t.startswith("Abstract to a symposium"):
                typ = "Symposium contribution"
            elif "Paper" in t:
                typ = "Paper"
            else:
                typ = t
            break
    if "Network (First priority)" not in flat and "Presentation" not in flat:
        continue
    items.append({"type": typ, "speaker": clean_authors(authors), "titleOrig": re.sub(r"\s+", " ", title).strip()})
    n_entries += 1
print("papers/posters entries:", n_entries)

# ---------- Book 2: symposia / roundtables / workshops ----------
txt2 = (D / "nera_sym.txt").read_text(encoding="utf-8", errors="replace")
pages2 = txt2.split("\f")
n_sym = 0
for page in pages2:
    raw_lines = [l.strip() for l in page.split("\n")]
    nonempty = [l for l in raw_lines if l]
    if not nonempty:
        continue
    sid_idx = next((k for k, l in enumerate(nonempty[:8]) if re.match(r"Submission IDs?\s*:", l)), None)
    if sid_idx is None or sid_idx == 0:
        continue
    title = " ".join(nonempty[:sid_idx])
    if title.lower().startswith("network:") or "...." in title:
        continue
    typ = "Symposium"
    people = []
    for l in nonempty[:14]:
        m = re.match(r"Presentation type:\s*(.+)$", l)
        if m:
            typ = m.group(1).strip()
        m = re.match(r"Chair:\s*(.+)$", l)
        if m:
            people.append(m.group(1).strip())
        m = re.match(r"Discussant\(s\):\s*(.+)$", l)
        if m:
            people.append(m.group(1).strip())
    items.append({"type": typ, "speaker": "; ".join(people), "titleOrig": re.sub(r"\s+", " ", title).strip()})
    n_sym += 1
print("symposia book entries:", n_sym)

(D / "nera_2026_full.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
print("NERA total:", len(items))
from collections import Counter
print(Counter(x["type"] for x in items))
for x in items[:3]:
    print("-", x["type"], "|", x["speaker"][:70], "|", x["titleOrig"][:80])
print("missing speaker:", sum(1 for x in items if not x["speaker"]))
