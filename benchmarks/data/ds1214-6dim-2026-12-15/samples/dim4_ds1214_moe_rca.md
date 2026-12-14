# MoE 混合并行 All-to-All Hang 根因分析（Rank 183）

## 1. 集群、并行拓扑与 Rank 183 坐标

集群规模为 512 卡，即 64 节点 × 8 卡/节点。MoE 混合并行配置为：

```text
EP = 16
PP = 4
TP = 8
DP = 512 / (16 * 4 * 8) = 1
```

按标准拓扑顺序 `TP -> EP -> PP -> DP` 展开，从低维到高维的坐标排列为：

```text
rank = (((dp * PP + pp) * EP + ep) * TP + tp)
```

### 1.1 Rank 183 的显式推算

先用 TP 取模，再依次用 EP、PP 取模：

```text
tp = 183 % 8 = 7
rank_after_tp = 183 // 8 = 22

ep = 22 % 16 = 6
rank_after_ep = 22 // 16 = 1

pp = 1 % 4 = 1
dp = 1 // 4 = 0
```

因此 Rank 183 的并行坐标为：

```text
(tp, ep, pp, dp) = (7, 6, 1, 0)
```

节点号和卡号按 1-based 编号（与运维面板常见显示一致）计算：

```text
节点号 = 183 // 8 + 1 = 22 + 1 = 23
卡号   = 183 % 8 + 1  = 7 + 1  = 8
```

若系统面板采用 0-based 编号，则对应 `node=22`、`local_rank=7`。无论采用哪种编号，Rank 183 都位于全局第 23 个节点、该节点第 8 张卡。该节点 8 张卡的 TP 坐标完整覆盖 0..7；Rank 183 是 TP=7、EP=6、PP=1、DP=0 的末端 rank。注意 EP=6 和节点 22/23 是不同概念；Rank 183 的 EP 坐标是 0-based 的 6。

## 2. 故障观测

故障发生在 Step 14,280 的 EP All-to-All 阶段。Rank 183 的关键现场数据为：

- HBM 温度：**89°C**
- 温度导致的频率下调：**22%**
- `torch.cuda.memory_reserved()`：**76.4 GB**
- `torch.cuda.memory_allocated()`：**46.8 GB**
- `num_alloc_retries`：**47**

按 reserved 与 allocated 计算显存碎片占比：

```text
fragment = (76.4 - 46.8) / 76.4
         = 29.6 / 76.4
         = 38.7408...%
```

即碎片比例约 **38.7%**，高于观测到的 38% 阈值。`num_alloc_retries=47` 表明 Caching Allocator 在进入该 step 前后反复经历了无法找到满足要求的连续块、释放/合并缓存后重试的路径。

## 3. 根因概率排序

按现有证据的强度和可操作性排序：

| 排名 | 根因假设 | 证据 | 概率判断 | 解释 |
|---|---|---|---|---|
| 1 | **显存碎片引发的分配器重试/同步阻塞，与 Rank 183 热降频叠加，造成 EP All-to-All 长尾并最终 Hang** | reserved 76.4 GB、allocated 46.8 GB、碎片 38.7%、`num_alloc_retries=47`；89°C、降频 22% | **高（约 55%）** | 最符合“某个 rank 进入分配重试或长同步等待 → 其他 rank 在 EP 通信中等待 → 整个集合通信域 Hang”的级联形态。显存碎片本身可能不直接报 OOM，但会拉长分配路径并触发同步。 |
| 2 | **EP All-to-All 通信域中先有一个 rank 未到达，NCCL 同步等待被放大为永久 Hang** | Hang 时间点与 EP 阶段重合；Rank 183 处在 EP=6、TP=7 的末端 | **中高（约 25%）** | All-to-All 是同步集合通信；任一 rank 或一个节点内某个 TP rank 延迟到达，其他 rank 就会停住。它往往是被观察到的“结果”，需要和内存/温度因素区分。 |
| 3 | **HBM 89°C 触发降频 22%，使该卡在拷贝、打包或通信而成为长尾** | 明确的热触发和 22% 降频；HBM 带宽与 HBM 时钟强相关 | **中（约 10%）** | 单独 22% 降频未必足以造成永久 Hang，但在碎片重试和 MoE 高负载同时发生时，会显著放大长尾和超时概率。 |
| 4 | **前序 PP/TP 阶段存在慢卡或重计算，导致不同 rank 到达 EP 阶段的时间错位** | PP=4、TP=8，混合并行层级多 | **中低（约 7%）** | 从该 step 现象不能排除此前阶段先延迟，再由 EP 暴露为 Hang。Flight Recorder 或逐步计时可以区分。 |
| 5 | **NCCL 配置、网络链路、IB/以太网或路由故障** | 目前缺少 XID、链路错误和 NCCL 报错计数 | **低（约 3%）** | 不能排除，但没有直接的链路错误或网络计数器异常证据；应优先验证前 4 项。 |

