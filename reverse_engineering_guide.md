# reverse_engineering_guide.md

# 擎科下载接口逆向抓取指南（给 Codex / 开发者）

## 文档目标

本指南专门用于指导 Codex 或开发者，**准确定位擎科 Sanger 页面“结果下载”背后的真实下载接口**，解决以下常见误区：

- 点击下载后**没有页面跳转**
- 浏览器里只看到 `blob:` 地址
- 无法直接复制出真实下载链接
- 不确定下载动作到底是：
  - 直接文件流
  - XHR / fetch 拉取二进制
  - 先返回 token 再二次下载
  - 前端 `Blob` + `URL.createObjectURL(...)`
  - 隐藏表单 / iframe 触发下载

---

# 一、关键结论

## 1. `blob:` 不是实际下载地址

例如：

```text
blob:https://www.tsingke.com.cn/09df9f57-f508-4288-b27b-0c2fd038b088
```

这只是浏览器当前页面上下文里，由 JavaScript 创建的**本地对象 URL**。  
它通常来自下面这种逻辑：

```javascript
const blob = new Blob([data], { type: "application/zip" });
const url = URL.createObjectURL(blob);
a.href = url;
a.click();
```

因此：

- `blob:` 地址**不能**直接给 `httpx` / `requests` 用
- 离开当前页面上下文它就失效
- 真正要抓的是：**在生成 blob 之前，前端从哪里拿到数据**

---

## 2. 点击下载不跳转是正常现象

现代网站很常见：

- 页面内发送 XHR / fetch 请求
- 收到响应后前端生成 Blob
- 直接触发浏览器下载
- 地址栏不变
- 没有新页面打开

所以“点了下载但没有跳转链接”**不是异常**，恰恰说明前端更可能是 JS 控制下载。

---

## 3. 真正目标不是“复制链接”，而是“复现请求链”

Codex 需要完成的核心任务不是抓 `blob:`，而是还原以下其中一种真实链路：

### 模式 A：直接文件流
```text
点击下载
→ 前端请求 /download?id=xxx
→ 服务端直接返回 zip 文件流
```

### 模式 B：接口返回 JSON，再二次下载
```text
点击下载
→ 前端请求 /getDownloadMeta?id=xxx
→ 返回 {"url": "...", "token": "..."}
→ 前端再请求真实下载地址
```

### 模式 C：接口返回二进制，前端生成 Blob
```text
点击下载
→ fetch("/downloadBinary", ...)
→ response.blob()
→ URL.createObjectURL(blob)
→ a.click()
```

### 模式 D：先发起打包任务，再轮询
```text
点击下载
→ POST /createZipTask
→ 返回 taskId
→ GET /pollZipStatus?taskId=...
→ 返回真实下载 URL
→ 再下载
```

---

# 二、逆向抓取总策略

建议采用 **“先浏览器抓链路，再回归 httpx 复现”** 的策略。

## 推荐工作流

```text
浏览器 DevTools / Playwright 抓网络请求
→ 找到关键下载请求
→ 明确必需 headers / cookie / 参数
→ 用 Python httpx 独立复现
→ 形成稳定下载器
```

### 原则
- **Playwright 只用于辅助逆向**
- 最终业务下载主流程应尽量使用 `httpx`
- 不要长期依赖“模拟点按钮”完成下载
- 不要把 `blob:` 当成真实接口

---

# 三、开发环境建议

## 必备工具

- Chrome / Edge（推荐）
- DevTools Network
- Playwright（可选，但很有帮助）
- Python 3.11+
- `httpx`
- `curlconverter`（可选）
- `mitmproxy`（高阶可选）

## 推荐浏览器设置

进入 DevTools → Network 后：

1. 勾选 **Preserve log**
2. 勾选 **Disable cache**
3. 默认先切到 **All**
4. 必要时再筛选 **Fetch/XHR**
5. 下载前先点“清空日志”

---

# 四、手工抓包步骤（最重要）

## Step 1：进入擎科目标页面

先进入：

```text
https://www.tsingke.com.cn/user/sanger
```

再进入某个详情页，例如：

```text
https://www.tsingke.com.cn/user/sanger_details?id=16294391
```

---

## Step 2：打开 DevTools

快捷键：

- Windows / Linux: `F12` 或 `Ctrl+Shift+I`
- macOS: `Cmd+Option+I`

切换到 **Network** 标签页。

---

## Step 3：设置抓包状态

在 Network 中：

