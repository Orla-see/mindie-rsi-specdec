# RSI 使用指南:安装与 Agent 交互(v2)

> 面向使用者。安装什么、怎么装、怎么用自然语言让 Agent 帮你跑寻优、需要提供什么信息。

## 1. 安装

### 1.1 环境要求

| 项 | 要求 |
|---|---|
| Python | ≥ 3.11(容器内 3.12 最佳) |
| 真机腿 | 昇腾 NPU 容器(CANN 9.x + vllm-ascend 源码版 vllm 0.33+) |
| 模型 | 主模型 + 草稿模型权重路径(如 `/mnt/share/weight/Qwen3.8-27B*`) |
| 网络 | 访问 GitHub 需代理 + CA 链(`git -c http.sslCAInfo=<chain.pem>`) |

### 1.2 安装步骤(容器内执行)

```bash
# ① 核心包 + 底座依赖(进程监督/证据账本来自 harness)
git clone https://github.com/Orla-see/mindie-rsi-specdec.git
git clone https://github.com/mindie-agent/harness.git
export PYTHONPATH=$PWD/harness:$PWD/mindie-rsi-specdec

# ② 自检(50 例应全绿)
cd mindie-rsi-specdec && python3 -m pytest -q tests/

# ③ 仿真后端(二选一或都要)
git clone https://github.com/mindie-agent/sim.git            # 推荐:昇腾已标定,Qwen3.8 原生
# llm-hardware-simulator:向仓库所有者申请 GitCode 权限后 clone(投机建模独有)

# ④ 作业目录(复制现成模板即可)
cp -r /home/l00899187/rsi-smoke ~/rsi-work   # 含 plan 模板/绑定/包装器
```

## 2. 与 Agent 交互(核心用法)

你不需要写命令——用自然语言把**四要素**告诉 Agent,它会生成 plan、跑仿真、上真机、给报告。

### 2.1 你要提供的信息(四要素)

| 要素 | 说明 | 示例 |
|---|---|---|
| **优化对象** | 哪个服务脚本 | `/mnt/share/l00899187/start_scripts/serve_qwen38_dflash_tp2_20261208.sh` |
| **优化目标** | 什么算好 | 最大化吞吐 / TPOT 低于 X ms 且吞吐尽量高 |
| **搜索范围** | 哪些参数、什么取值 | 投机长度 1-8、并发 {100,200,300}、TP {2,4} |
| **资源与判优** | 用哪些卡、怎么压测 | 后 8 卡(8,10);vllm bench,输入 512 输出 128,48 请求 |

### 2.2 提示词模板

**布置寻优任务(一句话版)**:

> 帮我对 `/mnt/.../serve_qwen38_dflash.sh` 做参数寻优:目标是最大化吞吐。候选空间:投机长度 1-8、并发 {100,200,300}、batched {16384,32000,65536}。用 devices 8,10(TP2),压测口径输入 512/输出 128/48 请求。先仿真排序,Top-3 上真机,每个 warmup+5 次重复,给我对照报告。

**Agent 会反问的(有缺就补)**:

- task_id 叫什么?(默认按模型+日期生成)
- 基线是什么?(默认脚本当前参数)
- 要不要晋升门禁?(默认开:正确性+配对性能,不过不写 active-best)

**中途交互**:

| 意图 | 提示词 |
|---|---|
| 看进度 | "寻优跑到哪了?" |
| 看榜单 | "给我仿真 Top-5 和真机结果对照" |
| 扩/改候选 | "把 GMU {0.85,0.9,0.95} 加进搜索,重新排" |
| 只跑仿真不上真机 | "只做仿真排序,真机先不动" |
| 换仿真后端 | "仿真切到 mindie-sim(Qwen3.8 原生)" |
| 出报告 | "生成这次寻优的报告放 docs 目录" |

### 2.3 交互背后 Agent 会做的事(供理解,不用你操作)

1. 把四要素写成 `plan.json`(候选空间、目标、绑定)+ `bindings.json`(命令绑定、环境)
2. `rsi_plan questions` 校验契约 → `rsi_autotune --once` 跑仿真轮 → `--once` 断点续跑测量轮
3. 异常时按 fail-closed 语义显式和解(留审计),不会静默重试污染账本
4. 汇总 action-receipts 出对照报告(仿真排名 vs 真机实测)

## 3. 两种运行方式

### 方式 A:让 Agent 全程代跑(推荐)

按 2.2 的模板说一句话即可。适合:不想碰命令行、要可审计过程。

### 方式 B:自己敲命令(脚本直跑)

```bash
cd ~/rsi-work
# 仿真轮(全候选排序,选 Top-K)
python3 <specdec>/mindie_rsi_specdec/rsi_autotune.py plan.json --state-dir rsi-run/state --once
# 测量轮(Top-K 真机,断点续跑)
python3 <specdec>/mindie_rsi_specdec/rsi_autotune.py plan.json --state-dir rsi-run/state --once
# 报告
python3 extract_tps.py && python3 make_report.py
```

轻量版(不走状态机,快速看趋势):`run_sim_wave.py`(纯仿真排序)/ `run_npu_wave.py`(批量真机压测)。

## 4. 常用旋钮(plan.json)

| 字段 | 作用 | 默认 |
|---|---|---|
| `payload.candidates[].config` | 候选空间(显式数组) | 未给时趋势自适应搜 spec 长度 |
| `payload.simulation_top_k` | 真机测量名额 | 1 |
| `payload.workload_manifest` | warmup_runs / repeats | 1 / 2 |
| `payload.min_paired_runs` | 晋升门禁最低配对数 | 5 |
| `devices` | 真机卡号 | — |
| `bindings` → `env` | 仿真器路径 / no_proxy / 卡号注入 | — |

可搜参数 = 仿真器可仿且服务脚本可改的启动参数:`num_speculative_tokens`、`tp_size`、`batch_size`、`max_model_len`、`max_num_batched_tokens`、`gpu_memory_utilization`。芯片/拓扑/模型属于实验固定条件,不进搜索。

## 5. 结果在哪看

| 产物 | 位置 |
|---|---|
| 最终成绩单(吞吐/TPOT/TTFT/接受率) | `rsi-run/runs/action-receipts/*performance*.json` |
| 候选榜单与状态 | `rsi-run/state/autotune-queue.json` |
| 轮次/审计日志 | `rsi-run/state/autotune-state.json`(reconcile_log) |
| 对照报告 | `smoke_report.md`(make_report.py 生成) |

> 注:仿真排序使用解析式模型,趋势与拐点可信,绝对值以真机测量为准——这正是"仿真筛、真机审"的分工。
