# mindie-rsi-specdec

投机解码(speculative decoding)RSI 调优工作流 —— MindIE Agent 的外部组件包(独立发行、独立版本、独立回滚)。

从 `mindie-agent/harness` 的 PR #12(speculative-decoding tuning)与 PR #13(analytical simulator prefilter)分支抽取成独立仓库:公共底座(RSI 账本/循环状态机、受管进程监督 `run_owned`)留在 harness 并以依赖方式复用,零跨仓复制。

## 组件契约

经 harness 的 `STANDARD_COMPONENT_COMMANDS` 注册分发(与 `sim → ("mindie-sim", "mindie_sim.cli")` 同一模式):

| 组件 | 模块 | 说明 |
|---|---|---|
| `rsi_plan` | `mindie_rsi_specdec.rsi_plan` | 校验/渲染自然语言 RSI 计划 |
| `rsi_autotune` | `mindie_rsi_specdec.rsi_autotune` | 有界候选波次调优循环 |

- 全部 argv-only CLI,输出为 stdout JSON 与标准 artifacts(`predict_dict.json` / `memory_dict.json`)
- 证据分级:解析仿真(如 llm-hardware-simulator)仅用于候选排序预过滤;晋升只认真实测量的 correctness + 配对性能门禁
- 仿真器故障时候选保持 pending,不因基础设施故障淘汰候选
- DFlash2 草稿权重别名归一化为 vLLM Ascend 运行时方法 `dflash`

## 依赖

- Python ≥ 3.11
- `mindie-harness >= 0.1.9`(`mindie_harness.process.run_owned`、`mindie_harness.rsi.experiment_ledger`)

## 开发

```bash
python -m pip install -e ".[test]"
python -m pytest -q
```

模块纪律沿用 harness 门禁:纯标准库(依赖中的 mindie-harness 除外)、单模块 < 800 行、前 30 行带 `[Role]/[Invariants]/[Timeouts & Locks]/[Side-Effect Policy]` 契约头、状态写入原子 fail-closed。

## 版本

- `v0.1.0`:抽取自 harness 分支 `feat/natural-language-rsi`(commits 389d9e3 / 22916d4 / 3aedfe4)与 `feat/rsi-simulator`(d38d649)

## 相关

- 宿主接线:mindie-agent/mindie-agent-codex PR #129(skill 契约 `rsi_plan` / `rsi_autotune`)
- harness 侧注册:见本仓库 `wiring/harness-registration.patch`