- 勾选 `Preserve log`
- 勾选 `Disable cache`
- 点击清空按钮
- 选择 `All`

### 为什么先选 All
因为下载相关请求不一定出现在 XHR 中，可能在：

- Fetch/XHR
- Doc
- Other
- Media

---

## Step 4：执行一次完整下载动作

手工完成：

1. 勾选目标任务
2. 点击“结果下载”
3. 不要关闭弹窗
4. 观察 Network 中新增请求

---

## Step 5：找新增请求

重点观察点击后新增的 1～10 个请求，尤其是以下特征：

### URL 关键词
优先关注包含这些词的请求：

- `download`
- `export`
- `result`
- `file`
- `attach`
- `batch`
- `zip`
- `details`
- `order`
- `sanger`

### 请求方法
重点看：

- `POST`
- `GET`

### 响应类型
重点看响应头里的：

- `application/zip`
- `application/octet-stream`
- `application/json`
- `application/vnd.ms-*`
- `text/plain`

---

## Step 6：逐个检查可疑请求

点开可疑请求后，重点检查以下内容：

### A. Headers
查看：

- Request URL
- Request Method
- Status Code
- Content-Type
- Referer
- Cookie
- Origin
- X-Requested-With
- CSRF token（如果有）

### B. Payload / Query String
查看：

- 是否有 `id`
- 是否有批量任务 ID 列表
- 是否有文件 ID、订单 ID、样本 ID
- 是否有 `type=zip` 或类似参数
- 是否有分页、筛选、状态字段

### C. Response
看响应到底是：

1. 直接文件流
2. JSON 元数据
3. HTML 错误页 / 登录页
4. 302 跳转
5. 空响应但带下载头

---

# 五、如何判断“谁是真正下载接口”

## 情况 1：直接返回文件流

如果响应头包含：

```text
content-type: application/zip
content-disposition: attachment; filename=xxx.zip
```

那么它通常就是**真实下载接口**。

### 处理建议
Codex 需要记录：

- URL
- Method
- Query 参数
- 所有必要 headers
- 是否必须先访问详情页
- Cookie 是否必需
- 文件名如何生成

---

## 情况 2：返回 JSON，里面带 url / token / fileId

例如：

```json
{
  "code": 0,
  "data": {
    "url": "https://...",
    "token": "abcd",
    "fileId": 123
  }
}
```

这说明它只是**前置接口**，不是最终下载接口。

### 处理建议
继续追踪：
- 前端是否随后又发起第二个请求
- 返回的 `url` 是否可直接下载
- token 是否有时效
- 是否必须带 cookie 才能访问

---

## 情况 3：Response 是二进制，前端 JS 生成 Blob

典型前端代码路径：

```javascript
fetch(...)
  .then(res => res.blob())
  .then(blob => {
    const url = URL.createObjectURL(blob)
    ...
  })
```

### 判断方式
如果你看到：

- 请求返回不是页面跳转
- Response 看起来是“binary / preview 不明显”
- 没有新链接
- 最终浏览器弹出下载

那通常就是这一类。

### 处理建议
真正要复现的就是那个 `fetch(...)` 请求本身。

---

## 情况 4：先创建打包任务，再轮询

如果点击下载后出现一串请求，例如：

1. `POST /createZip`
2. `GET /zipStatus?id=...`
3. `GET /zipDownload?token=...`

那说明后台可能需要先异步打包。

### 处理建议
Codex 要完整复现：
- 创建打包
- 轮询状态
- 成功后下载

不能只抓最后一步。

---

# 六、如果 Network 里没看到明显下载请求

## 原因 1：过滤错了
不要只看 XHR。  
先看 **All**。

## 原因 2：日志被刷新掉
必须勾选：

```text
Preserve log
```

## 原因 3：请求太快
操作顺序建议：

1. 清空日志
2. 马上点击下载
3. 只看新增请求

## 原因 4：浏览器扩展接管下载
尝试：
- 无痕模式
- 禁用下载插件
- 换 Chrome / Edge

## 原因 5：是 iframe / form 提交
有些老站会用隐藏 form 提交下载。  
这类请求可能出现在 `Doc` 或 `Other` 里。

---

# 七、用 Initiator 找前端代码入口

DevTools 里点开可疑请求，查看 **Initiator**。

它能帮助判断：

- 是哪个 JS 文件发起的
- 是点击事件触发
- 是 fetch / axios / jQuery.ajax
- 是否还有前置请求

### 价值
如果 Network 很乱，`Initiator` 往往能帮你把“下载按钮点击事件”对应到具体脚本。

