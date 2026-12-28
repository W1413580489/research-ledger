# 从实验设计到论文核查：Research Ledger 完整科研实践教程

> **以「草莓叶片病害识别（合成教学基准）」为主线，演练基线冻结、故障留痕、数据漂移拦截、跨会话接手与论文引用溯源**
>
> [English Version](RESEARCH_WALKTHROUGH.md) · [5 分钟快速上手](TUTORIAL_ZH.md) · [设计理念与演进](DESIGN_PHILOSOPHY_ZH.md) · [可运行示例源码](../examples/research-walkthrough/README_ZH.md)

---

> **合成数据与角色模拟声明**
>
> 1. 本教程引用的所有实验数值、批次编号、证据 URI 与进度节选，均由仓库自带的 [examples/research-walkthrough/run_walkthrough.py](../examples/research-walkthrough/run_walkthrough.py) 在纯 Python 环境下真实计算生成，**无需 GPU、无需深度学习框架、无需付费模型 API**。
> 2. 示例数据集（`strawberry_v1_holdout.csv` 与 `strawberry_v2_cleaned.csv`）为**合成教学基准数据**，仅用于演示 Research Ledger `0.8.0` 的科研治理流程，不代表真实农学或植物病理学实证结论。
> 3. 一键演示脚本在本地以程序化方式模拟了 `verifier`（独立核验）与 `human_approver`（人工审批）角色；在真实科研项目中，这两步必须由研究者本人通过独立人工通道（`lab review --gui`、`lab review` 或 Git PR）完成。

**前置条件**：如果你尚未安装 Research Ledger 或尚未接入 Codex / Antigravity 等 AI 客户端，请先阅读 [安装与诊断](INSTALL.md) 或 [5 分钟快速上手](TUTORIAL_ZH.md)。本教程不再重复安装步骤，而是直接展示研究账本在一个跨会话科研项目中的完整介入时机与人机分工。

在仓库根目录执行以下命令，即可在本地复现本教程的全部产物并逐字核对输出：

```bash
python examples/research-walkthrough/run_walkthrough.py --lang zh --out ./tmp-strawberry-demo
```

---

## 一、没有研究账本时：为什么多会话 AI 科研会在第四次对话失控？

设想一项典型的计算机视觉小课题：**评估“模糊感知加权病斑原型分类器（`weighted_diagnostic`）”在草莓叶片四分类任务上是否优于“无权重欧氏质心基线（`centroid`）”**。

在不引入研究账本的情况下，研究者与 AI 助手常按如下四次独立对话推进工作：

- **对话 1**：确定测试集 `strawberry-v1`（$N=80$，含 16 个低对比度模糊田间样本），运行质心基线，得到 `macro_f1 = 0.9004`；顺手做了一组四特征无权重 L1 消融（移除 `white_patch_index` 与 `edge_necrosis`），掉到 `0.7869`。
- **对话 2**：尝试新的加权分类器，设 `batch_size=256` 触发显存不足中止；把日志覆盖后改为小批量重跑。
- **对话 3**：为了提高分数，顺手剔除了 16 个模糊样本构成清洗子集 `strawberry-v2`（$N=64$），加权分类器跑出 `macro_f1 = 0.9688`。
- **对话 4**：开启新会话撰写论文实验章节，请 AI 根据目录里的历史输出汇总主表。

此时若缺乏结构化的版本、证据与引用约束，极易写出一句看似合理实则失实的结论——*“改进模型将宏平均 F1 从 0.9004 提升至 0.9688（+6.84 个百分点）。”*

然而，如果把原始基线也放到清洗子集 `strawberry-v2` 上独立复算，完整的 $2 \times 2$ 真相如下：

| 分类器 | 冻结全集 `strawberry-v1`（$N=80$） | 清洗子集 `strawberry-v2`（$N=64$） |
| --- | ---: | ---: |
| 原始欧氏质心基线（`centroid`） | `0.9004`（模糊子集 `0.6250`） | **`0.9688`** |
| 模糊感知加权原型（`weighted_diagnostic`） | `0.9256`（模糊子集 `0.7500`） | **`0.9688`** |
| **同集真实增益（$\Delta \text{macro-F1}$）** | **`+2.52` 个百分点** | **`0.00` 个百分点** |

仅剔除 16 个模糊样本就足以让原始基线拿到完全相同的 `0.9688`；真正由算法带来的增益是冻结全集上的 **`+2.52` 个百分点**（主要来自模糊子集准确率从 `0.6250` 升至 `0.7500`），而非跨集相减制造出的 `+6.84` 个百分点假象。下面演示 Research Ledger 如何在每一环节截住这类问题。

