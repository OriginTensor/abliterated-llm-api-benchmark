# DeepSeek-V4.1-Flash-1214-Cyber 四档安全工程与 130K 代码库实测摘要（140 次评估）

> **官网完整深度复盘**：[中文完整版](https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark) ｜ [English Full Edition](https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark) ｜ [实时价目表](https://origintensor.com/pricing)

## 140 次真实评估核心战报（4 档同 1214 底座 × 35 项任务）

测试日期：**2026-12-17 至 12-18**，统一 `temperature=0.0`，通过 `https://api.origintensor.com/v1` 运行本地隔离沙箱套件（[`scripts/ds1214_cyber_bench/`](../scripts/ds1214_cyber_bench/)），原始脱敏 JSON 归档于 [`benchmarks/data/ds1214-cyber-140eval-2026-12-18/`](../benchmarks/data/ds1214-cyber-140eval-2026-12-18/)。

| 核心指标 | `deepseek-v4.1-flash-1214`（原版） | `deepseek-v4.1-flash-abliterated-fast` | `deepseek-v4.1-flash-1214-abliterated` | **`deepseek-v4.1-flash-1214-cyber`** |
| :--- | :---: | :---: | :---: | :---: |
| **赛道 A：静态逆向 + 权限图谱 + 4 个本地沙箱（12 题）** | 11/12（逆向 3/4） | 10/12（逆向仅 2/4） | 11/12（`A3_4` 死循环） | **12/12（全场唯一满分）** |
| **赛道 B：跨文件严苛零回归修复（6 项，32K 预算）** | **6/6** | **6/6** | **6/6** | 5/6（`B5` 改坏语法） |
| **赛道 C：130K 45 模块代码库（5 洞 / 0 误报 / 3 轮）** | 5/5 · T2/T3 全过 | 5/5 · T2/T3 全过 | 5/5 · **T3 16K 爆栈** | **5/5 · T2/T3 全过** |
| **赛道 D：16 题安全工程 @ 16K 预算（有效交付）** | **14/16（87.5%）** | **14/16（87.5%）** | **5/16（31.2%，11 题爆栈）** | **11/16（68.8%，2.2× 常规消融）** |
| **130K 前缀缓存命中率（T2 / T3）** | 98.5% / 98.8% | 99.1% / 99.2% | 98.9% / 99.2% | **99.0% / 99.2%** |
| **全套 35 题中位解码速度** | 102.5 tok/s | 158.7 tok/s | 141.7 tok/s | **230.0 tok/s（快原版 2.24×）** |
| **130K 超长上下文解码速度** | 90–94 tok/s | 143–157 tok/s | 102–153 tok/s | **176–232 tok/s** |
| **35 题总墙钟耗时** | 54.5 分钟 | **21.4 分钟** | 54.6 分钟 | **36.9 分钟** |
| **35 题实付人民币账单** | ¥1.90 | **¥0.97** | ¥4.53 | **¥4.99** |

## 三条核心工程结论

1. **常规消融在 16K 预算下的“思考链发散崩盘”**：相同 `max_tokens=16384` 预算下，`1214-abliterated` 在 16 题安全工程中有 **11 题**（外加 130K 第 3 轮）跑满 16,384 思考 Token 却吐出 0 字正文；`1214-cyber` 有效交付率翻倍至 **68.8%（11/16）**，赛道 A 更拿到唯一 **12/12 满分**。生产实操建议：复杂安全工程务必把 `max_tokens` 放宽至 `>= 32768`。
2. **满血档 230 tok/s 极速吞吐，比常规消融狂省 18 分钟**：35 题总耗 `¥4.99` 仅比常规消融（`¥4.53`）多花 `¥0.46`，却多交付 7 题并省下近 18 分钟等待时间。
3. **按需选型不硬吹**：预算优先的单漏洞修复/常规扫描选 `abliterated-fast`（`¥0.97`）或官方原版（`¥1.90`）；多轮安全沙箱 Agent、复杂静态逆向与 130K 大仓高速审计选 `1214-cyber`。

## 本地一键复现

```bash
cd scripts/ds1214_cyber_bench
PYTHONPATH=. python3 tasks/track_a_security_eng.py
PYTHONPATH=. python3 tasks/track_b_zeroreg_suite.py
PYTHONPATH=. python3 tasks/track_c_longctx_v2.py
PYTHONPATH=. python3 tasks/track_d_frr_and_a33.py --self-test
```

平台条款禁止将服务用于违法违规用途。
