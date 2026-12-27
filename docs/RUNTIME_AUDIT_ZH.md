# 运行时一致性检查

适用于包含 `lab lint --manifest` 的源码版本。运行程序需要显式接入。CLI 不启动训练、不执行清单中的命令、不读取任意环境变量，也不批准或拒绝入账。

## 一次最小接入

在档案的 `evidence/runs/trial-01/` 中准备 `run_manifest.json`。用真实计划、数据与协议标识替换示例。基准来自运行前的约定，避免在运行后用观测值回填。

```json
{
  "batch_id": "trial-01",
  "plan_id": "pilot",
  "dataset_ref": "data-v1",
  "protocol_ref": "protocol-v1",
  "execution_status": "running",
  "verification_status": "pending_verify",
  "summary": {
    "parameters": {"seed": 42, "batch_size": 32},
    "expected_environment": {"python": "3.12.7", "package:numpy": "2.1.0"}
  },
  "artifacts": [{"path": "observation.json", "evidence_id": "trial-01-runtime"}]
}
```

### 快速接入

在使用最终配置的位置调用一次。传入实际加载的数据和协议标识，缺失时传 None，不从申报值推断。

```python
from research_ledger.runtime_audit import save_observation

save_observation(run_dir, args, dataset_ref=loaded_data, protocol_ref=active_protocol)
```

args 可以是 argparse.Namespace（仅选取清单 parameters 已声明的字段，额外字段不检查）或显式筛选过的字典（包含额外字段）。自动采集 expected_environment 中 package: 指定的包版本。可选 stages=[("env", env_args), ("cli", cli_args)]。输出固定为 observation.json，文件已存在时拒绝覆盖，不修改清单、不自动登记。仍需在 artifacts 声明要登记的观测文件。

用 `lab --root . --expect-project <UUID> lint --run-dir evidence/runs/trial-01` 读取这一对文件，未找到观测文件时报告未知。

### 自定义文件和采集阶段

在真正使用配置的进程里调用下列函数。传入解析器每个阶段的完整参数副本、执行器最终使用的参数和实际加载的数据及协议标识。各阶段的顺序由项目定义。可省略阶段，此时只比较最终差异。

```python
import json
from pathlib import Path
from research_ledger.runtime_audit import observe_run

def capture(run_dir, after_env, after_cli, effective, loaded_data, active_protocol):
    root = Path(run_dir)
    manifest = json.loads((root / "run_manifest.json").read_text("utf8"))
    observation = observe_run(
        manifest, parameters=effective,
        dataset_ref=loaded_data, protocol_ref=active_protocol,
        stages=[("environment", after_env), ("cli", after_cli)],
        packages=["numpy"],
    )
    with (root / "observation.json").open("x", encoding="utf8") as output:
        json.dump(observation, output, ensure_ascii=False, allow_nan=False)
```

用独立批次保存每次重试。只传公开、可比较、可序列化的参数。参数值以摘要记录，字段名、阶段名和环境版本可见。摘要不能保护容易猜测的秘密。不要传凭据、路径或个人信息。运行结束后据实填写运行状态，再按原流程登记。保留观测原文件，已登记后即使只改缩进也会改变指纹。

## 在档案根目录检查

沿用已核实的档案 UUID。检查前后均无需把本机身份或外部服务令牌写入清单。

```powershell
lab --root . --expect-project <UUID> lint --manifest evidence/runs/trial-01/run_manifest.json --observed evidence/runs/trial-01/observation.json
```

- 退出码 0 表示已查项匹配，1 表示读取或输入错误，2 表示有不一致，3 表示信息不足。命令行用法错误也可能返回 2，自动化应读取 JSON 报告。未登记工件会使检查不完整。按授权执行 reconcile 后可对同一清单再查。
- `checks` 分开记录计划与申报、申报与观测、环境以及证据检查。顶层参数逐键比较，嵌套值作为整体。额外、缺失或空值需复核。`overrides` 记录所给阶段间变化，恢复原值仍保留轨迹。模型可先调查任一异常。
- 环境仅比较明确声明的 python、implementation、os、arch 和 package:分发名。版本取运行解释器及其安装元数据。缺少包信息记未知。对账机的 `capture_stage=reconcile` 不代替运行观测。未采集 GPU、驱动、实际导入路径或机器状态。
- 检查清单 summary.evidence_uris 和已登记批次的证据。可见托管工件会重新计算 SHA-256。只在证据登记摘要明确提供带时区的 expires_at 时判断时间过期。未固定的旧版本提示不一致，固定旧版保留新版提示。不可见、仅存在于其他主机或无法核实的内容记未知。检查的是库内副本，只有显式传入的清单和观测文件另与登记指纹比对。
- 运行观测由调用方提供，不能证明程序诚实使用了这些值，也不能发现采集后未上报的修改。对账和 lint 均不构成人工核验、正式引用或发布许可。
