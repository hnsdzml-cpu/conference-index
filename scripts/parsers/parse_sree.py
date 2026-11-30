#!/usr/bin/env python3
"""Parse SREE 2026 Ex Ordo programme PDF via pdftohtml -xml output.
Structure per page: two columns. Font roles (from page-1 inspection):
  font 4 = titles (session titles AND paper titles, semibold)
  font 3 = session type labels (Oral/Panel/Workshop/Poster/Keynote) + time
  font 5 = Venue lines
  font 6 = body (people lines, abstracts, '» authors' lines, 'Paper N:' lines)
  font 7 = superscript affiliation digits
Paper presentations are marked by a '»' author line; symposium papers by
'Paper N:' + 'Presenting Author:' lines. Everything extracted verbatim.
"""
import re, json, pathlib
from xml.etree import ElementTree as ET

D = pathlib.Path(__file__).parent
tree = ET.parse(D / "sree_full.xml")
root = tree.getroot()

TITLE_FONT = "4"
LABEL_FONT = "3"

def gettext(el):
    t = "".join(el.itertext())
    return t.replace("\xa0", " ").strip()

# ---- reconstruct lines: per page, per column, grouped by top ----
lines = []  # (text, font, is_title_font)
for page in root.iter("page"):
    pw = float(page.get("width"))
    split = pw * 0.52
    cols = {0: [], 1: []}
    for el in page.iter("text"):
        txt = gettext(el)
        if not txt:
            continue
        top = float(el.get("top")); left = float(el.get("left"))
        font = el.get("font")
        col = 0 if left < split else 1
        cols[col].append((top, left, font, txt))
    for col in (0, 1):
        els = sorted(cols[col], key=lambda e: (e[0], e[1]))
        cur_top, cur = None, []
        for top, left, font, txt in els:
            if cur_top is None or abs(top - cur_top) <= 3:
                cur.append((left, font, txt))
                if cur_top is None:
                    cur_top = top
            else:
                lines.append(cur); cur = [(left, font, txt)]; cur_top = top
        if cur:
            lines.append(cur)

def line_text(frags):
    return " ".join(t for _, _, t in sorted(frags)).strip()

def line_font(frags):
    # dominant font by char count, ignoring superscript digit fragments (font 7)
    from collections import Counter
    c = Counter()
    for _, f, t in frags:
        if f != "7":
            c[f] += len(t)
    return c.most_common(1)[0][0] if c else "7"

L = [(line_text(f), line_font(f)) for f in lines]
L = [(t, f) for t, f in L if t]
# drop running headers / footers
L = [(t, f) for t, f in L if not t.startswith("Education and Public Trust")
     and not re.match(r"^Ex Ordo\b", t) and not re.match(r"^Page \d+$", t)
     and not t.startswith("Continued from") and "All times in EDT" not in t]

LABEL_RE = re.compile(r"^(?:\d{1,2}(?::\d{2})?(?:am|pm)\s+)?(Oral|Panel|Workshop|Poster|Keynote)(?:\s+:.*)?$")
POSTER_CODE_RE = re.compile(r"^(?:W|Th|Fr)-\d+\s+")
SESSION_TITLE_RE = re.compile(r"^(?:[A-Z]{2,4}(?:\s+and\s+[A-Z]{2,4})?\s+)?(Symposium|Paper|Panel|Invited Session|Moderated Discussion|Integrated Symposium|Workshop|Keynote|Session)\b.*?--\s*(.+)$")
INST_CUT = re.compile(r",\s*(?=(?:University|The |[A-Z][\w&.'-]+ (?:University|Institute|College|School|Center|Centre|Academy|Fund|Partners|Labs?|Group|Network|Initiative|Commission|Department|Associates|Corporation|Company|District|Council|Foundation|Trust|Hospital|Museum|Union|State|City|County)\b))")

