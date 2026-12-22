# 藏经阁v2

服务器上的工作台和两个 Agent 共用 /var/lib/cang-v2/藏经阁v2.sqlite。原始文献保留原路径，documents.sha 标记文件内容，assets.id 沿用旧库 ID。jobs 保存任务与初稿，asset_provenance 记录审核与引用。content_versions、asset_relations、asset_tags、asset_chunks 和 asset_knowledge 是视图。embeddings 按切片保存 128 维 float32 向量。

公网 /jarvis/ 免登录，所有访客都能查看和修改工作台任务，审核人为自填标签。历史文献为 private。归档素材查询和推荐限制在 public_assets。医学检索可引用通过文本核对的待审文献，领取时再次校验。jarvis-api 使用 jarvis-store 用户，jarvis-agent@material 和 jarvis-agent@content 通过 /run/cang-v2/jobs.sock 领取任务，不直接访问数据库。API 仍提供 /jobs、/jobs/{id}、/assets、/recommend、/preview 和 /jobs/{id}/approve 或 finalize。worker.py 的旧管理命令已由 API 取代。

私有检索在服务器执行：

    cd /root/jarvis-pilot
    ml/bin/python search_v2.py '胃癌治疗'

模型文件来自受信的私有目录。旧版 PILOT.md 描述的是历史试点。迁移顺序为 migrate_v2.py prepare、switch_v2.sh、taxonomy.py，仅用于首次切换。历史库按原位保留，切换前队列一致性备份为 /root/jarvis-pilot/queue-pre-v2.sqlite，原代码在 pre-v2。切换后如需回滚须先备份 v2 并同步新增任务，不能直接恢复旧快照。

OCR 由 jarvis-private-ocr 生成候选库，cang-v2-ocr-import 等待完成后调用 migrate_v2.py sync，在事务内合并并校验，保留现有任务。两者均为一次性服务，重启后需检查进度。OCR 未完成时不要删除试点目录。全文切片和向量仍针对历史 PDF，新提交文本使用工作台审核和关键词推荐流程。

## 藏经阁 MVP 访问方式

公网入口为 /cang/ ，保留原 SSH 隧道。MVP 免登录，公开范围包括文献目录、原 PDF、模型提取结果及审核意见读写。审核人目前是自填标签。

- [ ] TODO 后续按团队需求增加登录、文献阅读与下载权限、审核权限和真实账号审计，同步启用 HTTPS。

## 对话工作台

GET /conversations 返回会话列表，加 thread 参数读取各轮。POST /chat 接收 message、可选 thread 和 mode（auto、lookup、material、write、review）。自动模式通过 DeepSeek 选择操作。每轮沿用 jobs 表，旧任务按独立会话展示。检索直接返回 answered，生成与整理交给常驻 Agent。编辑内容暂存于当前浏览器，继续改稿会将编辑稿发给服务端。审核归档需填写审核人并确认。公网免登录，避免提交患者隐私和机密资料。

部署时将 conversations.py 与 api.py、cang.py、index.html 一同安装。运行 python3 -B test_chat.py 在临时库验证检索、改稿、归档及复用。

智能对话模式由 dialogue.py 调用 DeepSeek 官方接口。jarvis-api 通过 systemd EnvironmentFile 获取 DEEPSEEK_API_KEY，文档解析子进程不继承该变量。模型接收当前需求和最近六轮截取的对话，选题时再提供检索片段。模型只能返回预设动作，审批和定稿仍需人工操作。手动选模式可跳过智能路由。并发上限为三个调度请求，服务异常时保留输入并提示重试。

## 文章工作流

在原对话输入 `/article 主题`（观点生成、语义审核）或 `/standard_chain 需求`（证据收集、编辑规划、写作编译、正文生成、质量审核、成稿交付）。只输入命令时可在下一轮补充需求。标准流程由素材 Agent 负责证据筛选，内容 Agent 负责规划到审核，程序负责交付。观点流程复用检索器并由内容 Agent 执行。对话可附一份已提取正文（限 24000 字），否则使用藏经阁检索。待审资料、机器审核结果仍需人工核对。

每个阶段需要在绑定对话中确认。通过卡片或输入“继续”“暂停”“恢复运行”“重试”“返工第2步：修改要求”“确认返工”“放弃操作”“取消工作流”控制。修改和恢复会保留旧版本，恢复时同时选择原有的上游。中途暂停不会强制终止已领取的模型请求。完成后可在对话另行审核归档。免登录期间任何访问者都能操作，请勿上传敏感材料。

工作流看板为相对路径 workflow?thread=会话ID，只读展示历史版本、原文、按行差异和下载。GET conversations?thread=... 返回 workflow 和 rev。POST chat 在工作流中必须携带 revision，旧版本返回 409。workflows.thread 是主键，每次决策和任务分派在同一事务内完成。阶段产物保存在 jobs，以 payload.workflow 区分。恢复和返工不会覆盖既有产物。更新时同时安装 workflow.py、workflow.html、index.html、worker.py、api.py、cang.py 和 conversations.py，确认队列空闲后重启 API 与两个 worker。运行 python3 -B test_chat.py 和 python3 -B test_workflow.py 进行隔离测试。

质量和语义审核由内容 worker 独立调用 DeepSeek 结构化接口，必须同时取回明确结论和报告，并通过本地引用与边界检查。响应不完整可重试，不推进到交付。非正文阶段遇到模型输出超限时会尝试一次精简生成。node test_workflow_ui.js 通过内存页面对象验证两页的基本渲染与按钮请求，不替代浏览器视觉验收。
