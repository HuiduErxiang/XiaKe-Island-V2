# 私有 PDF 试点

在服务器新建权限 700 的空目录，设置 umask 077。用 Python 3.11、支持 FTS5 trigram 的 SQLite、pypdf 7.4.2 及 cryptography，依次运行 inventory.py（参数为藏经阁 backend 目录）、profile_pdf.py、pilot.py。仅处理可信历史文件。不要在原试点目录覆盖重跑。默认选取每个语言及类型分组中接近 12 页的文档，轮流取样至 15 份，不能按这个比例推算全库质量。

2026-12-21 试点位于服务器 /root/jarvis-pilot，独立于公开队列。sources 保存旧库 ID 和标题，documents 按 SHA-256 标记文件版本，chunks 保留 PDF 物理页码（从 1 开始）和页内序号，search 以行号关联 chunks。检索示例：

```sql
SELECT s.cang_id,s.title,c.page,c.part,c.body
FROM search JOIN chunks c ON c.id=search.rowid JOIN sources s USING(sha)
WHERE search MATCH '"治疗方案"' ORDER BY rank LIMIT 10;
```

三字符以下用 instr(body, ?) 查找。检索命中需回到原页核对。分类来自标题、首页及中间页的关键词，只用于抽样。10 份依赖异常在补装依赖后重新抽页，类型暂记待分类。needs_ocr 表示没有单页达到 40 字符，未进行 OCR。未调用外部模型，也未连接公开工作台。

## 12 月 21 日全库更新

私有目录 /root/jarvis-pilot 下的 library.sqlite 和 vectors.joblib 是第一版全库索引。试点 pilot.sqlite 保留。服务器上用以下命令检索当前版本，输出包含原文，勿转发到公共日志。

```sh
cd /root/jarvis-pilot/current
/root/jarvis-pilot/ml/bin/python /root/jarvis-pilot/retrieve.py '胃癌治疗'
```

运行环境锁定在服务器 ml.lock。无图形环境需最后重新安装 opencv-python-headless，防止 cv2 加载图形版。build_private.py 使用 files.json 清单及 SHA-256 校验，按物理页保留至少 40 字符的正文，每块最多 800 字符，重叠 100。retrieve.py --build 用分词、TF-IDF 及 128 维截断 SVD 生成主题向量，查询时与全文检索合并排名。metadata 是候选标签、分类、DOI 和代表性原文摘录，需人工核验。仅从可信私有目录加载 joblib。

第一版 279 份有可索引正文，另 30 份由 jarvis-private-ocr.service 离线处理。scan.py 每页提交到 ocr.sqlite，重跑跳过已有记录。publish_ocr.py 在 with-ocr 中构建副本，只有字符数至少 40 且平均行置信度不低于 0.75 的 OCR 页才参与检索。OCR 置信度不是准确率。原 page_stats 保留文本层统计，识别质量查询 scans。切换后使用 current 软链接查询。原生文本与图片混排的文档尚未逐页补 OCR。

查看进度用 systemctl status jarvis-private-ocr 和 journalctl -u jarvis-private-ocr。该一次性服务不随重启自动恢复。若中断，在私有根目录用 ml/bin/python scan.py 续跑，成功后执行 ml/bin/python publish_ocr.py。私有库不通过公开 API 提供服务。