**综合判断：** 首要根因是“严重显存碎片 + 分配器重试阻塞”制造了 Rank 183 的长尾，HBM 89°C 的 22% 降频进一步放大长尾；EP All-to-All 因同步集合通信语义将局部延迟放大为整组 Hang。温度与碎片不是彼此独立的并列事件，而是很可能在同一条故障链上相互增强。

## 4. 完整级联因果链

```text
MoE 动态容量路由 / 反复申请和释放大张量
        │
        ├─ 长时间运行后形成显存碎片
        │    reserved = 76.4 GB
        │    allocated = 46.8 GB
        │    fragmentation = 38.7%
        │
        ├─ 下一次申请较大连续显存时
        │    Caching Allocator 找不到满足要求的 block
        │          │
        │          ├─ 释放/合并缓存，num_alloc_retries 增加到 47
        │          │
        │          └─ 若路径涉及同步回收或 stream 同步，Rank 183
        │             被拖住并进入长尾
        │
        ├─ HBM 温度达到 89°C，并触发温控降频 22%
        │    │
        │    └─ HBM/SM 相关吞吐下降，放大了分配重试、数据整理
        │       和 All-to-All 收发打包的耗时
        │
        └─ 两条路径在 Step 14,280 的 EP All-to-All 阶段叠加
                  │
                  ├─ Rank 183（tp=7, ep=6, pp=1, dp=0）
                  ├─ 比其他 EP 通信域 rank 更晚到达
                  ├─ 其他 rank 进入同步等待
                  └─ 无错误终止信号时，集合通信一直不完成，表现为 Hang
```

需要区分两个层面：

1. `reserved - allocated = 29.6 GB` 不等同于“29.6 GB 已经永久损坏或泄漏”；其中包含可复用的缓存块和碎片空洞。
2. `num_alloc_retries=47` 说明系统确实承受过分配压力，但仅凭该计数不能证明 47 次重试都发生在同一个集合通信内；它需要与 Flight Recorder 的时间戳、`py-spy` 栈以及 NCCL 日志对齐后才能确定精确触发点。

## 5. 在线无侵入诊断命令

以下命令以“只读采样优先”为原则，避免在 Hang 现场执行重启、重置 GPU 或强制释放显存。

### 5.1 NCCL 超时 dump 与 Flight Recorder

重启训练任务前设置环境变量：

```bash
export TORCH_NCCL_DUMP_ON_TIMEOUT=1
export TORCH_NCCL_DUMP_PATH="/shared/logs/rank_${RANK:-unknown}"
export TORCH_NCCL_FLIGHT_RECORDER_ENABLED=1
export TORCH_NCCL_FLIGHT_RECORDER_NAME_PREFIX="/shared/logs/flight_${RANK:-unknown}"
export TORCH_NCCL_FLIGHT_RECORDER_MAX_SIZE=100
export NCCL_DEBUG=INFO
export NCCL_DEBUG_SUBSYS=INIT,NET
```

重启后确认每个 rank 都写入可读目录，并在 Hang 时收集：

