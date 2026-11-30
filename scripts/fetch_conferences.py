#!/usr/bin/env python3
"""
Education Sciences Conference Auto-Scraper & Paper-Level Directory Sharder
自动抓取教育学全学科会议 CFP 更新，以及【单篇论文 / 每位发言人】粒度的完整目录：
1. EERA / ECER 官网全部 34 个 Network 下的每一篇单篇报告、发言人及分论坛归属；
2. OpenAlex 公开学术 API 抓取 ISLS (ICLS/CSCL)、AIED、LAK 等会议论文集中的单篇论文、作者、单位、DOI 与摘要；
输出按会议与年份分片的 JSON 文件（www/data/sessions_<id>_<year>.json），供前端与 Android APK 按需加载。
"""

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser

OUT_DIR = os.path.join("www", "data")
OUT_LATEST = os.path.join(OUT_DIR, "latest.json")

TARGETS = [
    {"id": "ecer", "acronym": "ECER 2027", "url": "https://eera-ecer.de/conferences/ecer-2027-debrecen"},
    {"id": "aera", "acronym": "AERA 2027", "url": "https://www.aera.net/Events-Meetings/Annual-Meeting/2027-Annual-Meeting"},
    {"id": "wera", "acronym": "WERA 2027", "url": "https://weraonline.org/event/wera-world-congress-2027/"},
    {"id": "bera", "acronym": "BERA 2027", "url": "https://www.bera.ac.uk/conference/bera-conference-2027"},
    {"id": "nera", "acronym": "NERA 2027", "url": "https://site.uit.no/nera2027/"},
    {"id": "earli", "acronym": "EARLI 2027", "url": "https://www.earli.org/events/earli2027"},
    {"id": "isls", "acronym": "ISLS 2027", "url": "https://2027.isls.org/"},
    {"id": "lak", "acronym": "LAK27", "url": "https://www.solaresearch.org/events/lak/lak27/"},
    {"id": "aied", "acronym": "AIED 2027", "url": "https://www.aied-conference.org/2027/call-for-papers/main-track"},
    {"id": "cies", "acronym": "CIES 2027", "url": "https://www.cies2027.org/"},
    {"id": "ukfiet", "acronym": "UKFIET 2027", "url": "https://www.ukfiet.org/2026/ukfiet-is-taking-a-break/"},
    {"id": "ncme", "acronym": "NCME 2027", "url": "https://ncme.org/events/annual-meeting/"},
    {"id": "ashe", "acronym": "ASHE 2027", "url": "https://www.ashe.ws/future-conferences"},
    {"id": "srhe", "acronym": "SRHE 2026/27", "url": "https://srhe.ac.uk/international-conference-2026/"},
    {"id": "cghe", "acronym": "Oxford CGHE 2027", "url": "https://www.researchcghe.org/events/cghe-12th-annual-conference-2027-universities-in-an-algorithmic-age-data-ai-and-the-future-of-higher-education/"},
    {"id": "ische", "acronym": "ISCHE 48", "url": "https://ische.org/events/ische-48/"},
    {"id": "inter_aref", "acronym": "Inter-AREF 2027", "url": "https://ema.cyu.fr/fil-dactualites/aac-colloque-inter-aref-2027"},
]


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = False

    def handle_data(self, data):
        if not self._skip:
            txt = data.strip()
            if txt:
                self.parts.append(txt)

    def get_text(self):
        return " ".join(self.parts)


def fetch_url(url, timeout=20):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "EduSci-Conference-Indexer/2.1 (+https://github.com)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def strip_tags(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()


def crawl_ecer_2026_papers():
    """
    抓取 ECER 2026 全部 34 个 Network 页面的【每篇单篇论文 + 每位发言人】。
    """
    index_url = "https://eera-ecer.de/conferences/ecer-2026-tampere/ecer-programme"
    papers = []
    try:
        html = fetch_url(index_url)
        net_links = sorted(set(re.findall(r"https://eera-ecer\.de/ecer-programmes/conference/31/network/\d+", html)))
        for link in net_links:
            try:
                net_html = fetch_url(link)
                net_title_m = re.search(r"<h1[^>]*>(.*?)</h1>", net_html, re.S)
                net_name = strip_tags(net_title_m.group(1)) if net_title_m else f"NW {link.split('/')[-1]}"

                # Split by session headings (e.g. 23 SES 01 C)
                session_blocks = re.split(r"(?=<h[234][^>]*>\s*\d{2}\s+SES\s+)", net_html)
                for block in session_blocks:
                    ses_m = re.search(r"(\d{2}\s+SES\s+\d+(?:\.\d+)?\s*[A-Z]?)", block)
                    if not ses_m:
                        continue
                    ses_code = re.sub(r"\s+", " ", ses_m.group(1)).strip()

                    # Extract individual paper blocks inside each session
                    # EERA programme typically renders each presentation title in <a ...> or <strong/h4/p> followed by authors
                    paper_matches = re.finditer(
                        r'<(?:a|h4|h5|strong)[^>]*class="[^"]*(?:title|presentation|paper)[^"]*"[^>]*>(.*?)</(?:a|h4|h5|strong)>'
                        r'(.*?)(?=<(?:a|h4|h5|strong)[^>]*class="[^"]*(?:title|presentation|paper)|$)',
                        block,
                        re.S | re.I,
                    )
                    matched_any = False
                    for pm in paper_matches:
                        matched_any = True
                        ptitle = strip_tags(pm.group(1))
                        authors_raw = strip_tags(pm.group(2))
                        authors = authors_raw[:180] if authors_raw else "见 EERA 官方页面"
                        if ptitle and "SES" not in ptitle[:10]:
                            papers.append({
                                "type": f"{net_name} · {ses_code}",
                                "speaker": authors,
                                "titleOrig": ptitle,
                                "titleZh": f"[{ses_code}] {ptitle}",
                            })

                    if not matched_any:
                        # Fallback: extract links to individual presentations
                        for lm in re.finditer(r'<a[^>]+href="[^"]*(?:presentation|abstract)[^"]*"[^>]*>(.*?)</a>', block, re.S | re.I):
                            ptitle = strip_tags(lm.group(1))
                            if ptitle:
                                papers.append({
                                    "type": f"{net_name} · {ses_code}",
                                    "speaker": "见 EERA 论文详情页",
                                    "titleOrig": ptitle,
                                    "titleZh": f"[{ses_code}] {ptitle}",
                                })
            except Exception:
                continue
    except Exception:
        pass

    if papers:
        os.makedirs(OUT_DIR, exist_ok=True)
        shard_path = os.path.join(OUT_DIR, "sessions_ecer_2026.json")
        with open(shard_path, "w", encoding="utf-8") as f:
            json.dump({"confId": "ecer", "year": "2026", "granularity": "paper", "count": len(papers), "sessions": papers}, f, ensure_ascii=False, indent=2)
    return len(papers)


