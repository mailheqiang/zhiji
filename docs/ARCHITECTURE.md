# 架构说明

## 设计原则

1. **Local-first**：笔记原文、索引、个性化推理全部留在本机。
2. **云端负责广度，本地负责懂你**：云端模型只拿到问题，生成多样化候选；本地模型结合笔记补充、筛选、排序、总结。
3. **厂商中立**：所有模型都通过 `ChatModel` / `Embedder` 两个接口接入。
4. **可审计**：每次外发写入 `data/audit.log`，报告里展示外发全文。
5. **最小依赖**：必需依赖只有 `pydantic`；HTTP 用标准库；Anthropic SDK 为可选依赖。

## 为什么不"把向量传到云端"

直觉上，把笔记向量化后只上传向量似乎更安全，但：
- 云端大模型的输入是文本，不接受外部 embedding 作为上下文；
- 向量不是加密：已有研究（如 Vec2Text, Morris et al., 2023）可从 embedding 高比例还原原文。

因此本项目选择"云端只看问题，个性化全部在本地完成"的两阶段架构。

## 流程

```
question
  │
  ├─[cloud]  ChatModel.chat_json(CLOUD_SYSTEM, question) ──► CandidateList (N 个)
  │            ├─ audit.log 记录外发全文
  │            └─ 超过 timeout 或出错 → 改用本地模型生成候选
  │
  ├─[local]  personal_context(): 画像片段全量 + 其余片段按问题检索 Top-K
  ├─[local]  supplement(): 根据笔记补充 M 个云端想不到的方案（不同类型、优先已验证反馈）
  ├─[local]  judge(): 分批评分（时间/技能/约束/兴趣 各 1-5），硬冲突直接排除
  │            └─ 各批共享相同前缀（画像 + 问题），本地服务可复用 KV cache
  ├─[local]  rank(): 达标（≥ min_score）的候选放在一起相对排序；隐藏来源，避免偏爱自己的方案
  └─[local]  summarize(): 写最终建议
```

离线模式：`personal_context()` → 本地模型直接回答。

## 目录结构

```
zhiji/
├── install.command / install.sh / install.bat / install.ps1   一键安装
├── chat.command / chat.sh / chat.bat                          一键打开聊天页面
├── workbench.command / workbench.sh / workbench.bat           一键打开工作台（独立窗口）
├── start.command / start.sh / start.bat                       终端交互模式
├── config.example.toml        所有配置项说明（config.toml 由向导生成，不提交）
├── src/zhiji/
│   ├── cli.py                 命令行：setup / install-models / doctor / index / ask / chat / web
│   ├── webapp.py              聊天页面的本地服务（标准库 http.server，仅 127.0.0.1，口令保护）
│   ├── web/index.html         聊天页面（单文件，无外部依赖）
│   ├── web/workbench.html     工作台页面（单文件，无外部依赖）
│   ├── web/md.js              两个页面共用的安全 Markdown 渲染
│   ├── workbench.py           工作台的只读数据接口（概览、笔记、报告、审计日志、设置）
│   ├── checks.py              自检逻辑（zhiji doctor 与工作台共用）
│   ├── chatlog.py             聊天记录保存（Markdown + JSON）
│   ├── config.py              配置加载、厂商预设 PRESETS
│   ├── vault.py               读取笔记：私密过滤、画像识别、分块
│   ├── knowledge.py           向量索引（JSON 文件）、检索、个人上下文组装
│   ├── pipeline.py            混合模式 / 离线模式、审计日志
│   ├── prompts.py             所有提示词
│   ├── schemas.py             结构化输出（pydantic）
│   ├── report.py              Markdown 报告
│   └── providers/
│       ├── base.py            ChatModel / Embedder 接口、HTTP、JSON 容错解析
│       ├── openai_compat.py   任意 OpenAI 兼容接口（云端或本地）
│       ├── anthropic_sdk.py   Anthropic 官方 SDK
│       └── ollama.py          Ollama 原生接口（默认本地）
├── demo/                      演示数据：模拟人生/（虚构人物的笔记）、config.demo.toml、README.md
│                              没有 config.toml 时自动使用（演示模式）
├── tests/                     离线单元测试（无需模型）
└── docs/
```

运行时生成（均被 .gitignore 排除）：`config.toml`、`.venv/`、`data/index-*.json`、`data/results/`、`data/audit.log`。

## 聊天页面的安全设计

- 服务只监听 `127.0.0.1`，局域网里的其他电脑无法访问。
- 每次启动生成随机口令，嵌入页面；所有 `/api/*` 请求必须携带，其他网站的脚本拿不到它。
- 校验 `Host`（防 DNS rebinding）和 `Origin`（防其他网站跨站调用）。
- 页面不引用任何外部资源；模型输出先转义再做 Markdown 渲染，不会执行其中的 HTML / 脚本。
- 报告读取限制在聊天文件夹的 `报告/` 内，对话 ID 有格式校验，防止路径穿越。
- 同一对话同一时间只处理一条消息；所有回答串行使用本地模型。
- "普通对话"只把普通对话模式的历史发给云端，其他模式的问答不会被转发。
- 工作台的接口全部只读（除更换聊天文件夹、重新索引）；私密笔记的内容和标签都不会返回，API key 只返回"已设置 / 未设置"；笔记读取限制在笔记文件夹内。
- 独立窗口使用 Chrome / Edge 的 `--app` 模式和单独的浏览器配置目录（`data/app-window/`），不会读写你平时浏览器的数据。

## 扩展

### 接入新的模型服务
- 如果它兼容 OpenAI Chat Completions：只需在 `config.py` 的 `PRESETS` 加一行（或用户直接用 `preset = "custom"`）。
- 否则：在 `providers/` 新建一个类，继承 `ChatModel` 实现 `chat()`；如果服务支持原生结构化输出，设置 `native_schema = True` 并覆盖 `chat_json()`。然后在 `providers/__init__.py` 的工厂函数里注册。

### 结构化输出的容错
不支持原生 JSON Schema 的模型：`ChatModel.chat_json()` 会把 Schema 写进提示词，去掉 `<think>` 推理块和 Markdown 代码块后解析，失败时带着错误信息重试一次。

### 调整流程
提示词都在 `prompts.py`；数量、阈值等在 `config.toml` 的 `[pipeline]`。

## 已知限制

- 向量检索是纯 Python 遍历，适合几千个片段规模；更大的知识库可替换为 sqlite-vec / LanceDB。
- 笔记变化需要重新索引（交互模式启动时会自动检测）。
- 本地小模型（8B）的判断仍会出错：绝对分数偏高（入选方案常常都是 20/20，排名主要靠相对排序决定）；
  补充的方案有时是同一想法的变体；个别规则执行不到位。报告中的理由和引用便于人工核对。
  更大的本地模型（如 14B 以上）会明显改善。
- 云端调用有硬性超时（`[cloud] timeout`），超时后自动改用本地模型生成候选，报告的隐私审计会注明问题已发出。
- Windows 安装脚本尚未在真机上充分测试。
