# Research Ledger 5 分钟上手教程

> 这是一份**面向真实科研/开发一天流程**的极简教程，带你用 5 分钟串完：**核心科研账本（必选主线）** + **科研现场笔记 Field Notes（按需可选扩展）**。

---

## 0. 安装与交互选配（1 分钟）

```bash
git clone https://github.com/W1413580489/research-ledger.git
cd research-ledger
pip install -e .
```

安装后，运行一次交互式向导 **`lab setup`**，按提示选择**语言版本（中文 / English）**、**是否开启可选扩展**以及**你的 AI 客户端**：

```bash
lab --root ./my-study setup
```

- 选 **`core`（默认）**：仅启用核心科研账本，界面和工具最干净；
- 选 **`full`**：核心科研账本 + 可选「科研现场笔记（Field Notes）」扩展；
- 选 **`notes-only`**：不建 `00~08` 账本，只独立用 Field Notes 记笔记。

把向导输出的配置粘贴进对应客户端（Codex / Antigravity / TRAE / WorkBuddy / DeepSeek Harness / Claude Code / Cursor）即可生效。

---

## 第一部分：核心科研账本（5 步走完一轮实验与换 Agent 交接）

> 适用场景：你用 Agent A 跑实验、用 Agent B 写论文或做下一轮迭代，不希望来回手动复制历史、更不希望 AI 误引过期/未核准数字。

### 第 1 步：初始化研究项目

```bash
lab --root ./my-study init \
  --name "Retrieval Ablation Study" \
  --objective "评估固定预算下的检索候选池上限" \
  --plan "阶段1 冻结评测集 -> 阶段2 跑消融实验 -> 阶段3 裁决并导出" \
  --profile academic-research \
  --authority git_main_authority \
  --lang zh
```

> 如果是个人软件开发项目，只需把 `--profile` 改成 `personal-dev`；想要纯英文文档把 `--lang` 改成 `en`。

初始化完成后，目录里会自动生成 `00~08` 骨架和 `TIMELINE.md`。**平时人机协作只盯一个入口文件：`08-当前研究进度.md`。**

### 第 2 步：记录实验草稿与实验批次（零额外模型调用）

让 Agent A 在 `04` 草稿区拟定实验计划，并在实验跑完后自动入账：

```bash
# 在 04 草稿区新建/迭代实验方案（无需审批）
lab --root ./my-study draft-plan --plan-id plan-k8 --title "候选池 k=8 消融"

# 跑完实验后登记批次与指标结论（指标默认状态为「未核准」）
lab --root ./my-study record-batch --batch-id batch-01 --plan-id plan-k8 --status finished --verify verified
lab --root ./my-study record-claim \
  --pool suite-a --comparison "k=8 vs k=4" --metric recall \
  --value "84.0%" --batch-id batch-01 --evidence-id ev-run01
```

如果你在 `evidence/runs/` 下按规范输出了 `run_manifest.json`，任务结束直接跑一行自动对账即可：

```bash
lab --root ./my-study reconcile
```

### 第 3 步：无打扰提交关键决策，人工一键审批

当研究出现需要冻结基线、切换正式数据集或核准结论为「正式可引用」的关键节点时，Agent 只提交候选决策卡（`lab propose`），**绝不越权直接改正式主线**：

```bash
# Agent 提交候选决策卡（同一议题反复修改会复用同一张卡，不刷屏）
lab --root ./my-study propose \
  --topic freeze-suite-a \
  --event-type activate_dataset_or_protocol \
  --title "冻结 Suite A v1 为正式评测集" \
  --scope suite-a \
  --payload-json '{"dataset_ref":"suite-a@v1","protocol_ref":"proto-v1"}'
```

你随时在本地终端打开零端口审批面板（或在 Antigravity 侧边栏打开 **Proposal Review** 面板），一键批准、微调、暂缓或丢弃：

```bash
lab --root ./my-study review
```

### 第 4 步：换一个新 Agent，零复述直接接手

切到新会话或新客户端时，不需要复制之前几千字聊天记录，只需对新 Agent 说一句：

> “先读 `08-当前研究进度.md` 和 `TIMELINE.md`，基于当前正式可引用结论帮我设计下一轮对比实验。”

新 Agent 会立刻看到最新 `seq` 版本号、现行方案、隔离中的局部冲突、哪些数字「可引用」、哪些处于「暂缓引用/未核准」，直接进入正题。