```bash
ls -lt "$TORCH_NCCL_DUMP_PATH" | head
ls -lt /shared/logs | grep -E 'flight|rank_.*|dump|nccl'
find /shared/logs -maxdepth 2 -type f -mmin -30 -printf '%TY-%Tm-%Td %TH:%TM:%TS %p\n'
```

重点检查 Flight Recorder 是否在超时前记录了 `AllToAll`、`Recv`、`Send`、`cudaStreamSynchronize`、`CUDACachingAllocator` 等事件及其时间戳。若没有 `TORCH_NCCL_DUMP_ON_TIMEOUT` 产物，应检查是否真正走到 NCCL timeout 路径，而不是等待前序 PP/TP collect 或 CUDA 分配器。

### 5.2 GPU 温度、降频和显存使用

在 Rank 183 所在节点（节点 TX 的机位）执行：

```bash
nvidia-smi --query-gpu=index,uuid,name,temperature.gpu,temperature.hbm,power.draw,clocks.current.sm,clocks.current.memory,clocks_event_reasons.active,utilization.gpu,memory.used,memory.total \
  --format=csv,noheader

nvidia-smi -q -d THERMAL,PERFORMANCE,PIDS,COMPUTE
nvidia-smi pmon -c 1
```

应记录全部 8 张卡，重点查看本节点卡 7（1-based）的 `temperature.hbm=89°C` 和 `clocks_event_reasons.active` 中的 thermal/power throttle 位。若主机使用 MIG 或多 GPU PID 映射，先执行：

```bash
nvidia-smi -L
nvidia-smi --query-compute-apps=pid,process_name,gpu_uuid,used_memory --format=csv
```

### 5.3 DCGM 细粒度采集

在安装了 DCGM 的节点上先确认设备映射，然后短时采样：

```bash
dcgmi discovery -l
dcgmi dmon -i 0,1,2,3,4,5,6,7 \
  -e 1001,1002,1003,1004,1005,1006,1010,1011 \
  -d 500
```

长时采样可写入文件：

```bash
dcgmi dmon -i 0,1,2,3,4,5,6,7 \
  -e 1001,1002,1003,1004,1005,1006,1010,1011 \
  -d 1000 > "/shared/logs/dcgm_node22_$(date +%s).log"
```

其中温度、HBM 时钟、功耗、GPU 利用率、显存使用等 field ID 会因 DCGM 版本略有差异，执行前可用 `dcgmi dmon --help` 或本版本字段表核对；采集时尤其要关注故障时间窗口内是否出现 HBM clocks 下垂和 thermal throttle。

### 5.4 Py-spy 与进程内阻塞栈

不要直接向训练进程发送可能触发重启的信号。先找出 rank 183 的实际 PID：

```bash
pgrep -af 'python|torchrun|train'
ps -eo pid,ppid,nlwp,pcpu,pmem,cmd --sort=-pcpu | head -30
```

对确认的 PID 执行：

```bash
py-spy top --pid <PID>
py-spy dump --pid <PID>
py-spy dump --pid <PID> --native
py-spy record -o /tmp/rank183.svg --pid <PID> --duration 30 --native
```

同时收集线程内核等待点：

```bash
cat /proc/<PID>/status
for task in /proc/<PID>/task/*; do
  printf '%s ' "$task"
  cat "$task/wchan" 2>/dev/null || true
done
```

若 `py-spy --native` 显示 C++ 栈停在 NCCL、`cudaStreamSynchronize`、`CUDACachingAllocator::malloc` 或 `ncclAllToAll`，则与内存碎片重试/通信同步假设高度一致。需要进一步可视化全线程时，可在维护窗口对现场副本执行 `gdb -p <PID> -batch -ex 'thread apply all bt'`；在线上主训练进程使用 `gdb` 会产生暂停风险，应优先用于已复制的容器或离线复现。

### 5.5 PyTorch Caching Allocator 与重试指标

在训练进程已有监控钩子中读取以下统计，避免在 Hang 时交互式注入代码：

