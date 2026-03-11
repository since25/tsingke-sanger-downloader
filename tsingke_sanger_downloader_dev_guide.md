# tsingke-sanger-downloader 开发指南

## 项目目标

开发一个本地运行工具，实现：

1.  使用浏览器抓取到的登录态访问擎科 Sanger 页面
2.  自动获取用户任务列表
3.  批量下载测序结果
4.  自动解压整理文件
5.  自动识别 `.ab1` 文件
6.  调用 EditR / EditR_wang 分析测序结果
7.  输出日志与结果报告
8.  支持 CLI 和 API

------------------------------------------------------------------------

# 技术栈

推荐 Python：

-   httpx
-   playwright
-   typer
-   loguru
-   pydantic
-   fastapi (可选)
-   pandas (可选)

------------------------------------------------------------------------

# 项目结构

    tsingke_sanger_downloader/
    ├── app/
    │   ├── clients/
    │   │   ├── tsingke_client.py
    │   │   └── editr_client.py
    │   ├── services/
    │   │   ├── task_service.py
    │   │   ├── download_service.py
    │   │   └── analysis_service.py
    │   ├── parsers/
    │   ├── cli/
    │   └── main.py
    ├── data/
    │   ├── downloads/
    │   ├── extracted/
    │   └── reports/
    ├── config.yaml
    └── README.md

------------------------------------------------------------------------

# 关键技术点

## blob 下载问题

浏览器返回的

    blob:https://www.tsingke.com.cn/xxxx

不是实际下载地址。

必须通过 DevTools Network 找到真实接口。

通常是：

-   XHR 请求
-   返回真实下载链接
-   或返回 token 再下载

------------------------------------------------------------------------

# 下载流程

    获取任务列表
        ↓
    获取任务详情
        ↓
    获取真实下载URL
        ↓
    下载zip
        ↓
    解压文件
        ↓
    识别ab1

------------------------------------------------------------------------

# 文件结构设计

下载目录：

    data/downloads/{date}/{task_id}.zip

解压目录：

    data/extracted/{task_id}/
        raw/
        normalized/

报告目录：

    data/reports/{task_id}/
        summary.json
        analysis/

------------------------------------------------------------------------

# EditR 接口设计

建议新增 API：

POST

    /api/editr/analyze

参数

    file: ab1文件
    reference_seq: 可选
    guide_seq: 可选

返回

``` json
{
  "success": true,
  "editing_efficiency": 23.4
}
```

------------------------------------------------------------------------

# CLI 示例

查看任务

    python cli.py list

下载任务

    python cli.py download 16294391

下载并分析

    python cli.py analyze 16294391

------------------------------------------------------------------------

# API 设计

获取任务

    GET /api/tasks

下载任务

    POST /api/tasks/download

下载并分析

    POST /api/tasks/download-and-analyze

------------------------------------------------------------------------

# 反向分析要求

Codex 必须：

1.  打开 Sanger 页面
2.  点击"结果下载"
3.  记录 Network 请求
4.  找到真实下载 API

输出

    reverse_engineering.md

------------------------------------------------------------------------

# 开发里程碑

## Milestone 1

实现：

-   登录态访问
-   获取任务列表
-   下载单任务

## Milestone 2

实现：

-   批量下载
-   文件整理

## Milestone 3

实现：

-   EditR 自动分析

## Milestone 4

实现：

-   FastAPI