def decode_openalex_abstract(inv_idx):
    if not isinstance(inv_idx, dict):
        return ""
    pos_map = {}
    for word, positions in inv_idx.items():
        for p in positions:
            pos_map[p] = word
    return " ".join(pos_map[i] for i in sorted(pos_map.keys()))


def crawl_openalex_proceedings(conf_id, year, query_str, track_label):
    """
    通过 OpenAlex 公开 API 抓取已出版会议论文集的完整单篇论文目录（题目、每位作者、单位、DOI、摘要）。
    """
    papers = []
    try:
        url = (
            "https://api.openalex.org/works?"
            + urllib.parse.urlencode({
                "search": query_str,
                "filter": f"publication_year:{year}",
                "per-page": "200",
            })
        )
        raw = fetch_url(url, timeout=25)
        data = json.loads(raw)
        for w in data.get("results", []):
            title = (w.get("title") or "").strip()
            if not title:
                continue
            auths = []
            for au in w.get("authorships", []):
                name = (au.get("author") or {}).get("display_name", "")
                insts = [i.get("display_name", "") for i in (au.get("institutions") or []) if i.get("display_name")]
                if name:
                    auths.append(f"{name} ({', '.join(insts[:2])})" if insts else name)
            abstract = decode_openalex_abstract(w.get("abstract_inverted_index"))
            doi = w.get("doi") or ""
            papers.append({
                "type": f"{track_label} ({year})",
                "speaker": " · ".join(auths) if auths else "作者见论文原文",
                "titleOrig": title,
                "titleZh": title,
                "abstractOrig": abstract[:900] if abstract else (f"DOI: {doi}" if doi else ""),
                "abstractZh": f"收录来源：{track_label} {year}。{('DOI: ' + doi) if doi else ''}",
            })
    except Exception:
        pass

    if papers:
        os.makedirs(OUT_DIR, exist_ok=True)
        shard_path = os.path.join(OUT_DIR, f"sessions_{conf_id}_{year}.json")
        with open(shard_path, "w", encoding="utf-8") as f:
            json.dump({"confId": conf_id, "year": str(year), "granularity": "paper", "count": len(papers), "sessions": papers}, f, ensure_ascii=False, indent=2)
    return len(papers)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    updates = []

    for item in TARGETS:
        record = {"id": item["id"], "lastChecked": now_iso}
        try:
            html = fetch_url(item["url"])
            parser = TextExtractor()
            parser.feed(html)
            text = parser.get_text()
            m = re.search(
                r"(call for (?:papers|proposals)|submission deadline|registration open|papers due|abstracts due)",
                text,
                re.I,
            )
            if m:
                start = max(0, m.start() - 40)
                end = min(len(text), m.end() + 140)
                snippet = re.sub(r"\s+", " ", text[start:end]).strip()
                record["regStatusLabel"] = f"[{now_iso[:10]} 自动核验] {snippet}"
        except Exception:
            pass
        updates.append(record)

    shard_stats = {
        "ecer_2026": crawl_ecer_2026_papers(),
        "aied_2026": crawl_openalex_proceedings("aied", 2026, "Artificial Intelligence in Education AIED 2026", "AIED 2026 Proceedings"),
        "lak_2026": crawl_openalex_proceedings("lak", 2026, "Learning Analytics and Knowledge LAK 2026", "LAK26 Proceedings"),
        "isls_2026": crawl_openalex_proceedings("isls", 2026, "International Conference of the Learning Sciences ICLS 2026", "ISLS 2026 Proceedings"),
    }

    payload = {
        "generatedAt": now_iso,
        "scope": "Education Sciences (All Sub-Disciplines) · Paper-Level Directories",
        "shards": shard_stats,
        "conferences": updates,
    }
    with open(OUT_LATEST, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Updated {OUT_LATEST}: {len(updates)} venues; paper shards: {shard_stats}")


if __name__ == "__main__":
    main()
