#!/usr/bin/env python3
"""
全量论文目录爬虫（2026-11-30 由 Muse 按实测可跑通的解析器整合）。

作用：把四家会议的官方全量议程抓下来，生成前端/App 用的分片文件
     www/data/sessions_<会议>_<年份>.json（格式与前端 applyShardDirectory 对齐）。

每家的源头（都在 CONFIG 里，换届时改这里的年份/链接即可）：
  - ECER：ConfTool 公开议程（www.conftool.com/ecer<年份>），逐场次页抓取，覆盖全部网络。
  - BERA：官网完整议程 PDF（pdftotext -layout 后解析）。
  - NERA：官网两册摘要集 PDF（论文海报册 + 专题册）。
  - SREE：官网详细议程 PDF（pdftohtml -xml 后解析）。

失败隔离：某一家抓取/解析失败时，保留 www/data 里已有的旧分片，不覆盖，
并在日志里标明；其他家照常更新。依赖：python3 标准库 + poppler-utils
（pdftotext / pdftohtml 命令行工具）。
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PARSERS = ROOT / "scripts" / "parsers"
OUT_DIR = ROOT / "www" / "data"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124 Safari/537.36"}

# ============ CONFIG：换届时只改这里 ============
CONFIG = [
    {
        "id": "ecer", "year": "2026", "kind": "ecer",
        # ConfTool 议程基址（年份在域名里）
        "conftool": "https://www.conftool.com/ecer2026/index.php",
    },
    {
        "id": "bera", "year": "2026", "kind": "bera",
        # BERA 2026 完整议程 PDF（官网会议页挂出的 Sessions 文件，新届次链接会变）
        "pdf": "https://www.bera.ac.uk/wp-content/uploads/2025/08/Sessions-8.pdf",
    },
    {
        "id": "nera", "year": "2026", "kind": "nera",
        # NERA 2026 两册官方摘要集（奥胡斯届次站）
        "pdf_papers": "https://nera-conference-2026.via.dk/-/media/projektsites/nera2026/documents/abstract-book-nera-aarhus-2026-papers-posters.pdf",
        "pdf_symposia": "https://nera-conference-2026.via.dk/-/media/projektsites/nera2026/documents/abstract-book-nera-aarhus-2026-symposia-roundtable.pdf",
    },
    {
        "id": "sree", "year": "2026", "kind": "sree",
        # SREE 2026 详细议程 PDF（Ex Ordo，文件名带日期，新届次会变）
        "pdf": "https://www.sree.org/assets/detailed_programme%202026%209.22.pdf",
    },
]
# =================================================


def download(url: str, dest: pathlib.Path) -> None:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    if dest.stat().st_size < 10_000:
        raise RuntimeError(f"download too small: {url}")
    if dest.suffix == ".pdf" and not dest.read_bytes()[:4] == b"%PDF":
        raise RuntimeError(
            f"source did not return a PDF (likely a bot-check page): {url}")


def run(cmd, cwd):
    print("  $", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], cwd=str(cwd), check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def to_shard(conf_id: str, year: str, rows) -> dict:
    sessions = [{
        "type": r.get("type", ""),
        "speaker": r.get("speaker", ""),
        "titleOrig": r.get("titleOrig", ""),
        "titleZh": r.get("titleOrig", ""),
        "abstractOrig": "",
        "abstractZh": "",
    } for r in rows if r.get("titleOrig")]
    return {"confId": conf_id, "year": year, "granularity": "paper",
            "count": len(sessions), "sessions": sessions}


def write_shard(conf_id: str, year: str, rows) -> int:
    shard = to_shard(conf_id, year, rows)
    out = OUT_DIR / f"sessions_{conf_id}_{year}.json"
    out.write_text(json.dumps(shard, ensure_ascii=False), encoding="utf-8")
    return shard["count"]


def do_ecer(cfg, work: pathlib.Path) -> int:
    src = (PARSERS / "crawl_ecer.py").read_text(encoding="utf-8")
    src = src.replace("https://www.conftool.com/ecer2026/index.php", cfg["conftool"])
    (work / "crawl_ecer.py").write_text(src, encoding="utf-8")
    run([sys.executable, "crawl_ecer.py"], cwd=work)
    rows = json.loads((work / f"ecer_{cfg['year']}_full.json").read_text(encoding="utf-8"))
    return write_shard("ecer", cfg["year"], rows)


def do_pdf_parser(cfg, work: pathlib.Path, parser_name: str, jobs) -> int:
    """jobs: [(url, pdf_name, tool, out_txt_name)] -> run parser -> read result json"""
    shutil.copy(PARSERS / parser_name, work / parser_name)
    for url, pdf_name, tool, out_name in jobs:
        download(url, work / pdf_name)
        if tool == "pdftotext":
            run(["pdftotext", "-layout", pdf_name, out_name], cwd=work)
        elif tool == "pdftohtml-xml":
            run(["pdftohtml", "-xml", "-hidden", pdf_name, out_name], cwd=work)
    run([sys.executable, parser_name], cwd=work)
    result = work / f"{cfg['id']}_{cfg['year']}_full.json"
    rows = json.loads(result.read_text(encoding="utf-8"))
    return write_shard(cfg["id"], cfg["year"], rows)


def main() -> int:
    only = None
    if "--only" in sys.argv:
        only = sys.argv[sys.argv.index("--only") + 1].split(",")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results = {}
    for cfg in CONFIG:
        cid = cfg["id"]
        if only and cid not in only:
            continue
        print(f"== {cid} {cfg['year']} ==", flush=True)
        try:
            with tempfile.TemporaryDirectory(prefix=f"crawl_{cid}_") as td:
                work = pathlib.Path(td)
                if cfg["kind"] == "ecer":
                    n = do_ecer(cfg, work)
                elif cfg["kind"] == "bera":
                    n = do_pdf_parser(cfg, work, "parse_bera.py",
                                      [(cfg["pdf"], "bera_sessions.pdf", "pdftotext", "bera.txt")])
                elif cfg["kind"] == "nera":
                    n = do_pdf_parser(cfg, work, "parse_nera.py", [
                        (cfg["pdf_papers"], "nera_papers_posters.pdf", "pdftotext", "nera_pp.txt"),
                        (cfg["pdf_symposia"], "nera_symposia.pdf", "pdftotext", "nera_sym.txt"),
                    ])
                elif cfg["kind"] == "sree":
                    n = do_pdf_parser(cfg, work, "parse_sree.py",
                                      [(cfg["pdf"], "sree_programme.pdf", "pdftohtml-xml", "sree_full")])
                else:
                    raise ValueError(cfg["kind"])
            results[cid] = f"OK {n} items"
        except Exception as e:  # 失败隔离：保留旧分片
            results[cid] = f"FAILED ({type(e).__name__}: {e}) — kept previous shard"
        print("  ->", results[cid], flush=True)
    print("\nSummary:")
    for k, v in results.items():
        print(f"  {k}: {v}")
    return 0 if any(v.startswith("OK") for v in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
