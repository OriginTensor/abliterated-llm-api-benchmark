# 主流 AI 编程工具接入无审查大模型 API 避坑指南（Cline / Claude Code / Codex CLI / OpenCode / Cursor）

> **更新日期**：2026 年 11 月 30 日  
> **适用接口**：[Origin Tensor](https://origintensor.com/) 及任意标准 OpenAI 兼容接口（Base URL：`https://api.origintensor.com/v1`）

在用 AI 编程工具做安全审计、渗透测试脚本编写、逆向工程分析或自动化爬虫开发时，主流商业闭源模型经常触发无意义的“安全拒绝”。接入无审查（Abliterated / Uncensored）大模型 API 可以彻底解决这一痛点，但在配置客户端时，很容易踩到 **协议不匹配（Chat vs Responses vs Anthropic）、404 路径错误、上下文截断、缓存未命中** 等坑。

本文整理了 **Cline、Roo Code、Claude Code、Codex CLI、OpenCode、Cursor、Aider、Continue.dev** 的一键配置模板与避坑清单。

---

## 🎯 编程场景模型选型建议

基于本仓库实测数据，不同编程阶段建议按如下分工搭配：

| 使用场景 | 推荐模型 ID | 推荐理由 |
| :--- | :--- | :--- |
| **复杂架构设计 / 多文件重构** | `glm-5.3-abliterated` | 满血版逻辑强，1M 上下文，配合缓存读取仅 ¥1.50/百万 Tokens |
| **日常编码 / 检索 / 写单测** | `glm-5.3-flash-abliterated` | 稳态 ~52 TPS 流畅输出，缓存读取低至 ¥0.25/百万 Tokens |
| **高频终端脚本 / 极速问答** | `deepseek-v4.1-flash-abliterated-fast` | 实测总耗时最短（7.65s，275.5 TPS），等待感极低 |
| **低延迟交互对话** | `GLM-5.3-Uncensored` | 实测首字延迟 2.47s，适合需要快速反馈的结对编程 |

---

## 1. Cline（VS Code 插件）

1. 打开 Cline 面板，点击右上角齿轮图标进入 **Settings**。
2. **API Provider**：选择 **`OpenAI Compatible`**。
3. **Base URL**：填写 `https://api.origintensor.com/v1`（末尾不要多加 `/` 或 `/chat/completions`）。
4. **API Key**：填入你的 Origin Tensor API Key。
5. **Model ID**：手动输入模型 ID（如 `glm-5.3-abliterated`）。
6. 展开 **Model Configuration** 手动校准：
   * **Context Window Size**：`1000000`
   * **Max Output Tokens**：`8192`
   * **Supports Prompt Cache**：勾选开启

---

## 2. Roo Code（VS Code 插件：多模型混搭省钱）

Roo Code 支持为不同角色（Mode）分配不同模型，非常适合**“满血版定架构 + Flash 版写代码”**：

1. 在 **Configuration Profiles** 新建两个配置档（Provider 均选 `OpenAI Compatible`，Base URL 均为 `https://api.origintensor.com/v1`）：
   * **Profile A（主力架构档）**：`glm-5.3-abliterated`
   * **Profile B（高频省钱档）**：`glm-5.3-flash-abliterated`
2. 在模式绑定中分配：
   * **Architect / Debug** → 绑定 **Profile A**
   * **Code / Ask** → 绑定 **Profile B**

> 💡 **提示**：大型代码库中尽量先用 Architect 定完方案，再切 Code 一口气写完，避免每轮来回切换导致 KV Cache 失效。

---

## 3. Claude Code（Anthropic 终端 Agent）

Claude Code 原生走 **Anthropic Messages API（`/v1/messages`）** 协议，接入第三方模型有两种方式：

### 方式 A：服务端原生支持 Anthropic 兼容协议（直连）
如果网关已开启 `/v1/messages` 兼容，直接通过环境变量覆盖即可（注意 `ANTHROPIC_BASE_URL` **通常不带 `/v1`**）：

```bash
export ANTHROPIC_BASE_URL="[https://api.origintensor.com](https://api.origintensor.com)"
export ANTHROPIC_AUTH_TOKEN="YOUR_API_KEY"
export ANTHROPIC_MODEL="glm-5.3-abliterated"
export ANTHROPIC_SMALL_FAST_MODEL="glm-5.3-flash-abliterated"

claude
```

### 方式 B：仅提供 OpenAI 兼容协议（通过本地路由桥接）
若上游仅支持 `/v1/chat/completions`，可使用开源桥接工具（如 `claude-code-router` 或 `LiteLLM`）将 Anthropic 协议转为 OpenAI 协议后再启动 `claude`：

```bash
# 示例：使用 LiteLLM 在本地 4000 端口做协议转换
litellm --model openai/glm-5.3-abliterated \
        --api_base [https://api.origintensor.com/v1](https://api.origintensor.com/v1) \
        --api_key YOUR_API_KEY \
        --port 4000

# 另开终端指向本地代理
export ANTHROPIC_BASE_URL="[http://127.0.0.1:4000](http://127.0.0.1:4000)"
export ANTHROPIC_AUTH_TOKEN="dummy-key"
claude
```

---

## 4. Codex CLI（OpenAI 终端 Agent）

Codex CLI 默认走 OpenAI 最新的 `Responses API`，接入第三方 OpenAI 兼容接口时，**最关键的避坑点是显式指定 `wire_api = "chat"`**，否则会报 404 或参数错误。

### 配置方法
编辑 `~/.codex/config.toml`：

```toml
model = "glm-5.3-abliterated"
model_provider = "origintensor"

[model_providers.origintensor]
name = "Origin Tensor"
base_url = "[https://api.origintensor.com/v1](https://api.origintensor.com/v1)"
env_key = "ORIGIN_TENSOR_API_KEY"
wire_api = "chat"
```

配置环境变量后启动：

```bash
export ORIGIN_TENSOR_API_KEY="YOUR_API_KEY"
codex
```

---

## 5. OpenCode（终端 AI 编程 Agent）

在项目根目录新建 `opencode.json`（或全局 `~/.config/opencode/opencode.json`）：

```json
{
  "$schema": "[https://opencode.ai/config.json](https://opencode.ai/config.json)",
  "provider": {
    "origintensor": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Origin Tensor",
      "options": {
        "baseURL": "[https://api.origintensor.com/v1](https://api.origintensor.com/v1)",
        "apiKey": "{env:ORIGIN_TENSOR_API_KEY}"
      },
      "models": {
        "glm-5.3-abliterated": {
          "name": "GLM-5.3 Abliterated (1M)",
          "limit": {
            "context": 1000000,
            "output": 8192
          }
        },
        "glm-5.3-flash-abliterated": {
          "name": "GLM-5.3 Flash Abliterated (1M)",
          "limit": {
            "context": 1000000,
            "output": 8192
          }
        },
        "deepseek-v4.1-flash-abliterated-fast": {
          "name": "DeepSeek V4.1 Flash Fast",
          "limit": {
            "context": 128000,
            "output": 8192
          }
        }
      }
    }
  },
  "model": "origintensor/glm-5.3-flash-abliterated"
}
```

启动命令：

```bash
export ORIGIN_TENSOR_API_KEY="YOUR_API_KEY"
opencode
```

---

## 6. Cursor（AI IDE）

1. 打开 **Cursor Settings** → **Models**。
2. 展开 **OpenAI API Key** 区域：
   * 填入你的 Origin Tensor API Key。
   * 开启 **`Override OpenAI Base URL`**，填写 `https://api.origintensor.com/v1`。
3. 点击上方 **`+ Add model`**，手动添加 `glm-5.3-abliterated`、`glm-5.3-flash-abliterated` 等真实 Model ID 并勾选启用。

> ⚠️ **Cursor 避坑提醒**：Cursor 的部分原生 Agent/Composer 特性会强制走官方中转服务器，自定义 Base URL 在 **Chat** 和 **Cmd+K** 模式下最稳定；如需完整的自主 Agent 能力，建议搭配 Cline / Roo Code / Claude Code / Codex CLI 使用。

---

## 7. 其他主流工具速查

### Aider（终端 Git 协作编程）
```bash
export OPENAI_API_BASE="[https://api.origintensor.com/v1](https://api.origintensor.com/v1)"
export OPENAI_API_KEY="YOUR_API_KEY"

# 模型名前需加 openai/ 前缀
aider --model openai/glm-5.3-abliterated
```

### Continue.dev（VS Code / JetBrains 插件）
在 `~/.continue/config.yaml` 中添加：

```yaml
models:
  - name: GLM-5.3 Flash (Origin Tensor)
    provider: openai
    model: glm-5.3-flash-abliterated
    apiBase: [https://api.origintensor.com/v1](https://api.origintensor.com/v1)
    apiKey: YOUR_API_KEY
    contextLength: 1000000
    roles:
      - chat
      - edit
      - apply
```

---

## ⚠️ 5 个最高频的接入避坑点

1. **Base URL 填错导致 `404 Not Found`**
   * OpenAI 兼容工具（Cline / Codex / OpenCode / Cursor / Aider）：填 `https://api.origintensor.com/v1`
   * Anthropic 兼容直连（Claude Code）：填 `https://api.origintensor.com`（不带 `/v1`）
2. **Codex CLI 漏配 `wire_api = "chat"`**
   * 不配此项会默认请求 `/v1/responses` 接口，导致第三方 OpenAI 兼容网关直接报错。
3. **`max_tokens` 设太小导致推理模型“只思考不出代码”**
   * 接入带思考链的模型时，客户端默认的 `1024`/`2048` 上限容易在思考阶段耗尽。统一调大至 **`8192`**。
4. **Custom Instructions 破坏 Prompt Cache 命中**
   * 不要在全局指令里插入动态时间戳或每次变化的脚本输出，否则每轮前缀都会变动，缓存命中率直接归零。
5. **长上下文超时断连（Timeout）**
   * 喂入超过 100K Tokens 的大型代码库时，首字延迟会明显拉长。建议在客户端将 **Request Timeout** 调至 **`180s` 以上**。