---

# 八、推荐使用 Copy as cURL

一旦锁定可疑请求，立刻执行：

```text
右键请求 → Copy → Copy as cURL
```

这是最有价值的逆向素材之一。

## 为什么
因为它能完整保留：

- URL
- Method
- Header
- Cookie
- Payload
- Query 参数

Codex 后续可以直接把 cURL 转成 Python：

- 手工改写为 `httpx`
- 或用 `curlconverter`

---

# 九、Playwright 辅助逆向方案

如果手工 DevTools 不够稳定，可以让 Codex 用 Playwright 做辅助记录。

## 目标
- 在已登录浏览器上下文中打开页面
- 监听网络请求
- 点击下载按钮
- 自动输出可疑请求列表

---

## Playwright 推荐策略

### 方式 A：复用本机已登录浏览器 profile
优先使用真实浏览器 profile，这样不需要重写登录流程。

### 方式 B：导入 cookie
如果可以从浏览器导出 cookie，也可以注入到 Playwright context。

---

## Playwright 抓请求思路

监听这些事件：

- `page.on("request", ...)`
- `page.on("response", ...)`
- `browser_context.on("request", ...)`

过滤关键词：

- `download`
- `result`
- `zip`
- `file`
- `sanger`

记录字段：

- request.url
- request.method
- request.headers
- request.post_data
- response.status
- response.headers

---

## Playwright 伪代码

```python
from playwright.sync_api import sync_playwright

KEYWORDS = ["download", "result", "zip", "file", "sanger", "export"]

def is_interesting(url: str) -> bool:
    u = url.lower()
    return any(k in u for k in KEYWORDS)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()

    def on_request(req):
        if is_interesting(req.url):
            print("REQUEST", req.method, req.url)
            print("HEADERS", req.headers)
            try:
                print("POSTDATA", req.post_data)
            except:
                pass

    def on_response(res):
        if is_interesting(res.url):
            print("RESPONSE", res.status, res.url)
            print("HEADERS", res.headers)

    page.on("request", on_request)
    page.on("response", on_response)

    page.goto("https://www.tsingke.com.cn/user/sanger")
    input("请手工点击下载后按回车...")
```

---

# 十、从前端代码反推下载逻辑

除了看 Network，还可以反查页面 JS。

## 可以搜索的关键词

在 DevTools Sources 或全局搜索里搜：

- `createObjectURL`
- `blob`
- `download`
- `axios`
- `fetch`
- `XMLHttpRequest`
- `content-disposition`
- `arraybuffer`
- `responseType`
- `application/zip`

### 特别关注
如果看到：

```javascript
axios({
  url: "...",
  method: "post",
  responseType: "blob"
})
```

那么这个 `url` 通常就已经非常接近真实下载接口。

---

# 十一、必须记录的字段清单

Codex 最终必须产出一份结构化逆向结果。至少包括：

## 1. 页面信息
- 列表页 URL
- 详情页 URL
- 点击下载前所在页面

## 2. 下载前置条件
- 是否必须登录
- 是否必须先进入详情页
- 是否必须先勾选任务
- 是否必须携带 Referer
- 是否依赖某个 token / csrf

## 3. 请求信息
- Request URL
- Method
- Query 参数
- POST body
- Headers
- Cookie
- Origin
- Referer

## 4. 响应信息
- Status code
- Response headers
- Content-Type
- 是否是 JSON
- 是否是文件流
- 是否返回 token / fileId / 临时链接

## 5. 下载模式判断
从以下中明确选择一种或多种：
- 直接文件流
- JSON → 再下载
- Blob 下载
- 打包任务 → 轮询 → 下载
- form / iframe 下载

## 6. 时效与依赖
- session 失效周期
- token 是否短时有效
- 是否和页面上下文绑定
- 是否和特定订单 / task_id 绑定

---

# 十二、reverse_engineering.md 产出模板

Codex 最终必须生成一个 `reverse_engineering.md`，建议结构如下。

---

## 模板示例

```md
# Tsingke 下载接口逆向结果

## 1. 页面入口
- 列表页：...
- 详情页：...

## 2. 下载触发方式
- 页面点击“结果下载”后，无页面跳转
- 前端通过 XHR/fetch 请求下载二进制
- 随后生成 blob 并触发浏览器下载

## 3. 关键请求
### 请求 A：获取下载元数据
- URL:
- Method:
- 必要 Headers:
- Request Body:
- Response:

### 请求 B：真实下载请求
- URL:
- Method:
- 必要 Headers:
- 是否必须 Cookie:
- 是否必须 Referer:
- 返回 Content-Type:
- 返回 Content-Disposition:

## 4. 复现结论
- 最终可直接用 httpx 复现请求 B
- blob URL 无需关注
- 若 session 失效，会被重定向到登录页

## 5. Python 复现示例
```python
# 示例代码
```
```

