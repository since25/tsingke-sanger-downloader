# Codex Prompt

实现 Python 项目 `tsingke-sanger-downloader`

目标：

1.  使用浏览器 Cookie 登录擎科 Sanger 页面
2.  获取任务列表
3.  获取任务详情
4.  复现网页"结果下载"真实接口
5.  批量下载结果
6.  自动解压 zip
7.  识别 `.ab1`
8.  调用 EditR API 进行分析
9.  输出 JSON 报告

技术要求

-   Python 3.11
-   httpx
-   typer CLI
-   pydantic
-   loguru

必须实现 CLI：

    list
    detail
    download
    analyze

第一阶段目标

    Cookie登录
    ↓
    获取任务列表
    ↓
    下载任务
    ↓
    解压
    ↓
    识别ab1

第二阶段

    调用 EditR API
    输出分析结果

注意：

blob URL 不是实际下载地址。

必须通过 DevTools Network 逆向真实下载接口。
