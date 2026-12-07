# 知己 Zhiji

> 让任意大模型在回答你时"懂你"，而你的个人笔记永远不离开你的电脑。

模型有模型的上下文，项目有项目的上下文，**但人没有个人上下文**。
问 AI"我该做什么副业"，它会给你 100 个通用答案，因为它不知道你是谁、会什么、什么时候有空。

**知己 Zhiji** 在你的电脑上运行，把**云端大模型的广度**和**本地个人笔记的深度**结合起来：

```
你的问题 ──► 云端大模型（只看到问题本身）──► 20 个通用方案
                                              │
       你的笔记（只在本地）+ 本地小模型 ◄──────────┘
              │  补充：云端想不到、只适合你的方案
              │  评估：剔除和你情况冲突的
              │  排序：把最适合的排前面
              ▼
        为你量身定制的建议 + 对照报告 + 隐私审计
```

**例子**：一位"两个孩子的妈妈、只有晚上 9–11 点有空、擅长整理资料"的用户问副业建议。
- 纯云端回答：在线家教、闲鱼倒卖、直播带货……
- 知己回答：**把她已经整理好的早教资料做成打印包出售**——因为她的日记里写着"口算练习发小红书有 200 多个收藏，好多人私信要"。这是云端模型不可能知道的。

---

## 特点

- 🔒 **隐私优先**：云端只收到你的问题。笔记的读取、评估、总结全部在本机完成；每次外发内容都写进审计日志。
- 🔌 **不绑定任何厂商**：支持任意 OpenAI 兼容接口（OpenAI、Gemini、DeepSeek、通义千问、Kimi、智谱、OpenRouter、公司内部网关……）和 Anthropic Claude；也可以完全不用云端。
- 📓 **直接用你的 Obsidian / Markdown 笔记**：不需要改变记笔记的习惯，加个标签就能区分"画像"和"私密"。
- ✈️ **离线可用**：断网时本地模型直接根据笔记回答。
- 🪶 **轻量**：纯 Python，唯一的必需依赖是 `pydantic`；本地模型由你自己的 Ollama（或 LM Studio 等）提供，不打包进项目。

---

## 1 分钟体验（不需要任何 key）

