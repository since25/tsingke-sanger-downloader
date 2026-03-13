# tsingke-sanger-downloader

用于从擎科 Sanger 页面拉取测序任务、下载结果、识别 `.ab1` 文件，并调用本地 EditR 做批量分析。

## 当前能力

- 使用 `Cookie + Bearer Token` 访问擎科接口
- 获取任务列表
- 获取任务详情
- 下载任务结果 zip
- 解压并识别 `.ab1`
- 建立 `ab1 -> reaction -> primer` 映射
- 批量执行 EditR
- 生成任务级和月份级汇总报告

## 安装

```bash
python3.11 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

## 配置

编辑 `config.yaml`：

- `auth.cookie`: 浏览器导出的完整 Cookie 字符串
- `auth.bearer_token`: 请求头中的 Bearer token，去掉 `Bearer ` 前缀
- `auth.channel`: 当前固定为 `customer-ui`
- `editr.root_dir`: 本地 EditR 项目路径

## 已确认接口

- 列表：`GET /restapi/user-web/sequencing-orders`
- 详情：`GET /restapi/user-web/sequencing-orders/{task_id}/reaction`
- 下载：`POST /restapi/user-web/sequencing-orders/sequencing-reaction-work-orders/docs-download`

下载请求体是 reaction/work-order ID 数组，例如：

```json
[122708569, 122708570]
```

## 命令说明

### 1. `list`

只做任务查询，不下载，不分析。

```bash
python -m app.main list
python -m app.main list --month 2026-03
```

用途：

- 查看任务列表
- 按月份筛任务
- 确认要处理哪些 task id

### 2. `detail`

只看单个任务详情，不下载，不分析。

```bash
python -m app.main detail 16294391
```

用途：

- 查看某个任务下的 reaction 明细
- 查看引物名称
- 检查是否有可下载 reaction

### 3. `download`

只做单任务下载，不运行 EditR。

```bash
python -m app.main download 16294391
python -m app.main download-batch 16294391 16294400
python -m app.main download-month 2026-03
```

会做的事：

- 调详情接口取 reaction 列表
- 调下载接口下载 zip
- 解压 zip
- 扫描 `.ab1`
- 建立 `ab1 -> reaction -> primer` 映射
- 生成任务级下载报告

不会做的事：

- 不运行 EditR
- 不生成月份级分析汇总

### 4. `analyze`

对已经下载好的单任务运行 EditR。

```bash
python -m app.main analyze 16294391
python -m app.main analyze 16294391 --run
python -m app.main analyze-month 2026-03 --run
```

说明：

- 不带 `--run`：只准备 EditR bundle
- 带 `--run`：真正执行 EditR，并输出 QC 和编辑结果

### 5. `run-month`

这是完整月度流水线，等于“下载 + EditR + 月度汇总”。

```bash
python -m app.main run-month 2026-03
```

可选别名：

```bash
python -m app.main submit-month 2026-03
python -m app.main run-pipeline 2026-03
```

会做的事：

- 找出指定月份的所有任务
- 逐个下载任务结果
- 批量运行 EditR
- 汇总成月份级报告

这是最适合 agent 调用的入口。

## 你的理解是否正确

是，按现在的设计，你的理解基本正确：

- `list`：只返回任务列表
- `download`：只做下载和解压，不做 EditR
- 月度报告：就是“下载 + EditR 处理 + 汇总”

补充一点：

- `analyze` 是单独的分析阶段，前提是任务已经下载过，或者至少已经有任务级 `summary.json`
- `run-month`/`submit-month`/`run-pipeline` 是完整月度闭环

## 产物说明

### 任务级产物

下载后会生成：

- `data/reports/<task_id>/summary.json`

这个文件包含：

- `reaction_ids`
- `reaction_primers`
- `ab1_mappings`

如果运行了 EditR，还会生成：

- `data/reports/<task_id>/editr_batch/output/qc_results.csv`
- `data/reports/<task_id>/editr_batch/output/summary_results.csv`
- `data/reports/<task_id>/editr_batch/output/raw_results.csv`

### 月份级产物

运行 `run-month` 后会生成：

- `data/reports/monthly/<YYYY-MM>/month_summary.json`
- `data/reports/monthly/<YYYY-MM>/month_summary.csv`
- `data/reports/monthly/<YYYY-MM>/pipeline_manifest.json`

其中：

- `month_summary.json`：适合人看，按任务汇总
- `month_summary.csv`：适合表格查看
- `pipeline_manifest.json`：适合后续程序或其他 agent 直接消费

## 推荐用法

### 只想看任务

```bash
python -m app.main list --month 2026-03 --page-size 100
```

### 只想下载，不分析

```bash
python -m app.main download-month 2026-03
```

### 已经下载完，单独跑分析

```bash
python -m app.main analyze-month 2026-03 --run
```

### 一条命令跑完整月流程

```bash
python -m app.main run-month 2026-03
```

## 执行行为

### 1. 是否会并发下载

当前不会并发下载。

无论是：

- `download-month`
- `analyze-month`
- `run-month`

都是按任务顺序一个一个处理。

也就是说，如果 2 月份有 20 个任务，当前行为是：

- 先处理第 1 个任务
- 完成后再处理第 2 个
- 不会同时发起 20 个下载请求

当前是单线程串行执行，并且已增加基础控速：

- 所有 HTTP 请求默认间隔 `1.5` 秒
- 配置项：`app.request_interval_seconds`

如果你想更保守，可以把它调大，例如 `2` 或 `3` 秒。

### 1.1 EditR 是否并行分析

下载阶段仍然是单线程串行。

但 EditR 分析阶段现在支持 CPU 并行，会按任务内的 `.ab1` 文件批量分发到多个 worker。

默认配置：

- `editr.qc.parallel_enabled: 1`
- `editr.qc.parallel_workers: 4`

说明：

- 这里的并行只作用于 EditR 分析，不作用于擎科下载请求
- 实际 worker 数会自动受样本数和 CPU 核数限制
- 如果你想更保守，可以把 `parallel_workers` 调小到 `2`
- 如果你想完全关闭并行，可以把 `parallel_enabled` 改成 `0`

### 1.2 是否支持 GPU

当前不支持 GPU 加速。

原因不是脚本没开开关，而是当前 EditR 这条计算链仍然依赖本地 R 包和 CPU 计算：

- `sangerseqR`
- `Biostrings`
- `gamlss`
- 以及 EditR 现有的峰值处理/统计逻辑

这套链路在你当前仓库里没有 GPU backend，也没有现成的 CUDA / Metal / OpenCL 实现。

所以目前可落地的加速方式是：

- 保持下载串行
- 对 EditR 的 `.ab1` 分析做 CPU 并行

如果后面真的要做 GPU，加速路径基本只能是重写核心峰图处理和统计部分，而不是简单加一个参数。

### 2. 已下载任务是否会重复下载

分命令看：

- `analyze-month --run`
  默认会优先复用本地缓存，但会先做完整性校验。
- `run-month` / `submit-month` / `run-pipeline`
  现在也会优先复用本地缓存，并做完整性校验。

所以：

- 如果你之前是用本脚本下载过某个任务，并且缓存文件完整
  那么再次执行月份分析或完整流水线时，会跳过重新下载。
- 如果缓存不完整，比如：
  - zip 损坏
  - 解压目录缺失
  - `summary.json` 损坏
  - 报告里声明的 `ab1` 文件缺失
  则会自动重新下载。
- 如果你只是手动从浏览器下载了 zip，但没有本脚本生成的 `summary.json`
  当前脚本无法直接复用这次手动下载结果。

如果你明确想忽略本地缓存，可以加：

```bash
--force-download
```

## 给 agent 的推荐入口

如果你要把这个项目交给 OpenClaw 或其他 agent，优先让它执行：

```bash
python -m app.main run-month 2026-03
```

然后读取：

- `data/reports/monthly/2026-03/pipeline_manifest.json`

这个文件就是后续二次开发程序最适合直接消费的输入。
