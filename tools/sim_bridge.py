#!/usr/bin/env python3
"""RSI 仿真桥接:候选参数(stdin JSON)→ 仿真器 argv → 归一化 receipt(stdout JSON)。

用法(plan 的 runtime bindings):
  "simulation_cmd": ["python", "/path/to/mindie-rsi-specdec/tools/sim_bridge.py"]

stdin 约定(autotune / 手动):
  {"candidate": {"model_config": "...", "chip_config": "...", "topology_config": "...",
                 "phase": "decode", "tp_size": 2, "batch_size": 200,
                 "num_speculative_tokens": 5, "mtp_ratio": 0.56, ...}}

后端切换(环境变量,不用改代码):
  SIM_PYTHON   解释器(默认 sys.executable)
  SIMULATE     仿真器入口(默认 "simulate.py",可指 llm-hardware-simulator 的 simulate.py
               或 org mindie-sim 的 CLI;argv 透传同名候选键)

候选键 → 仿真器参数映射:并行/批量/长度类旋钮与 mtp_* 直接透传 --<key>;
model_config / chip_config / topology_config / phase 同样透传。输出目录由本脚本
创建,结束后从目录读取 predict_dict.json / memory_dict.json 归一化(无这两个文件
时吃 stdout JSON),指标别名见 mindie_rsi_specdec.rsi_simulation.METRIC_ALIASES。

批量/整波优化:org mindie-sim 的 sweep 一次调用可扫完候选空间——把 SIMULATE 指到
`python -m mindie_sim sweep …` 即可,本桥接对 stdout JSON 的归一化逻辑不变。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_PASSTHROUGH = frozenset({
    "model_config", "chip_config", "topology_config", "phase", "mtp_mode",
    "num_ranks", "tp_size", "ep_size", "pp_size", "dp_size", "batch_size",
    "seq_len", "cache_len", "output_length", "mtp_model_depth", "mtp_draft_tokens",
    "mtp_ratio", "analysis_only",
})


def _specdec_knobs(candidate: dict) -> list[str]:
    """投机解码候选键 → simulate.py 的 MTP 参数组合。

    num_speculative_tokens=k 映射为 analytical MTP + mtp_draft_tokens=k;
    Ascend 联合 EP 要求 ep_size == tp_size * dp_size,未显式给时自动联动。
    """
    argv: list[str] = []
    k = candidate.get("num_speculative_tokens")
    if isinstance(k, int) and k > 0:
        argv += ["--mtp_mode", "analytical", "--mtp_draft_tokens", str(k),
                 "--mtp_model_depth", str(candidate.get("mtp_model_depth", 1))]
        if "mtp_ratio" not in candidate:
            argv += ["--mtp_ratio", str(candidate.get("acceptance_rate", 0.5))]
    tp = candidate.get("tp_size", 1)
    dp = candidate.get("dp_size", 1)
    if "ep_size" not in candidate and tp * dp > 1:
        argv += ["--ep_size", str(tp * dp)]
    if "num_ranks" not in candidate:
        argv += ["--num_ranks", str(tp * dp)]
    return argv


def build_argv(candidate: dict, output_dir: str) -> list[str]:
    argv = [os.environ.get("SIM_PYTHON", sys.executable),
            os.environ.get("SIMULATE", "simulate.py"),
            "--output_path", output_dir]
    for key in _PASSTHROUGH:
        if key in candidate:
            argv += [f"--{key}", str(candidate[key])]
    return argv + _specdec_knobs(candidate)


def main() -> int:
    payload = json.loads(sys.stdin.read() or "{}")
    sim_cfg = payload.get("simulation") if isinstance(payload.get("simulation"), dict) else {}
    cand = payload.get("candidate") or {}
    if isinstance(cand.get("config"), dict):
        cand = {**cand["config"], **{k: v for k, v in cand.items() if k not in ("config", "status", "method")}}
    candidate = {**sim_cfg, **cand}
    for key, env in (("model_config", "SIM_MODEL_CONFIG"), ("chip_config", "SIM_CHIP"),
                     ("topology_config", "SIM_TOPO")):
        candidate.setdefault(key, os.environ.get(env, ""))
    if not isinstance(candidate, dict) or not candidate:
        json.dump({"status": "failed", "reason": "no_candidate"}, sys.stdout)
        return 1

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from mindie_rsi_specdec.rsi_simulation import normalize

    with tempfile.TemporaryDirectory(prefix="rsi-sim-") as out_dir:
        simulator = Path(os.environ.get("SIMULATE", "simulate.py")).resolve()
        try:
            proc = subprocess.run(
                build_argv(candidate, out_dir),
                capture_output=True, text=True,
                timeout=float(os.environ.get("SIM_TIMEOUT_S", "600")),
                cwd=str(simulator.parent),  # 配置名(如 950_dt)按仓库相对路径解析
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            json.dump({"status": "pending", "reason": f"simulator_infra:{type(exc).__name__}"},
                      sys.stdout)
            return 0  # 仿真器故障:候选保持 pending,不淘汰(#13 契约)
        stdout_json = {}
        try:
            stdout_json = json.loads(proc.stdout)
        except ValueError:
            pass
        receipt = normalize(stdout_json if isinstance(stdout_json, dict) else {},
                            {"simulation_output_dir": out_dir, **payload})
        if not receipt.get("metrics"):
            receipt["simulator_stderr_tail"] = proc.stderr.strip()[-400:]
    json.dump(receipt, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