```python
import torch

stats = torch.cuda.memory_stats()
print({
    "allocated_gb": torch.cuda.memory_allocated() / (1024**3),
    "reserved_gb": torch.cuda.memory_reserved() / (1024**3),
    "max_allocated_gb": torch.cuda.max_memory_allocated() / (1024**3),
    "num_alloc_retries": stats.get("num_alloc_retries", 0),
    "num_ooms": stats.get("num_ooms", 0),
    "active_splits": stats.get("active_splits", 0),
    "inactive_splits": stats.get("inactive_splits", 0),
})
```

若已配置周期性快照，可输出内存池与活动块：

```python
import pickle
import torch

torch.cuda.memory._record_memory_history(enabled=True, context="strong")
snapshot = torch.cuda.memory._snapshot()
with open("/shared/logs/rank183_memory_snapshot.pickle", "wb") as f:
    pickle.dump(snapshot, f)
```

快照应由后台监控或可在受控条件下触发的 debug hook 写入，不要在 Hang 现场对生产进程长时间阻塞。重点核对 snapshot 中 46.8 GB allocated 的空洞分布、每个 stream 的待释放块、`num_alloc_retries` 对应时间，以及是否存在 allocator synchronization。

### 5.6 推荐的现场采样顺序

1. 从 rank 183 以及同节点/同 EP 域的全部 rank 下载 Flight Recorder 和 timeout dump；
2. 在全节点读取 `nvidia-smi`、`dcgmi`，同时记录 HBM 温度和 throttle reason；
3. 用 `py-spy dump --native` 抓取 Python 与 C++ 等待栈；
4. 最后在监控侧获取 memory snapshot 和 allocator retry 时间线；
5. 将 step、rank、节点、卡号、EP/PP/TP 坐标和上述时间戳写入同一份事件表，确认 Hang 发生前最后一个完成和最后一个进入 collect 的 rank。

## 6. 缓解措施与长期修复

### 立即缓解

1. 在 Step 14,280 前后降低 MoE 临时激活、routing cache 或 KV cache 峰值，优先释放跨 step 不再使用的大 tensor，降低 `reserved=76.4 GB`。
2. 把 38% 碎片率作为独立告警阈值，而不只监控 `allocated`；设置 reserved/allocated 水位保护，超过阈值时在安全边界触发离线回收或记录并暂停。
3. 对节点 22 的 89°C HBM 温度采取负载迁移或降频前的任务调度；恢复温度余量后再重新进入同步密集的 EP 阶段。
4. 在维护窗口内按固定策略执行 `torch.cuda.empty_cache()` 或重建 worker，确认碎片率下降；不要在每步循环中频繁调用，以免引入额外同步阻塞。
5. 保留 `TORCH_NCCL_DUMP_ON_TIMEOUT` 与 Flight Recorder，确保下次可在超时前抓到具体事件而不是只看到进程挂起。

### 长期修复

- 为 EP All-to-All 的输入、输出、pack/unpack 临时缓冲建立固定大小和固定生命周期的 buffer pool，按通信域与 dtype 分桶，避免每一步申请可变大小连续块导致碎片。
- 为 `DynamicCapacityMoERouter` 增加显式 capacity 与 token drop 限制，监控每个 expert 的 overflow rate、max/avg load ratio 和 drop rate，避免热点 expert 把后续显存峰值推高。
- 将 `reserved - allocated`、碎片率、`num_alloc_retries` 和内存快照纳入周期监控；当 retry 短时上升时提前告警，而不是等 All-to-All 超时才回溯。
- 为 HBM 温度和 throttle 状态建立节点故障域策略：达到阈值时降低本 rank 的 batch 或迁移到温度健康节点，防止单卡 22% 降频成为 EP 同步长尾。
- 将 `NCCL_DEBUG`、Flight Recorder、DCGM、py-spy 栈和 PyTorch memory snapshot 按同一 rank/step 时间线聚合，以区分“EP 通信自身故障”与“前序 PP/TP 或 CUDA allocator 导致到达时间错位”。
