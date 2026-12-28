# 草莓叶片病害识别完整科研实践示例（合成教学基准）

> **数据与角色模拟声明**：
> 1. 本目录中的所有样本特征 CSV（`sample_data/`）与分类评估脚本（`experiments/evaluate_classifier.py`）均为**合成教学基准数据**，仅用于在不依赖 GPU、深度学习框架与付费模型 API 的前提下，完整复现 Research Ledger `0.8.0` 的科研治理机制，不代表真实农学或植物病理学实证研究结果。
> 2. 为便于单命令确定性复现，`run_walkthrough.py` 在脚本内部**以程序化方式模拟了 `verifier`（独立核验）与 `human_approver`（人工审批）角色**；在真实科研项目中，上述核验与裁决必须由人类研究者通过独立人工通道（`lab review --gui`、`lab review` 或 Git PR）完成，不能由自动化脚本替代。
>
> [English README](README.md) · [设计理念与演进](../../docs/DESIGN_PHILOSOPHY_ZH.md) · [术语双语对照表](../../docs/GLOSSARY.md)

---

## 一、本示例复现了哪些科研治理环节？

运行 `run_walkthrough.py` 后，程序将在本地自动生成一个完整的科研版研究档案（`00–08` 文档、`TIMELINE.md`、SQLite 台账、`evidence/` 原始证据与导出的正式审阅包），完整串起六类真实科研中高频出现的场景：

1. **正式立项与基线冻结**：初始化 `academic-research` 档案，经由门控提案与人工核准冻结数据集 `strawberry-v1`（$N=80$，含 16 个低对比度模糊样本）、协议 `proto-cls-v1` 与正式方案 `plan-leaf-cls-v1`（预登记复盘门槛 `macro_f1 >= 0.85`）。
2. **基线运行与定向对账读回**：运行欧氏质心基线（`batch-baseline-centroid`），通过 `reconcile --readback` 机制自动计算清单与产物 SHA-256 并登记未核准结论（`macro_f1 = 0.9004`）。
3. **低于门槛的消融实验（中性记录）**：运行移除 `white_patch_index` 与 `edge_necrosis` 两项病斑指标、仅保留四项特征（`green_ratio`、`lesion_area_pct`、`brown_spot_index`、`blur_score`）的无权重 L1 消融模型 `l1_unweighted`（`batch-ablation-l1`，`macro_f1 = 0.7869 < 0.85`），系统自动在 `06-失败实验负面结果及原因.md` 中生成中性的 `below_threshold_pending_review` 待复盘记录，而不是武断宣布方法无效。
4. **技术故障留痕**：运行触发模拟显存不足的 `batch-weighted-oom`（`execution_status = failed_tech`），在 `05` 与 `06` 中完整保留故障日志与归因，绝不删档。
5. **数据清洗偏离与跨会话拦截**：在剔除 16 个模糊样本的清洗子集 `strawberry-v2`（$N=64$）上运行加权分类器（`batch-weighted-v2-drift`），`macro_f1` 表面升至 `0.9688`（看似较基线提高 `6.84` 个百分点）。系统自动记录 `drift_flags`（`dataset_ref_mismatch`），并在跨会话交接复盘中将 `v1` 与 `v2` 的直接比较标记为 `ranking_allowed = false`，同时硬性拦截 Agent 自批以及将偏离批次直接晋升为无限制 `citable` 的操作。
6. **匹配补跑、运行时核查与分级裁决导出**：在冻结全集 `strawberry-v1` 上补跑匹配对照（`batch-weighted-v1-matched`，真实 `macro_f1 = 0.9256`，模糊子集准确率由 `0.6250` 升至 `0.7500`），配合 `save_observation` 与离线一致性核查 `lint_files` 验证参数与数据集一致；最终经（脚本模拟的）人工裁决形成 `citable`（`v1` 基线与匹配对照）、`citable_restricted`（`v2` 清洗集附强制边界说明）与 `unapproved`（未达标消融）三层清晰边界，并原子导出公开正式审阅包。

### 为什么账本必须拦截 `v1` 与 `v2` 的直接比较？

若将原始基线 `centroid` 也放到清洗子集 `strawberry-v2`（$N=64$）上独立复算，结果如下：

| 分类器 | 冻结全集 `strawberry-v1`（$N=80$） | 清洗子集 `strawberry-v2`（$N=64$） |
| --- | ---: | ---: |
| 原始欧氏质心基线（`centroid`） | `0.9004` | **`0.9688`** |
| 模糊感知加权原型（`weighted_diagnostic`） | `0.9256` | **`0.9688`** |
| 同集真实增益（$\Delta \text{macro-F1}$） | **`+2.52` 个百分点** | **`0.00` 个百分点** |

该对照直接表明：**仅剔除 16 个模糊样本就足以让原始基线拿到与加权模型完全相同的表面高分（`0.9688`）**。若在跨会话交接中误将 `v2` 的 `0.9688` 与 `v1` 的 `0.9004` 直接相减，便会把数据清洗效应错算成 `+6.84` 个百分点的算法提升；账本的 `drift_flags`、不可比判定与 `citable_restricted` 边界门控正是用于拦截这类认识论偏差。

---

## 二、目录结构

```text
examples/research-walkthrough/
├── README_ZH.md                       # 本说明文档
├── README.md                          # 英文说明文档
├── sample_data/
│   ├── strawberry_v1_holdout.csv      # 冻结全集 strawberry-v1（N=80，含 16 个模糊样本）
│   └── strawberry_v2_cleaned.csv      # 清洗子集 strawberry-v2（N=64，剔除模糊样本）
├── experiments/
│   └── evaluate_classifier.py         # 纯 Python 标准库确定性分类评估程序
└── run_walkthrough.py                 # 一键复现全流程脚本
```

---

## 三、快速运行（无需 GPU、无需 API Key）

在仓库根目录执行（需 Python 3.11+）：

```bash
python examples/research-walkthrough/run_walkthrough.py --lang zh --out ./tmp-strawberry-demo
```

如需生成英文研究档案：

```bash
python examples/research-walkthrough/run_walkthrough.py --lang en --out ./tmp-strawberry-demo-en
```

运行完成后，可直接在输出目录中核验以下产物：
- `tmp-strawberry-demo/walkthrough_summary.json`：各批次实测指标、偏离标记、防线拦截结果与导出摘要；
- `tmp-strawberry-demo/研究审阅包/08-当前研究进度.md`：自动生成的现行进度入口与正式可引用/受限可引用分层表；
- `tmp-strawberry-demo/研究审阅包/06-失败实验负面结果及原因.md`：技术失败记录与中性门槛复盘记录；
- `tmp-strawberry-demo/正式审阅包导出/`：经 SHA-256 与 `ev://` 全量核验后原子发布的公开审阅包。

如需在本机浏览器中以只读复盘工作台查看生成的研究档案，可执行：

```bash
lab --root ./tmp-strawberry-demo/研究审阅包 review-ui --open
```