---

# 十三、Python 复现要求

一旦抓到真实请求，Codex 应尽快把它改写成 `httpx` 版本。

## 推荐做法

```python
import httpx

headers = {
    "User-Agent": "...",
    "Referer": "https://www.tsingke.com.cn/user/sanger_details?id=16294391",
    "X-Requested-With": "XMLHttpRequest",
    "Cookie": "...",
}

with httpx.Client(follow_redirects=True, timeout=60) as client:
    resp = client.get("真实下载URL", headers=headers)
    resp.raise_for_status()

    ctype = resp.headers.get("content-type", "")
    if "text/html" in ctype:
        raise RuntimeError("可能被重定向到登录页，Cookie 可能失效")

    with open("result.zip", "wb") as f:
        f.write(resp.content)
```

---

## 关键校验逻辑

复现时必须检查：

### 1. 是否拿到 HTML
如果响应是 HTML，很可能：
- Cookie 失效
- 被重定向到登录页
- 缺少 Referer / token

### 2. 是否拿到 JSON 错误
如果返回：

```json
{"code":401,"msg":"未登录"}
```

那说明会话无效或 header 不全。

### 3. 是否需要 follow_redirects
有些站会：
- 先 302 到临时下载地址
- 再返回文件流

---

# 十四、对 Codex 的明确执行指令

下面这段可以直接作为 Codex 子任务说明。

---

## Codex 子任务：下载接口逆向

请不要把 `blob:` URL 当作真实下载地址。  
你需要通过浏览器 DevTools 或 Playwright，找到“结果下载”按钮背后的真实请求链。

### 必须完成的工作
1. 在已登录状态下进入：
   - `/user/sanger`
   - `/user/sanger_details?id=...`
2. 打开 DevTools Network
3. 勾选 `Preserve log`，并清空请求记录
4. 点击“结果下载”
5. 记录所有新增的可疑请求
6. 判断下载属于哪一类：
   - 直接文件流
   - JSON 元数据 → 再下载
   - Blob 下载
   - 打包任务 + 轮询
7. 输出 `reverse_engineering.md`
8. 给出可运行的 `httpx` 复现代码

### 必须输出的结果
- 真实下载接口 URL
- 请求方法
- 必要请求头
- 必要 cookie / token
- 详情页是否必须先访问
- 是否需要先创建打包任务
- Python 复现代码
- 失败时的判断逻辑（例如被重定向到登录页）

---

# 十五、常见坑位清单

## 1. 把 blob 当成真实链接
错误。  
必须追前面的请求。

## 2. 只看地址栏变化
错误。  
下载可能完全不跳转。

## 3. 只看 XHR
不够。  
还要看 All / Other / Doc。

## 4. 没开 Preserve log
会漏请求。

## 5. 只复制最终响应，不复制请求头
会导致 `httpx` 复现失败。

## 6. 忽略 Referer / CSRF
有些站点会校验。

## 7. Cookie 直接过期
需要确认是否跳回登录页。

## 8. 没有先进入详情页
有些站要求先加载详情页，拿到隐藏 token 后才能下载。

---

# 十六、建议最终交付物

Codex 完成后，建议产出这些文件：

```text
reverse_engineering.md
captured_requests/
  ├── request_a.txt
  ├── request_b_curl.txt
  └── response_samples/
download_probe.py
httpx_replay_example.py
```

---

# 十七、最低成功标准

只要完成以下闭环，就算逆向成功：

```text
浏览器点击下载
→ 找到真实请求
→ 用 Python httpx 独立复现
→ 成功保存 zip / ab1 文件
```

一旦做到这一点，后续就可以继续做：

```text
下载
→ 解压
→ 查找 ab1
→ 调用 EditR
→ 输出分析报告
```

---

# 十八、总结

本项目中，“结果下载”真正的逆向重点不是页面跳转，而是：

- 找出下载按钮触发的真实网络请求
- 明确请求链顺序
- 识别 blob 前的二进制来源
- 记录所有必需的 header / cookie / token
- 用 `httpx` 脱离浏览器独立复现

**一句话原则：不要抓 blob，要抓 blob 之前的请求。**