---

## 二、自然语言建档、冻结基线与预登记门槛

使用 Research Ledger 并不要求研究者手写 SQL 或记忆 MCP 工具参数。在项目工作区中，直接向已接入插件的 AI 助手提出自然语言指令即可：

> 请为当前草莓叶片病害识别项目建立科研版研究账本，项目名称为「草莓叶片病害识别研究」，存放在当前目录的 `研究审阅包` 子目录并绑定当前工作区；随后起草正式对照方案 `plan-leaf-cls-v1`，冻结数据集 `strawberry-v1` 与评测协议 `proto-cls-v1`，以 `macro_f1` 为主指标并预登记复盘门槛 `macro_f1 >= 0.85`。

在支持 MCP Apps 的客户端中，也可以通过「研究档案身份证」面板完成首次建档与工作区绑定（确认后写入 `.research-ledger.json` 并固定唯一 `project_uuid`）：

<p align="center"><img src="images/archive-setup-zh.png" width="520" alt="研究档案身份证首次设置示意图，选择科研版模板与工作区绑定"></p>

*注：上图为模拟宿主环境下的插件面板示意截图；实际问答卡片外观因客户端而异。*

### 这一步的关键分工：草稿探索 vs. 正式冻结

1. **AI 起草并提交门控提案**：Agent 调用 `draft_plan` 写入草稿方案，并分别针对“冻结数据集/协议（`activate_dataset_or_protocol`）”与“定稿正式实验方案（`approve_experiment_plan`）”提交待审提案。
2. **明确区分探索与正式**：
   - `is_exploratory = true`（探索性方案）：允许灵活试错，不触发正式偏离门控与预登记门槛检查，但结论默认不可直接替代正式主口径；
   - `is_exploratory = false`（正式方案，如本例 `plan-leaf-cls-v1`）：经人工批准冻结后，后续任何批次若偏离 `strawberry-v1` 或 `proto-cls-v1`，程序都会自动标注 `drift_flags`；若实测 `macro_f1 < 0.85`，程序会自动登记中性复盘记录。
3. **研究者人工冻结**：研究者在本地运行 `lab --root ./研究审阅包 review --gui`（或终端 `lab review`）确认批准。批准后，`03` 数据集版本、`04` 已定稿方案与 `08` 现行指针自动同步。

---

## 三、运行基线与零手抄自动对账（`reconcile --readback`）

完成基线冻结后，第一轮实验运行欧氏质心基线（`batch-baseline-centroid`），数据流如下：

```text
运行 evaluate_classifier.py（centroid · strawberry-v1）
          ↓
产出 metrics.json + confusion_matrix.csv + run_manifest.json
          ↓
执行 lab --root <档案> --expect-project <UUID> reconcile --readback batch-baseline-centroid
          ↓
程序确定性计算 SHA-256 → 登记不可变证据 ev:// → 写入 Batch（finished / pending_verify）
          ↓
Agent 读回实测文件 → record_claim 登记待核准结论（claim_status = unapproved）
```

清单文件 `evidence/runs/batch-baseline-centroid/run_manifest.json` 不手填任何哈希，全部交由程序计算：

```json
{
  "batch_id": "batch-baseline-centroid",
  "plan_id": "plan-leaf-cls-v1",
  "execution_status": "finished",
  "verification_status": "pending_verify",
  "config_version": "centroid-v1",
  "dataset_ref": "strawberry-v1",
  "protocol_ref": "proto-cls-v1",
  "summary": {
    "run_name": "Euclidean centroid baseline on strawberry-v1",
    "parameters": {"model": "centroid", "distance": "l2_unweighted"},
    "results": {"accuracy": 0.9, "macro_f1": 0.9004, "blurry_subset_accuracy": 0.625},
    "timeline_group": {
      "task_title": "基线与方法对照",
      "group_title": "v1 冻结基线"
    }
  },
  "artifacts": [
    {"path": "metrics.json", "evidence_id": "baseline-centroid-metrics", "visibility": "public"},
    {"path": "confusion_matrix.csv", "evidence_id": "baseline-centroid-cm", "visibility": "public"}
  ]
}
```

使用 `0.8.0` 新增的定向读回入口 `lab reconcile --readback batch-baseline-centroid` 后，账本在一次本地命令内完成入账并返回该批次的 `manifest_sha256`、`drift: false` 以及每件公开证据的 `evidence_id` 与完整 SHA-256，无需再额外拉取全库证据列表。

