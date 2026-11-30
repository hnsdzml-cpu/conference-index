#!/usr/bin/env python3
import re, json, pathlib

D = pathlib.Path(__file__).parent
text = (D / "bera.txt").read_text(encoding="utf-8", errors="replace")

# drop page footers / form feeds
lines = []
for ln in text.split("\n"):
    ln = ln.replace("\f", "")
    if re.match(r"^\s*last updated 17\.08\.26\s*\d*\s*$", ln):
        continue
    lines.append(ln.rstrip())

TIME_RE = re.compile(r"^\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}\s+(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),")
TYPE_RE = re.compile(r"^Presentation type\s+(.+)$")
NUM_RE = re.compile(r"^(\d{3,4})\s+(\S.*)$")
SESSION_RE = re.compile(r"^(P\d{3}|SIG\d*|SS\d*)\s*:\s*(.+)$")

AFFIL_RE = re.compile(r"\s(?:\d+\s*)?(University|United Kingdom|United States|College|Institute|Academy|Polytechnic|Conservatoire|Department|Faculty|Centre|Center|Trust|Council|Museum|Archives|Library|Hospital|Ministry|School|GmbH| Ltd)\b")

def clean_authors(s):
    # remove superscript affiliation digits stuck to names: "Quarmby1," -> "Quarmby,"
    s = re.sub(r"(\D)\d+(?=[,\s]|$)", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip(" ,")
    s = re.sub(r",\s*,", ",", s)
    # cut any affiliation text that bled into the author paragraph (no blank line in source)
    if "@" in s:
        s = s[: s.index("@")].rstrip(" ,")
        s = re.sub(r"[\w.+-]*$", "", s).rstrip(" ,")  # drop partial email local part
    m = AFFIL_RE.search(s)
    if m and "," in s[: m.start()]:
        s = s[: m.start()].rstrip(" ,")
    # patterns like "Gandolfi 2Redwell Primary" (digit glued to institution name)
    m = re.search(r"\s\d[A-Z][a-z]+\s", s)
    if m and "," in s[: m.start()]:
        s = s[: m.start()].rstrip(" ,")
    return s

items = []
seen_codes = set()
cur_type = None          # presentation type of current session block
cur_session_title = None
pending_session = None   # session header awaiting possible numbered children

i = 0
n = len(lines)
def next_paragraph(idx):
    """Return (joined_text, new_idx) for the next non-blank paragraph starting at/after idx."""
    while idx < n and lines[idx].strip() == "":
        idx += 1
    parts = []
    while idx < n and lines[idx].strip() != "":
        parts.append(lines[idx].strip())
        idx += 1
    return " ".join(parts), idx

while i < n:
    ln = lines[i]
    s = ln.strip()
    m = TYPE_RE.match(s)
    if m:
        cur_type = m.group(1).strip()
        i += 1
        continue
    if TIME_RE.match(s):
        i += 1
        continue
    m = NUM_RE.match(s)
    if m and not SESSION_RE.match(s):
        # numbered paper entry: title = rest of this paragraph
        title_parts = [m.group(2).strip()]
        i += 1
        while i < n and lines[i].strip() != "":
            # stop if a new numbered entry or session header begins (rare in layout mode)
            if NUM_RE.match(lines[i].strip()) or SESSION_RE.match(lines[i].strip()):
                break
            title_parts.append(lines[i].strip())
            i += 1
        title = " ".join(title_parts)
        authors, i = next_paragraph(i)
        # skip affiliation paragraph (starts with digit or contains institution markers) - just advance past it if it looks like affiliations
        save = i
        aff, j = next_paragraph(i)
        if aff and (re.match(r"^\d", aff) or re.search(r"(University|United Kingdom|College|Institute|School of|Academy|Council|Government|Trust)\b", aff)) and not NUM_RE.match(aff):
            i = j
        else:
            i = save
        code = m.group(1)
        if code in seen_codes:
            pending_session = None
            continue
        seen_codes.add(code)
        items.append({
            "type": cur_type or "Paper",
            "speaker": clean_authors(authors),
            "titleOrig": re.sub(r"\s+", " ", title).strip(),
        })
        pending_session = None
        continue
    m = SESSION_RE.match(s)
    if m:
        cur_session_title = m.group(2).strip()
        cur_type = None
        i += 1
        continue
    i += 1

out = D / "bera_2026_full.json"
out.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
print("BERA items:", len(items))
from collections import Counter
print(Counter(x["type"] for x in items))
for x in items[:3] + items[len(items)//2:len(items)//2+3]:
    print("-", x["type"], "|", x["speaker"][:80], "|", x["titleOrig"][:90])
empty = sum(1 for x in items if not x["speaker"] or not x["titleOrig"])
print("items missing speaker or title:", empty)
