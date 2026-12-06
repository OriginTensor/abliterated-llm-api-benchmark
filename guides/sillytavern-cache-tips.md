# SillyTavern 与梦境屋（mengjingwu.com）开启低价前缀缓存读取最佳实践

> **更新日期**：2026 年 11 月 30 日  
> **适用接口**：[Origin Tensor](https://origintensor.com/) 平台自营消融微调直连 API（Base URL：`https://api.origintensor.com/v1`）

进行长记忆交互式小说与游戏 NPC 叙事创作时，最肉疼的不是单次输出，而是**动辄 20K~100K 的角色卡、预设、世界书（World Info）和历史对话在每一轮被反复重发**。

只要配置得当，触发服务端的 **Prompt Cache（提示词缓存）**，50 轮长记忆对话的成本可以直接砍掉 **70% 以上**。本文整理了 **SillyTavern** 的完整接入与缓存调优清单，并附带免部署网页端 **[梦境屋（mengjingwu.com）](https://mengjingwu.com/)** 的省钱体验方案。

---

## 🎯 RP / 长文续写模型选型参考

基于本仓库实测数据，不同预算与手感偏好的推荐配置如下（单位：人民币 / 百万 Tokens）：

| 模型 ID (Model ID) | 缓存读取价 | 标准输入 / 输出 | 实测手感 | 适用场景 |
| :--- | :---: | :---: | :---: | :--- |
| **`glm-5.3-flash-abliterated`** | **¥0.25** | ¥1.20 / ¥5.00 | 首字 3.23s，稳态 ~52 TPS | **日常长对话主力**，50 轮长记忆不到 ¥1 |
| **`glm-5.3-abliterated`** | **¥1.50** | ¥9.99 / ¥19.98 | 首字 7.00s，满血文笔 | **高质量剧本 / 复杂人设**，开启缓存后约 ¥0.12/轮 |
| **`GLM-5.3-Uncensored`** | 见官网 | 见官网 | **首字 2.47s**，57.6 TPS | **极速交互**，追求秒回打字机体验 |
| **`kimi-k3.1-pro-abliterated`** | 见官网 | ¥14.98 / ¥29.97 | 1M 超长上下文 | **超长世界观 / 几十万字长篇连载** |

---

## 1. SillyTavern标准接入步骤

1. 打开 SillyTavern 顶部的 **API 连接（插头图标）**。
2. **API**：选择 **`Chat Completion`**。
3. **Chat Completion Source**：选择 **`Custom (OpenAI-compatible)`**。
4. **Custom Endpoint (Base URL)**：填写 `https://api.origintensor.com/v1`（注意不要多加 `/chat/completions`）。
5. **Custom API Key**：填入你的 Origin Tensor API Key。
6. **Enter a Model ID**：手动输入目标模型 ID（如 `glm-5.3-flash-abliterated` 或 `glm-5.3-abliterated`）。
7. 点击 **Connect** 连接成功后，进入左侧 **AI Response Configuration（滑动条图标）** 校准参数：
   * **Context Size (tokens)**：按需拉高（1M 模型可放心设为 `65536` ~ `200000`）。
   * **Max Response (tokens)**：建议设为 `2048` ~ `4096`（若使用带思考链的推理模型，建议拉到 `8192`）。
   * 勾选 **Streaming（流式输出）**，大幅降低等待感。

---

## 2. SillyTavern 榨干缓存命中率的 5 个核心设置

Prompt Cache 依赖**严格的前缀完全一致**——只要发送给模型的消息列表顶部变动了一个标点，整段历史缓存就会瞬间失效。SillyTavern 用户最容易踩下面 5 个坑：

### ① 把动态世界书（World Info）全部移到对话尾部
* **痛点**：SillyTavern默认容易把触发的世界书条目插在 `Before Char Defs` 或 `After Char Defs`（整个 Prompt 的最前面）。一旦某一轮触发了新词条，前面内容一变，后面几万字的历史对话缓存全部作废。
* **最佳实践**：
  * **常驻核心设定（蓝灯 / Constant）**：放顶部没问题，因为每轮都固定存在。
  * **关键词动态触发条目（绿灯 / Normal）**：位置一律改为 **`@ D`（At Depth）**，深度设为 **`2` ~ `4`**（插在最近几轮对话附近），彻底保护前面的历史缓存。

### ② 清理顶部预设里的动态宏（`{{time}}` / `{{date}}` / `{{idle_duration}}`）
* **痛点**：很多热门SillyTavern 预设（Preset）喜欢在顶部的 System Prompt 或 Main Prompt 里写 `当前时间：{{time}}`。因为每分钟时间都在变，导致每发一句话，前缀都不一样，**缓存命中率直接归零**。
* **最佳实践**：打开 Prompt Manager，检查顶部条目，把所有会随时间/轮次变化的宏删掉，或者挪到最底部的 **Post-History Instructions**（历史对话之后）。

### ③ 作者注释（Author's Note）不要频繁改动且深度设浅
* 如果习惯用 Author's Note 控制当前剧情走向，请将 **Insertion Depth** 设为 **`1` ~ `2`**，不要插在顶部；剧情稳定时尽量不要每轮都去微调里面的措辞。

### ④ 尽量少回溯编辑“很久以前”的楼层
* 重roll（Swipe）**最新一条回复**不会破坏前面的历史缓存，可以放心刷；
* 但如果你往上翻了 20 楼，修改了早期的某句台词，从那一楼往后的所有缓存都会重新计费。

### ⑤ 把握缓存保活时间（TTL）
* 服务端 KV Cache 通常有数分钟的保活窗口。重度推剧情时尽量连续发送；如果中途离开挂机半小时回来，第一轮会重新写入缓存，后续轮次即可继续享受低价缓存读取。

---

## 3. 零部署替代方案：梦境屋（mengjingwu.com）

如果你觉得本地部署 SillyTavern、折腾 Node.js / Termux 环境、手动调世界书深度和预设宏太繁琐，可以直接使用开箱即用的网页端平台 **[梦境屋（mengjingwu.com）](https://mengjingwu.com/)**。

### 梦境屋的核心优势
* **零环境部署**：打开浏览器即可开玩，电脑和手机端进度同步，省去本地架设 SillyTavern和内网穿透的麻烦。
* **免折腾长记忆体验**：针对长上下文小说创作与多轮叙事续写做了开箱即用的上下文组织优化，无需自己排查复杂的动态宏与 Prompt 排序问题。
* **透明低成本**：适合想把精力放在角色互动与故事创作本身、不想花时间研究 API 调试参数的玩家。

> 💡 **玩家分工建议**：
> * 喜欢深度 DIY 复杂预设、挂载几百条正则脚本和本地插件 → 选 **SillyTavern + Origin Tensor API**（按上文调优缓存）。
> * 想要手机/网页随时打开即玩、省心稳定 → 直接访问 **[mengjingwu.com](https://mengjingwu.com/)**。

---

## 📊 附：50 轮长记忆对话真实账单对照

以 **20K 固定人设/世界书 + 50 轮连续对话（累计 2.225M 输入）** 为例，按调优后 **90% 缓存命中率** 测算（完整推导见 [`cost-analysis/long-context-cache-cost.md`](../cost-analysis/long-context-cache-cost.md)）：

| 模型 | 未优化缓存（0% 命中） | 调优后（90% 命中） | 实际省钱 | 折合每轮成本 |
| :--- | :---: | :---: | :---: | :---: |
| **`glm-5.3-flash-abliterated`** | ¥2.85 | **¥0.94** | 省 66.9% | **不到 2 分钱 / 轮** |
| **`glm-5.3-abliterated`** | ¥22.93 | **¥5.93** | 省 74.2% | **约 1 毛 2 / 轮** |
