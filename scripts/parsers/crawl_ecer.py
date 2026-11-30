#!/usr/bin/env python3
"""Crawl ECER 2026 public ConfTool agenda (no login) for ALL paper titles + authors.
Day pages: index.php?page=browseSessions&form_date=YYYY-MM-DD (17-21 Aug 2026)
Session pages: ...&form_session=<id>&form_date=<day>
Resumable: progress in ecer_cache.jsonl; final output ecer_2026_full.json.
Polite: 1.0s delay between requests, browser UA.
"""
import re, json, time, html, pathlib, urllib.request

D = pathlib.Path(__file__).parent
BASE = "https://www.conftool.com/ecer2026/index.php"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}
DAYS = ["2026-08-17", "2026-08-18", "2026-08-19", "2026-08-20", "2026-08-21"]
CACHE = D / "ecer_cache.jsonl"

def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")

def clean(s):
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()

# ---- collect session ids from day pages ----
sessions = {}  # id -> (day, session title from day page)
for day in DAYS:
    url = f"{BASE}?page=browseSessions&form_date={day}"
    try:
        page = fetch(url)
    except Exception as e:
        print("DAY FETCH FAILED", day, e, flush=True)
        continue
    for m in re.finditer(r"form_session=(\d+)'><b>(.*?)</b>", page, flags=re.S):
        sid = m.group(1)
        if sid not in sessions:
            sessions[sid] = (day, clean(m.group(2)))
    print(f"day {day}: cumulative sessions {len(sessions)}", flush=True)
    time.sleep(1.0)
print("TOTAL SESSIONS:", len(sessions), flush=True)

done = set()
if CACHE.exists():
    for ln in CACHE.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            done.add(json.loads(ln)["session_id"])
print("already cached:", len(done), flush=True)

TITLE_RE = re.compile(r'<p class="paper_title">(.*?)</p>', re.S)
AUTHOR_SPAN_RE = re.compile(r'<span class="paper_(?:symposium_)?author">(.*?)</span>', re.S)
FORMAT_RE = re.compile(r'<p class="paper_type">Presentations of the ([A-Za-z ]+)</p>')

import threading, queue
fails = []
todo = [(sid, day, stitle) for sid, (day, stitle) in sorted(sessions.items(), key=lambda kv: int(kv[0])) if sid not in done]
q = queue.Queue()
for item in todo:
    q.put(item)
lock = threading.Lock()
counter = {"n": 0}
cache = CACHE.open("a", encoding="utf-8")

def worker():
    while True:
        try:
            sid, day, stitle = q.get_nowait()
        except queue.Empty:
            return
        url = f"{BASE}?page=browseSessions&form_session={sid}&form_date={day}"
        try:
            page = fetch(url)
        except Exception as e:
            with lock:
                fails.append((sid, str(e)))
            print("FAIL", sid, e, flush=True)
            q.task_done()
            time.sleep(2.0)
            continue
        papers = []
        titles = list(TITLE_RE.finditer(page))
        for k, tm in enumerate(titles):
            title = clean(tm.group(1))
            seg = page[tm.end(): titles[k + 1].start() if k + 1 < len(titles) else len(page)]
            authors = [clean(a) for a in AUTHOR_SPAN_RE.findall(seg[:4000])]
            authors = [a for a in authors if a]
            papers.append({"title": title, "authors": authors})
        fm = FORMAT_RE.search(page)
        fmt = fm.group(1).strip() if fm else None
        with lock:
            cache.write(json.dumps({"session_id": sid, "day": day, "session_title": stitle,
                                    "format": fmt, "papers": papers}, ensure_ascii=False) + "\n")
            cache.flush()
            counter["n"] += 1
            if counter["n"] % 100 == 0:
                print(f"progress +{counter['n']}/{len(todo)} sid={sid}", flush=True)
        q.task_done()
        time.sleep(1.0)  # per-thread polite delay

threads = [threading.Thread(target=worker, daemon=True) for _ in range(3)]
for t in threads:
    t.start()
for t in threads:
    t.join()
cache.close()
print("DONE. failures:", len(fails), fails[:10], flush=True)