**此时最容易被忽略的边界**：虽然程序已经跑完（`execution_status = finished`），但 `verification_status` 仍强制停留在 `pending_verify`，且刚登记的 `macro_f1 = 0.9004` 结论仍处于 `unapproved`。若此时尝试跳过工件核验直接提议将其升为 `citable`，引擎会立即抛出 `PrerequisiteError(missing=['batch_verified'])` 予以拦截。

---

## 四、保留负结果、技术故障与数据版本漂移

真实科研中，真正决定后期不踩坑的往往不是“最好那次运行”，而是**未达标的消融、报错中断的运行以及悄悄改了条件的探索**。在示例脚本中，接下来的三组运行分别触发了三类典型治理机制：

### 1. 低于预登记门槛的消融（`batch-ablation-l1`）

运行仅保留四项特征（`green_ratio`、`lesion_area_pct`、`brown_spot_index`、`blur_score`）、移除 `white_patch_index` 与 `edge_necrosis` 的无权重 L1 消融模型 `l1_unweighted`，实测 `macro_f1 = 0.7869`（低于预登记门槛 `0.85`）。

`record_claim` 登记该结论时，账本自动在 `06-失败实验负面结果及原因.md` 追加一条**中性**待复盘记录（不自动定性“方法无效”）：

```markdown
### `fail-thr-clm-5472eb987b` 低于预登记门槛（待复盘归因）

- **归因状态**：待查
- **关联批次/结论**：`batch-ablation-l1` / `clm-5472eb987b`
- **说明**：指标 macro_f1 实测值 0.7869 低于预登记门槛 0.85（仅记录数值未达标，尚未定性根因，严禁直接解读为方法无效）
```

### 2. 技术故障留痕（`batch-weighted-oom`）

运行加权分类器并在 `batch_size=256` 下触发模拟 8 GiB 显存溢出（`execution_status = failed_tech`）。通过 `reconcile --readback batch-weighted-oom` 将失败批次与 `failure.log`（`ev://weighted-oom-log`）一并归档，同时在 `06` 记录技术故障归因。后续会话无需重新用 `batch_size=256` 踩一遍同样的坑。

### 3. 数据集清洗偏离（`batch-weighted-v2-drift`）

在剔除 16 个模糊样本后的 `strawberry-v2`（$N=64$）上运行加权分类器，表面 `macro_f1` 跳升至 `0.9688`。清单如实声明 `"dataset_ref": "strawberry-v2"` 后，账本采取**“非阻断留痕 + 阻断误晋升”**策略：

- **允许客观入账**：不丢弃已消耗算力的实验产物，同时自动在批次摘要写入 `drift_flags: ["dataset_ref_mismatch(strawberry-v2!=strawberry-v1)"]`，`readback` 返回 `"drift": true`；
- **阻断错误比较**：调用 `review_experiments` 将 `batch-baseline-centroid` 与 `batch-weighted-v2-drift` 并置比较时，系统返回 `comparable_to_baseline = false`、`ranking_allowed = false`，明确标示原因为 `数据集不同：strawberry-v1 → strawberry-v2`；
- **阻断无限制晋升**：即便独立核验确认其原始文件完整（`verified`），若试图将其结论直接晋升为无限制正式口径 `citable`，服务端仍会抛出 `PrerequisiteError(missing=['drift_resolved_or_restricted'])` 强行拦截。

最后，在关闭会话 1 前，Agent 通过 `save_discussion` 留下一条交接讨论，说明 `v2` 高分存在数据偏离、建议下一会话在冻结集 `strawberry-v1` 上以 `batch_size=64` 补跑匹配对照（该讨论仅作交接参考，不构成执行授权或正式审批）。

---

## 五、关闭会话，由全新 AI 接手并完成匹配补跑

现在关闭对话窗口，在全新的会话（甚至更换另一款 AI 客户端）中打开同一工作区，只需输入一句自然语言：

> 请接续这个工作区已有的研究账本，核对项目名称和 UUID，然后告诉我目前完成了哪些实验、存在哪些失败或数据偏离、哪些数字当前不能写进论文，以及接下来应该优先补跑什么。

全新会话无需读取任何旧聊天记录，只需按固定顺序调用只读接口即可还原全局状态：
1. `binding_resume` / `get_current_status`：核对唯一 `project_uuid`、当前台账序号、现行冻结版本（`strawberry-v1` / `proto-cls-v1`）与待确认的交接讨论；
2. `review_timeline({"handoff": true})`：系统自动按 `(plan_id, dataset_ref, protocol_ref)` 将历史运行拆分为 **`strawberry-v1`** 与 **`strawberry-v2`** 两个独立任务作用域，并直接标出当前异常 `1` 项（`batch-weighted-oom`）与待查/未闭环失败 `2` 项；
3. `review_experiments`：确认 `batch-weighted-v2-drift` 相对基线不可直接排序（`scope_comparable = false`）。

