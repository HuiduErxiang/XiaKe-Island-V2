# 贾维斯 · 医学创作工作台

贾维斯把医学文献检索、文章策划、写作与审核放在同一段对话里。每个对话最多绑定一个工作流，阶段确认、返工和恢复都在原对话中完成。独立看板提供只读进度、版本对比和成果下载。

| 命令 | 执行顺序 |
| --- | --- |
| `/article` | 观点生成 → 语义审核 |
| `/standard_chain` | 证据收集 → 编辑规划 → 写作编译 → 正文生成 → 质量审核 → 成稿交付 |

## 代码导航

- [工作台与部署说明](agent-runtime/README.md)
- [会话调度](agent-runtime/conversations.py) 和 [DeepSeek 接口](agent-runtime/dialogue.py)
- [工作流状态与版本](agent-runtime/workflow.py)、[常驻 Agent](agent-runtime/worker.py) 和 [队列](agent-runtime/cang.py)
- [对话页面](agent-runtime/index.html)、[工作流看板](agent-runtime/workflow.html) 和 [藏经阁](agent-runtime/review.html)

## 本地验证

在 Python 3.11 和 Node.js 18 或更高版本环境下运行。以下测试使用临时数据库和模拟响应，无需生产密钥。

```sh
cd agent-runtime
python3 -B test_chat.py
python3 -B test_workflow.py
node test_workflow_ui.js
```

## 部署边界

此版本对应已有 Linux 服务，依赖藏经阁 V2 数据库、原始文献、DeepSeek Harness、文档解析依赖与 systemd 服务配置。历史迁移脚本仅适用于原部署的首次迁移，请勿在现有数据库上重复执行。

通过服务器环境配置 [示例变量](.env.example)。真实密钥、文献、数据库和交付文件独立保管。仓库没有自动部署任务。当前 MVP 缺少身份验证，部署时应限制访问范围，避免上传患者身份信息。医学内容须经人工复核。