def clean_people(s):
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\(\d+\..*$", "", s).strip()          # affiliation parenthetical
    s = re.sub(r"\b\d+(?=[,\s)]|$)", "", s)           # stray superscript digits
    s = re.sub(r"\s+", " ", s).strip(" ,")
    s = re.sub(r"\s+,", ",", s)
    return s

def name_only(s):
    """For 'Presenting Author: X, Institution' style lines -> just the name(s)."""
    m = INST_CUT.search(s)
    if m:
        s = s[: m.start()]
    return clean_people(s)

items = []
cur_type = None        # current session type label
cur_session_title = None
title_buf = []         # consecutive font-4 lines (candidate paper title)
session_title_buf = [] # font-4 lines accumulating a multi-line session title
header_done = False    # venue/people/body seen -> font-4 lines are paper titles now
pending_paper = None   # 'Paper N:' title being accumulated
people_buf = []        # role lines of current session (for panel/session-level items)
session_has_papers = False

ROLE_PAREN_RE = re.compile(r"([A-Z][\w.'’-]+(?: [A-Z][\w.'’-]+){0,3}?)\s*\((?:Panel Chair|Convenor|Discussant|Moderator|Chair|Lecturer)[^)]*\)")
PURE_NAMES_RE = re.compile(r"^[A-Z][\w.'-]+(?: [\w.'’-]+){1,5}(?:\s*(?:,|and)\s*[A-Z][\w.'-]+(?: [\w.'’-]+){1,5})*$")

def extract_people():
    speakers = []
    for pb in people_buf:
        m = re.match(r"^(?:Panel Chair|Convenor|Discussant|Instructor|Instructors|Organizer|Moderator|Chair|Lecturer|Speakers?)[:\s]+(.+)$", pb)
        if m:
            speakers.append(name_only(m.group(1)))
            continue
        if "(" in pb and re.search(r"\((?:Panel Chair|Convenor|Discussant|Moderator|Chair|Lecturer)", pb):
            names = ROLE_PAREN_RE.findall(pb)
            head = pb.split("(", 1)[0].split(",")[0].strip()
            if head and PURE_NAMES_RE.match(head) and head not in names:
                names = [head] + names
            speakers.extend(names)
            continue
        if PURE_NAMES_RE.match(pb):
            speakers.append(clean_people(pb))
    return speakers

def flush_session_level():
    """Emit the session itself as an item if it produced no paper entries."""
    global cur_session_title
    if not cur_session_title and session_title_buf:
        cur_session_title = " ".join(session_title_buf).strip()
    if cur_session_title and not session_has_papers:
        if cur_session_title in {"Innovation Day"}:
            return
        speakers = extract_people()
        deduped = []
        for sp in speakers:
            for part in re.split(r";\s*", sp):
                part = part.strip()
                if not part or part in deduped:
                    continue
                if re.search(r"Sponsored by|will be provided|Registration Required", part):
                    continue
                if any(part.startswith(d + ",") for d in deduped):
                    continue  # same person again, this time with affiliation attached
                deduped.append(part)
        items.append({"type": cur_type or "Session",
                      "speaker": "; ".join(deduped),
                      "titleOrig": cur_session_title})

def start_session(title_first_line):
    global cur_session_title, people_buf, session_has_papers, title_buf, header_done
    flush_session_level()
    cur_session_title = None
    session_title_buf.clear()
    if title_first_line:
        session_title_buf.append(title_first_line)
    people_buf = []
    session_has_papers = False
    title_buf = []
    header_done = False

i = 0
n = len(L)
while i < n:
    t, f = L[i]
    # session type label line (content-based: time + type word, any font)
    m = LABEL_RE.match(t)
    if m:
        flush_session_level()
        cur_type = m.group(1)
        cur_session_title = None
        session_title_buf.clear()
        people_buf = []
        session_has_papers = False
        title_buf = []
        header_done = False
        i += 1
        continue
    if f == TITLE_FONT:
        if POSTER_CODE_RE.match(t):
            title_buf.append(t)
            header_done = True
            i += 1
            continue
        m = SESSION_TITLE_RE.match(t)
        if m and "--" in t and not header_done:
            start_session(m.group(2).strip())
            i += 1
            continue
        if " -- " in t and not header_done and re.search(r"\b(Symposium|Panel|Discussion|Workshop|Keynote|Session|Plenary|Lecture|Paper)\b", t.split(" -- ", 1)[0]):
            start_session(t.split(" -- ", 1)[1].strip())
            i += 1
            continue
        if re.match(r"^(Wednesday|Thursday|Friday|Saturday) Poster Session$", t):
            start_session(t)
            header_done = True
            i += 1
            continue
        if not header_done and cur_type is not None and (session_title_buf or cur_session_title is None):
            # continuation of a multi-line session title (or a session title without '--')
            if session_title_buf or not session_has_papers:
                session_title_buf.append(t)
                i += 1
                continue
        title_buf.append(t)
        i += 1
        continue
    if t.startswith("»"):
        authors = clean_people(t[1:])
        # affiliation parenthetical may continue on following body lines
        j = i + 1
        if "(" in t and ")" not in t:
            while j < n and ")" not in L[j][0]:
                j += 1
            j += 1  # consume closing line too
        title = " ".join(title_buf).strip()
        title = POSTER_CODE_RE.sub("", title)
        title_buf = []
        header_done = True
        if title:
            typ = "Poster" if cur_type == "Poster" else (cur_type or "Paper")
            items.append({"type": typ, "speaker": authors, "titleOrig": title})
            session_has_papers = True
        i = j if "(" in t and ")" not in t else i + 1
        continue
    m = re.match(r"^Paper\s+\d+[:.]\s*(.*)$", t)
    if m:
        pending_paper = m.group(1).strip()
        i += 1
        # title may wrap onto following body lines until 'Presenting Author:'
        while i < n and not L[i][0].startswith("Presenting Author"):
            if L[i][1] == TITLE_FONT or L[i][0].startswith("»") or re.match(r"^Paper\s+\d+", L[i][0]):
                break
            pending_paper += " " + L[i][0]
            i += 1
        if i < n and L[i][0].startswith("Presenting Author"):
            who = name_only(L[i][0].split(":", 1)[1])
            items.append({"type": cur_type or "Paper", "speaker": who,
                          "titleOrig": re.sub(r"\s+", " ", pending_paper).strip()})
            session_has_papers = True
            i += 1
        pending_paper = None
        title_buf = []
        continue
    if re.match(r"^(Panel Chair|Convenor|Discussant|Instructor|Instructors|Organizer|Moderator|Chair|Lecturer|Speakers?)\b", t):
        people_buf.append(t)
        title_buf = []
        header_done = True
        i += 1
        continue
    if t.startswith("Venue -") or t.startswith("Workshop Registration"):
        title_buf = []
        header_done = True
        i += 1
        continue
    if not session_has_papers and ("(" in t and re.search(r"\((?:Panel Chair|Convenor|Discussant|Moderator|Chair|Lecturer)", t) or PURE_NAMES_RE.match(t)):
        people_buf.append(t)
        title_buf = []
        header_done = True
        i += 1
        continue
    if t.startswith("Venue -") or t.startswith("Workshop Registration"):
        title_buf = []
        header_done = True
        i += 1
        continue
    # ordinary body line (abstract etc.): breaks any title run
    if f != TITLE_FONT:
        title_buf = []
        header_done = True
    i += 1

flush_session_level()

# dedupe exact (title, speaker) repeats (workshop title == its » entry, page-break repeats)
seen = set(); out = []
for x in items:
    k = (x["titleOrig"].lower(), x["speaker"].lower())
    if k in seen:
        continue
    seen.add(k); out.append(x)

(D / "sree_2026_full.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("SREE items:", len(out))
from collections import Counter
print(Counter(x["type"] for x in out))
for x in out[:4]:
    print("-", x["type"], "|", x["speaker"][:70], "|", x["titleOrig"][:80])
print("missing speaker:", sum(1 for x in out if not x["speaker"]))
print("missing title:", sum(1 for x in out if not x["titleOrig"]))