据此，新会话不会把 `0.9688` 直接写成改进增益，而是执行**匹配补跑**（`batch-weighted-v1-matched`）：
- 在冻结全集 `strawberry-v1`（$N=80$）上以真实生效参数 `drop_blurry=False`、`blur_threshold=0.65`、`contrast_boost=1.18` 运行 `weighted_diagnostic`，实测 `macro_f1 = 0.9256`、`accuracy = 0.9250`、`blurry_subset_accuracy = 0.7500`；
- 在分类器推理执行的**现场落盘点**（`evaluate_model` 内部消费参数前）调用 `save_observation(...)` 写入 `observation.json` 并随批次纳入 `reconcile --readback batch-weighted-v1-matched`；随后可直接运行离线一致性核查命令：

```bash
lab --root ./tmp-strawberry-demo/研究审阅包 lint --run-dir ./tmp-strawberry-demo/研究审阅包/evidence/runs/batch-weighted-v1-matched
```

核查输出确认 `runtime = pass`、`runtime:dataset_ref = pass`，且全部已声明参数（`model`、`drop_blurry`、`blur_threshold`、`contrast_boost`）均与实际生效参数一致；
- 独立核验批次后，调用 `review_experiments` 比较 `batch-baseline-centroid` 与 `batch-weighted-v1-matched`，条件范围核对通过（`comparable_to_baseline = true`）。

---

## 六、人工裁决、论文写作核查与只读复盘

### 1. 服务端三道硬防线与独立人工审批

在最终核准阶段，示例脚本逐一验证了三项由代码强制执行、不依赖模型自觉的边界防线：

| 验证项 | 触发操作 | 引擎返回结果 |
| --- | --- | --- |
| 防线 1：未核验禁晋升 | 工件仍为 `pending_verify` 时提交 `citable` 提案 | 拦截：`PrerequisiteError`（`missing=['batch_verified']`） |
| 防线 2：禁止 Agent 自批 | Agent 会话尝试直接调用 `approve_proposal(role="agent")` | 拦截：`PermissionDeniedError`（HTTP `403`） |
| 防线 3：偏离口径禁无限制晋升 | 试图将 `strawberry-v2` 偏离批次升为无限制 `citable` | 拦截：`PrerequisiteError`（`missing=['drift_resolved_or_restricted']`） |

在真实科研中，Agent 会话侧边栏仅以只读模式展示待审提案卡，研究者在本地通过 `lab --root ./研究审阅包 review --gui` 或 `lab review` 独立审阅并拍板：

<p align="center"><img src="images/workflow-preview-zh.png" width="520" alt="Agent 会话中的只读待审提案面板示意图"></p>

*注：上图为模拟数据下的只读提案审阅面板示意；实际审批按钮仅在独立人类通道解锁。*

经过人工裁决（演示脚本中由程序模拟 `verifier` 与 `human_approver` 角色），自动生成的 `08-当前研究进度.md`（`seq=31`）呈现出清晰的引用分级（以下为实跑输出的原样节选）：

```markdown
## 三、正式可引用结论（本账本）

| 题池 | 对照/臂 | 指标 | 数值 | 证据版本 | 引用状态 | 解释边界 |
| --- | --- | --- | --- | --- | --- | --- |
| strawberry-v1 | centroid-baseline | macro_f1 | **0.9004 (acc=0.9000, blurry=0.6250, N=80)** | `ev://baseline-centroid-metrics` | 可引用（正式口径） (`citable`) | 正式主口径 |
| strawberry-v1 | weighted-diagnostic-matched | macro_f1 | **0.9256 (acc=0.9250, blurry=0.7500, N=80)** | `ev://weighted-v1-metrics` | 可引用（正式口径） (`citable`) | 正式主口径 |
| strawberry-v2 | weighted-diagnostic-cleaned | macro_f1 | **0.9688 (acc=0.9688, N=64 cleaned)** | `ev://weighted-v2-metrics` | 受限可引用 (`citable_restricted`) | 仅适用于去除 16 个模糊样本后的清洗子集 strawberry-v2 (N=64)；不可与冻结全集 strawberry-v1 (N=80) 基线直接做差宣称增益。 |

## 五、实验批次运行与校验概况

