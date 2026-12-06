# SillyTavern 接入 DeepSeek V4.1 消融微调版：120K 长篇设定集单轮仅 3 分钱实测

> 📖 **完整中文原文与保姆级教程**：本文为仓库精简实测摘要。完整SillyTavern 配置截图步骤、采样调优参数与排错 FAQ 见 [OriginTensor 指南](https://origintensor.com/guides/sillytavern-deepseek-v4-1-uncensored-guide) ｜ [实时价格](https://origintensor.com/pricing)。

## 一、120K 超长上下文实测日志（`deepseek-v4.1-flash-abliterated-fast`）

> 模型实时费率（2026-12-04）：输入 **¥1.20/1M** · 缓存读 **¥0.25/1M** · 输出 **¥4.50/1M**，权重级原生去对齐，无需冗长前置提示词预设。

| 对话轮次 | 输入 / 输出 Tokens | 缓存命中 Tokens（命中率） | 首字延迟 (TTFT) | 总耗时 | 生成速度 | 单轮实扣 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 第 1 轮（冷启动） | 113,988 / 262 | 0（冷建缓存） | 3.4s | 5.0s | 52 t/s | ¥0.138 |
| 第 2 轮（命中缓存） | 115,417 / 256 | 114,176（**98.9%**） | 1.8s | 3.0s | 85 t/s | **¥0.031** |
| 第 3 轮（命中缓存） | 117,208 / 934 | 115,584（**98.6%**） | **1.1s** | 6.0s | **156 t/s** | **¥0.035** |
| 第 4 轮（命中缓存） | 118,907 / 225 | 118,016（**99.2%**） | **1.2s** | **2.0s** | 113 t/s | **¥0.032** |

## 二、SillyTavern 30 秒配置速查

- **API 类型**：`Chat Completion` → `Custom (OpenAI-compatible)`
- **Custom Endpoint (Base URL)**：`https://api.origintensor.com/v1`
- **Model ID**：`deepseek-v4.1-flash-abliterated-fast`（同账号可一键切换 `GLM-5.3-Flash-Uncensored` 或 `GLM-5.3-Uncensored`）
- **关键调优**：删掉旧的数千字冗长前置预设块、避免在 System Prompt 顶部插入动态时间戳以锁定 99% 缓存命中；推荐 `Temperature 0.85–1.0`、`Top P 0.90–0.95`、`Max Response Tokens 2048–4096`。

完整保姆级配置步骤与隐私/报错排查见官网原文：[SillyTavern 接入 DeepSeek V4.1 消融微调版教程](https://origintensor.com/guides/sillytavern-deepseek-v4-1-uncensored-guide)。