项目自带一个虚构人物的示例笔记（`examples/vault/`）和演示配置，装好 [Ollama](https://ollama.com/download) 并下载模型（`ollama pull qwen3:8b && ollama pull bge-m3`）后：

```bash
git clone https://github.com/mailheqiang/zhiji.git
cd zhiji
ZHIJI_CONFIG=examples/config.demo.toml uv run zhiji index
ZHIJI_CONFIG=examples/config.demo.toml uv run zhiji ask --offline "我今年的副业目标是什么？"
ZHIJI_CONFIG=examples/config.demo.toml uv run zhiji web      # 打开聊天页面
```

## 快速开始（3 步）

### 1. 下载项目
```bash
git clone https://github.com/mailheqiang/zhiji.git
cd zhiji
```
（或在 GitHub 页面点 **Code → Download ZIP** 后解压。）

### 2. 双击安装
| 系统 | 操作 |
|---|---|
| macOS | 双击 `install.command` |
| Windows | 双击 `install.bat` |
| Linux / 命令行 | `./install.sh` |

安装脚本会依次完成：准备 Python 环境 → **配置向导** → 下载本地模型 → 建立笔记索引 → 自检。

配置向导只问 3 个问题：
1. **用哪个云端大模型**（从列表里选；选"不用云端"则完全本地运行）
2. **模型名和 API key**（key 输入时不显示，只保存在本机 `config.toml`）
3. **笔记文件夹路径**（直接回车可先用自带的示例笔记体验）

> 第一次需要下载本地模型（约 6.4GB），请预留时间和磁盘空间。
> 本地模型由 [Ollama](https://ollama.com/download) 运行（免费），没装的话安装脚本会提示你。

### 3. 开始使用：两种打开方式

| | 聊天页面（浏览器） | 工作台（独立窗口） |
|---|---|---|
| macOS | 双击 `chat.command` | 双击 `workbench.command` |
| Windows | 双击 `chat.bat` | 双击 `workbench.bat` |
| 命令行 | `./chat.sh` 或 `uv run zhiji web` | `./workbench.sh` 或 `uv run zhiji workbench` |
| 适合 | 只想聊天 | 想同时管理笔记、看报告、查外发记录 |

**工作台**是一个独立窗口（借助电脑上已有的 Chrome / Edge 的应用窗口模式，没有地址栏和标签页；都没有时用默认浏览器打开），左侧分组导航、右侧大面板，支持亮色 / 暗色：

| 分组 | 页面 | 作用 |
|---|---|---|
| 总览 | 概览 | 笔记、对话、报告、外发次数统计，最近 35 天使用点阵，运行状态 |
| 对话 | 聊天 | 内嵌的聊天页面，功能与浏览器版完全相同 |
| 我的上下文 | 画像 / 全部笔记 | 查看画像笔记；全部笔记的分类（私密笔记只显示文件名，不显示内容） |
| | AI 会看到什么 | 输入问题，预览云端会收到什么、本地模型会读到哪些笔记片段（只预览，不发送） |
| 结果 | 报告 | 历次个性化建议的完整报告 |
| 隐私 | 外发记录 | 每次处理是否联网、发给了谁、发了什么 |
| 系统 | 模型与连接 / 设置 | 一键自检；查看当前配置（API key 只显示是否已设置） |

两种方式用的是同一个本地服务和同一份数据，可以随时切换（工作台右上角「在浏览器中打开聊天」，聊天页面左下角「打开工作台」）。

**聊天页面**会在浏览器中打开（类似常见的 AI 聊天窗口）：
- **第一次打开时选择一个文件夹**，之后所有对话都会自动保存进去：每个对话一个 Markdown 文件（可以直接用 Obsidian 打开），"个性化建议"的完整报告放在其中的 `报告/` 子文件夹。
- 输入框上方有三种模式：

| 模式 | 发给云端的内容 | 适合 |
|---|---|---|
| **个性化建议** | 只有问题本身 | 副业、学习计划、职业选择等需要"懂你"的建议（2–5 分钟） |
| **问我的笔记** | 无，完全本地 | 问自己记录过的事、敏感话题、没网的时候（几秒） |
| **普通对话** | 本对话中的普通对话消息，不含笔记 | 和平常一样的 AI 聊天 |

> 页面由本机上的一个小服务提供，只有你自己的电脑能访问。关闭启动时弹出的终端窗口即停止。

### 也可以用终端
`start.command` / `start.bat` / `uv run zhiji chat`：
```
你> 我想做副业，有什么建议？              ← 个性化建议
你> /offline 我今年定的目标是什么？        ← 问我的笔记（完全不联网）
你> /index                                ← 改了笔记后重新索引
```

每个"个性化建议"都会生成一份报告，包含最终建议、推荐排序与理由、"如果云端不了解你"的对照、被排除的方案，以及**本次发送到云端的全部内容**。

---

### 更新到新版本

```bash
cd zhiji
git pull
```
你的配置（`config.toml`）、密钥（`secrets/`）、索引和聊天记录（`data/`）都不受 git 管理，更新永远不会覆盖它们。每个版本的变化见 [CHANGELOG.md](CHANGELOG.md)。

### 进阶：把自己的配置和资料放进单独的私有仓库

如果你想把自己的配置、文档、聊天记录也用 git 管理（例如在多台电脑间同步），可以建一个自己的私有仓库，和本项目并排放置：

```
某个文件夹/
├── zhiji/   ← 本项目（公开，只读使用，git pull 更新）
└── my-context/               ← 你的私有仓库：config.toml、启动脚本、聊天记录……
```
在 `my-context/` 里运行：`ZHIJI_HOME="$PWD" uv run --project ../zhiji zhiji web`。
这样公共代码和个人资料互不干扰：本项目更新时你自己决定何时 `git pull`，你的私有仓库也不会被影响。

## 支持的大模型

| preset | 服务 | 接入方式 |
|---|---|---|
| `openai` | OpenAI | OpenAI 兼容接口 |
| `anthropic` | Anthropic Claude | 官方 Python SDK |
| `gemini` | Google Gemini | OpenAI 兼容接口 |
| `deepseek` | DeepSeek | OpenAI 兼容接口 |
| `qwen` | 通义千问（阿里云百炼） | OpenAI 兼容接口 |
| `moonshot` | Kimi | OpenAI 兼容接口 |
| `zhipu` | 智谱 GLM | OpenAI 兼容接口 |
| `openrouter` | OpenRouter（聚合多家） | OpenAI 兼容接口 |
| `custom` | 任意 OpenAI 兼容接口（公司网关、自建 vLLM 等） | 填写 `base_url` |
| `none` | 不用云端 | 本地模型代替 |

- 模型名请以各服务商控制台为准（向导里手动填写，项目不写死任何模型）。
- 各服务的接口地址见 `src/zhiji/config.py` 中的 `PRESETS`，如有变化可在 `config.toml` 用 `base_url` 覆盖。
- 本地模型默认 Ollama（`qwen3:8b` + `bge-m3`），也可以换成 LM Studio / llama.cpp server / vLLM，见 `config.example.toml`。

---

## 整理笔记：两个标签就够了

| 标签 / 位置 | 作用 |
|---|---|
| `tags: [profile]` 或放在 `_profile/` 文件夹 | **画像笔记**：描述你自己（时间、技能、目标、约束、独特经历），每次都会完整读取 |
| `tags: [private]`、正文写 `#private`，或放在 `private/` 文件夹 | **私密笔记**：永远不读、不索引、不外发 |
| 其他笔记 | 按问题相关性自动检索最相关的几段 |

```markdown
---
tags: [profile]
---
# 时间安排
- 工作日 21:00–23:00 是唯一完整的自由时间
- 周末基本陪孩子，只有午睡时 1 小时
```

写笔记的诀窍：**写具体事实**（"21:00–23:00 有空"胜过"比较忙"）、**写清楚不会和不喜欢**（"英语一般""不喜欢推销"）、**记录真实反馈**（"发小红书有 200 个收藏"）。
示例见 `examples/vault/`。

---

## 隐私

| 内容 | 是否离开电脑 |
|---|---|
| 你的问题 | 混合模式下发送给云端；离线模式不发送 |
| 笔记的任何内容 | **不发送** |
| 私密笔记 | 不发送，**也不读取、不索引** |
| 补充方案、评分、排序、最终建议 | **不发送**，全部在本地生成 |

- 每份报告末尾都有"隐私审计"，`data/audit.log` 记录每一次外发。
- 聊天页面的"普通对话"只会把**普通对话模式下的消息**发给云端；同一对话里"个性化建议"和"问我的笔记"的内容（可能含有你的个人信息）永远不会被带上。
- 保存的聊天记录带有 `zhiji-chat` 标签，即使放在笔记库里也不会被当作你的个人资料（避免 AI 把自己说过的建议当成关于你的事实）。
- **不要在问题里写隐私**：问"我想做副业，有什么建议？"，你的情况交给本地去补充。
- `config.toml`（含 API key）和 `data/`（索引、报告）都已被 `.gitignore` 排除。

---

## 命令

```bash
uv run zhiji setup            # 配置向导
uv run zhiji install-models   # 检查 / 下载本地模型
uv run zhiji doctor           # 自检（加 --skip-cloud 不调用云端）
uv run zhiji index            # 建立 / 更新笔记索引
uv run zhiji ask "问题"       # 混合模式
uv run zhiji ask --offline "问题"   # 离线模式
uv run zhiji chat             # 交互模式（终端）
uv run zhiji web              # 聊天页面（浏览器）
uv run zhiji workbench        # 工作台（独立窗口；加 --browser 在浏览器标签页中打开）
```

---

## 电脑要求

- macOS（Apple Silicon，16GB 内存以上体验最佳）、Windows 10/11、Linux
- 约 8GB 磁盘空间（本地模型）
- 8GB 内存的电脑：在 `config.toml` 里设置 `[local] chat_model = "qwen3:4b"`

> Windows 安装脚本尚未在真机上充分测试，遇到问题欢迎提 Issue。

---

## 文档

- [用户手册](docs/USER_GUIDE.md)：详细使用说明、看懂报告、常见问题
- [架构说明](docs/ARCHITECTURE.md)：工作原理、目录结构、如何扩展
- [配置示例](config.example.toml)：所有可配置项

---

## 路线图

- [x] 混合模式（云端广度 + 本地个性化）、离线模式
- [x] 任意大模型接入、Obsidian 笔记、隐私审计
- [x] 浏览器聊天页面，对话自动保存到你选择的文件夹
- [x] 工作台（独立窗口）：概览、画像、笔记、AI 会看到什么、报告、外发记录、自检、设置
- [ ] L2 隐私等级：把用户确认过的脱敏约束（如"每天仅晚间 2 小时"）发给云端，发送前预览
- [ ] MCP Server：在 Claude Desktop / Cursor 等工具中直接调用你的个人上下文
- [ ] 笔记变化自动重新索引
- [ ] Obsidian 插件

## License

[MIT](LICENSE)