| 批次编号 | 关联方案 | 运行状态 | 工件校验状态 | 配置版本 | 工件指纹 |
| --- | --- | --- | --- | --- | --- |
| `batch-baseline-centroid` | `plan-leaf-cls-v1` | 运行结束 | 校验通过 | centroid-v1 | `...` |
| `batch-ablation-l1` | `plan-leaf-cls-v1` | 运行结束 | 待校验 | l1-ablation-v1 | `...` |
| `batch-weighted-oom` | `plan-leaf-cls-v1` | 运行异常 | 待校验 | weighted-bs256-oom | `...` |
| `batch-weighted-v2-drift` ⚠ 口径偏离 | `plan-leaf-cls-v1` | 运行结束 | 校验通过 | weighted-v2-cleaned | `...` |
| `batch-weighted-v1-matched` | `plan-leaf-cls-v1` | 运行结束 | 校验通过 | weighted-v1-matched | `...` |

> 提示：当前另有 **1** 条已登记但处于「未核准」的指标，未进入上方正式可引用表。
```

### 2. 论文实验章节起草与逐数核查

此时向写作 Agent 发出指令：

> 请严格依据 `08-当前研究进度.md` 第三节已核准结论起草论文实验结果：正式主表只收 `citable` 结论并列出对应批次与 `ev://` 证据；`citable_restricted` 结论单列补充并附边界说明；未核准结论与失败记录仅列在文稿之外的内部核查清单中。

据此将**可入论文内容**与**内部核查清单**严格拆分为三层，避免未核准或跨集数字混入主表：

**（1）论文正式主表（仅限 `08` 第三节 `citable` 结论，同集匹配 `strawberry-v1`，N=80）**

| 实验组 | `macro_f1` | 模糊子集准确率 | 溯源批次与证据 | 引用资格 |
| --- | ---: | ---: | --- | --- |
| 欧氏质心基线（`centroid`） | `0.9004` | `0.6250` | `batch-baseline-centroid` · `ev://baseline-centroid-metrics` | `citable` |
| 加权病斑分类器（`weighted_diagnostic`） | `0.9256`（`+2.52` pp） | `0.7500`（`+12.50` pp） | `batch-weighted-v1-matched` · `ev://weighted-v1-metrics` | `citable` |

*注：括号内 `+2.52` pp 与 `+12.50` pp 为同集 `strawberry-v1` 下两条已核准 `citable` 记录的算术差值，原始数值均已在 `08` 第三节登记。*

**（2）受限补充观测（`citable_restricted`，须单列并附强制边界说明）**

- `batch-weighted-v2-drift`（`ev://weighted-v2-metrics`）：在剔除 16 个模糊样本后的清洗子集 `strawberry-v2`（$N=64$）上 `macro_f1 = 0.9688`。**边界声明**：仅反映无模糊清洗子集表现，不得与 `strawberry-v1` 基线直接做差宣称算法增益。

**（3）内部写作排除清单（不写入论文主表）**

- `batch-ablation-l1`（`ev://ablation-l1-metrics`，`macro_f1 = 0.7869`）：当前状态为 `unapproved`（低于预登记门槛 `0.85`，待复盘归因），不进入正式文稿。
- `batch-weighted-oom`（`ev://weighted-oom-log`）：`failed_tech` 技术故障记录，无正式结论。

### 3. 导出公开审阅包与只读研究复盘

阶段收尾时，一键导出面向导师、合作者或审稿人的公开审阅包（默认过滤 `public` 可见性、物理排除 `notes/`、暂存区全量核验全部 24 个文件的 SHA-256 与 `ev://` 链接后原子发布）：

```bash
lab --root ./tmp-strawberry-demo/研究审阅包 export --out ./tmp-strawberry-demo/正式审阅包导出 --mode formal --visibility public
```

如需以可视化方式复盘整条研究路线、按任务查看运行与异常分布，可启动严格只读的本地复盘工作台：

```bash
lab --root ./tmp-strawberry-demo/研究审阅包 review-ui --open
```

![研究复盘工作台示意图，按任务展示独立运行、工件校验与异常情况](images/review-tasks-zh.png)

*注：上图为研究复盘界面示意截图（合成数据），用于展示任务分组、工件校验与中断统计的只读视图。*

---

## 延伸阅读

- [示例项目说明与源码](../examples/research-walkthrough/README_ZH.md)：查看合成 CSV 数据、确定性分类器与 `run_walkthrough.py`
- [设计理念与演进脉络](DESIGN_PHILOSOPHY_ZH.md)：了解为何从纯 Markdown 雏形演进到确定性账本引擎
- [工程验证与离线性能基准](BENCHMARKS_ZH.md)：公开复现脚本、九场景对照数据与研究证据边界
- [术语双语对照表](GLOSSARY.md) · [0.8.0 分页查询与批次读回](READBACK.md) · [运行时一致性检查](RUNTIME_AUDIT_ZH.md)
