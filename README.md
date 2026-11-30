# Ed Conference Index — 自动更新仓库

教育学会议索引（22 个会议）的数据自动更新仓库。配合 Android App「Ed Conference Index」
与网页版前端（www/index.html）使用。

## 它怎么工作

- GitHub Actions 每周一 02:00 (UTC) 自动醒来运行两支脚本，跑完自动提交回仓库：
  1. `scripts/fetch_conferences.py` — 抓各学会官网动态（届次、日期、主题、征稿/注册状态），
     生成 `www/data/latest.json`（会议动态层）。
  2. `scripts/crawl_shards.py` — 抓四家会议的**全量论文目录**，生成分片
     `www/data/sessions_<会议>_<年份>.json`（论文层）：
     ECER（ConfTool 公开议程全量）、BERA（官方议程 PDF）、NERA（官方摘要集）、SREE（官方议程 PDF）。
     某一家失败时保留它的旧分片，不影响其他家（失败原因看 Actions 日志）。
- App 填入 latest.json 的地址后，会议动态自动更新；网页版（GitHub Pages）打开时，
  论文分片也直接读本仓库的最新文件。

## 你要做的三步（一次性）

1. 在 GitHub 新建一个**公开**仓库（名字随意，如 `conference-index`），把本包所有文件传上去
   （网页端可用 "uploading an existing file" 拖拽上传，或用 git push）。
2. 仓库 Settings → Actions → General → Workflow permissions 选
   **Read and write permissions**（让机器人能提交更新）。Actions 页里可手动
   "Run workflow" 先跑一次验证。
3. 在 App 的「自动抓取源」里填入（把 <用户名>/<仓库> 换成你的）：
   `https://raw.githubusercontent.com/<用户名>/<仓库>/main/www/data/latest.json`

可选：Settings → Pages → Source 选 main 分支 /www 文件夹，即可得到一个网页版地址，
论文分片在网页版里是全自动的（App 内置分片以打包时为准，也可在抽屉里用
「导入分片」手动选本仓库下载的 sessions 文件）。

## 换届时改哪里

`scripts/crawl_shards.py` 顶部的 CONFIG：改年份与源文件链接即可
（ECER 只改 ConfTool 年份域名；BERA/SREE 的 PDF 文件名每届会变；
NERA 每届有新站点与摘要集链接）。`scripts/fetch_conferences.py` 里的
学会网址列表同理。

## 已知的源头限制（不是脚本坏了）

- AERA、CIES 的议程在 All Academic 系统内，官方没有全量公开页，论文层无法全量抓取。
- BERA 等站点偶尔对数据中心 IP 返回机器人验证页：脚本会识别并跳过该家、保留旧数据，
  下周自动重试。
- ECER 全量约 1,100 个场次页，单次运行约 20–30 分钟，在 Actions 免费额度内。