### 第 5 步：阶段收尾，导出可核验审阅包

需要发给导师、合作者或留档投稿时，一键按范围与可见性打包（默认仅含 `public`，自动校验全部链接与 SHA-256 哈希）：

```bash
lab --root ./my-study export --out ./review-pack --mode formal --visibility public
```

---

## 第二部分：可选扩展 —— 科研现场笔记 Field Notes（3 步按需使用）

> 适用场景：你在和 Claude / Gemini / GPT / DeepSeek 讨论主线时，对方突然冒出一句特别好的论文反驳角度或实验灵感——**现在不想打断主线，也不想让 AI 替你写总结“加戏”**，只想原字存下来以后随时翻。

### 第 1 步：按需开启扩展

- **方式 A（交互向导）**：运行 `lab --root ./my-study setup`，第 2 步选 `full`（或独立 `notes-only`）。
- **方式 B（命令行参数）**：配置客户端时加 `--with-notes`（如 `lab setup-client codex --lang zh --with-notes`）。
- **方式 C（Antigravity 独立插件）**：额外安装 [plugins/antigravity/research-ledger-field-notes](../plugins/antigravity/research-ledger-field-notes)。

### 第 2 步：三种零摩擦录入方式（严禁 AI 写摘要）

所有入口都写入同一份 `notes/<分桶>/*.md`，自动快照当时的 `ledger_seq` 与 Git 分支，并用 `immutable_sha256` 锁死原文：

1. **Antigravity 侧边栏图形面板**：打开 **Field Notes**，左侧粘贴原文摘录（`Ctrl+V`）、点选分桶（`支持证据` / `反例与风险` / `论文素材` / `条件储备`）与来源 AI，右侧随手写一句「这句话的用处」，点 **保存** 后表单自动清零复位。
2. **任意 MCP 客户端对话内直接贴**：把别的 AI 里那几句有用的话复制粘贴到当前主 Agent，直接说一句：
   > “把这几句原字存进「反例与风险」，来自 DeepSeek，用途是回应审稿人对搜索空间的质疑。”
3. **终端剪贴板一行速存**：在任意窗口复制后，终端执行：
   ```bash
   lab --root ./my-study note clip -b counter -s DeepSeek -m "回应审稿人搜索空间质疑"
   ```

### 第 3 步：卡片式查看整理，成熟思路转正进主账本

- **查看与管理分桶**（Antigravity 面板点右上角 **查看**）：
  - 顶部仅保留搜索框，下方直接是**分桶卡片**（右上角 `+ 新建`，每张卡片自带蓝色 **编辑**、红色 **删除**；删除非空分桶时会弹窗确认，并自动把内容安全迁入「归档」不丢件）；
  - 点进分桶卡片后，每条内容以**纯文字卡片**呈现（自动去除 `#` / `*` / `-` 等 Markdown 符号），支持跨桶移动或红色 **归档**。
- **把成熟灵感升级为正式账本资产**：当某条现场笔记确认要开跑实验，一行将其升级为 `04` 草稿计划（并自动与正式账本建立溯源）：
  ```bash
  lab --root ./my-study note promote <note_id> --to draft_plan --title "补跑跨步漂移探针实验"
  ```

> **安全隔离保证**：`notes/` 目录永远不会混入 `08-当前研究进度.md`、`TIMELINE.md` 和 `lab export --mode formal` 正式审阅包；盲核角色（`blind_reviewer`）无权读写。

---

## 日常最常用命令速查

| 场景 | 命令 |
| :--- | :--- |
| 选语言 / 选扩展 / 生成客户端配置 | `lab --root ./my-study setup` |
| 初始化新项目 | `lab --root ./my-study init --name "..." --objective "..." --plan "..." --lang zh` |
| 任务结束自动对账与刷新视图 | `lab --root ./my-study reconcile` |
| 人工审批待决候选决策卡 | `lab --root ./my-study review` |
| 导出正式审阅包 | `lab --root ./my-study export --out ./review-pack --mode formal` |
| 剪贴板一行存现场笔记（可选扩展） | `lab --root ./my-study note clip -b counter -s DeepSeek -m "用途"` |

更多细节请查阅：[多客户端接入指南](CLIENT_SETUP.md) · [科研现场笔记文档](FIELD_NOTES.md) · [中英双语术语词典](GLOSSARY.md)
