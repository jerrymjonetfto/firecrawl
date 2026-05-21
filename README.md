# Firecrawl 自托管 + 钓鱼分析流水线

> 一套基于 [Firecrawl](https://github.com/firecrawl/firecrawl) 自托管的可疑 URL 钓鱼分析工具链。
> 适用于安全运营人员（SOC）、威胁分析师、个人安全研究者。
> 全部本地运行，无云端 API Key 依赖，零额度限制。

[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Firecrawl](https://img.shields.io/badge/Powered_by-Firecrawl-orange)](https://github.com/firecrawl/firecrawl)
[![Self--hosted](https://img.shields.io/badge/Self--hosted-✅-green)]()

---

## 📖 目录

- [背景与目标](#背景与目标)
- [整体架构](#整体架构)
- [核心原理](#核心原理)
- [技术栈](#技术栈)
- [快速开始](#快速开始)
- [详细部署](#详细部署)
- [使用方法](#使用方法)
- [钓鱼分析方法论](#钓鱼分析方法论)
- [能力边界与限制](#能力边界与限制)
- [常见问题](#常见问题)
- [运维手册](#运维手册)
- [成本估算](#成本估算)

---

## 背景与目标

### 你遇到的问题

日常工作中你会碰到这种链接：

- 邮件里收到 *"您的 Microsoft 账户即将被锁定，请点击验证"*
- 短信里收到 *"DHL 包裹异常，登录查看"*
- IM 里同事转发 *"这个链接是不是钓鱼？"*

**直接点开会被钓**。手工分析又慢——开沙箱、抓包、看 DOM……一通操作下来 10 分钟过去了。

### 这套工具帮你做什么

输入一个可疑 URL，**1 分钟内**得到结构化分析报告：

- 是不是钓鱼？置信度多少？
- 仿冒哪个品牌？
- 凭证收集表单的 action 指向何处？
- 跳转链路是什么？
- 攻击终点 URL 在哪？

### 为什么自托管 Firecrawl

| 方案 | 优势 | 劣势 |
|---|---|---|
| Firecrawl 云端 API | 开箱即用 | 要 API Key，免费额度有限，敏感链接外发 |
| **Firecrawl 自托管** ⭐ | **完全本地、无额度、合规** | 需要一台 4GB 内存的 VM |
| Crawl4AI | 开源完全免费 | 工具链不如 Firecrawl 成熟 |
| 商业产品（urlscan/VirusTotal） | 准确度高 | 贵，敏感链接外发 |

---

## 整体架构

```mermaid
flowchart LR
    A[用户/SOC 分析师] -->|可疑 URL| B[Mac 本地<br/>Claude/SDK/curl]
    B -->|HTTPS POST<br/>/v1/scrape| C[GCP 防火墙<br/>IP 白名单]
    C --> D[Ubuntu VM<br/>e2-medium]

    subgraph D[Ubuntu VM - Firecrawl 自托管栈]
        E[api<br/>:3002 对外]
        F[playwright-service<br/>Chromium 渲染]
        G[redis<br/>队列]
        H[rabbitmq<br/>任务分发]
        I[nuq-postgres<br/>状态存储]
        E <--> G
        E <--> H
        E <--> I
        E -->|抓取请求| F
    end

    F -->|HTTP/HTTPS| J[互联网<br/>可疑站点]
    J -->|HTML/JS/重定向| F

    F -->|渲染后内容| E
    E -->|JSON 响应<br/>html+markdown+links| B
    B -->|分析维度引擎| K[钓鱼分析报告]
    K --> A

    style D fill:#e1f5ff
    style K fill:#fff4e1
```

### 数据流详解

```
┌─────────────────┐
│ 用户 Mac        │
│                 │
│ ┌─────────────┐ │   ① POST /v1/scrape
│ │ Claude/curl │─┼─────────────────────────┐
│ └─────────────┘ │                         │
└─────────────────┘                         │
                                            ▼
              ┌─────────────────────────────────────┐
              │ GCP VPC firewall                    │
              │ source = 你 Mac 公网 IP/32          │
              │ TCP 3002                            │
              └──────────────────┬──────────────────┘
                                 │
              ┌──────────────────▼──────────────────┐
              │ Ubuntu VM (e2-medium)               │
              │                                     │
              │  ┌──────────────┐  ② 队列          │
              │  │ Firecrawl API├──────► RabbitMQ  │
              │  │  :3002       │  ③ 任务          │
              │  └──────┬───────┘                  │
              │         │ ④ HTTP 请求 Playwright   │
              │  ┌──────▼───────┐                  │
              │  │ Playwright   │  ⑤ 启动 Chromium │
              │  │ Service      │─────► headless   │
              │  └──────┬───────┘                  │
              │         │ ⑥ HTTP/HTTPS              │
              └─────────┼─────────────────────────┘
                        │
                        ▼
              ┌──────────────────┐
              │ 互联网/可疑站点  │
              │                  │
              │ ⑦ 服务器响应     │
              │ ⑧ JS 执行        │
              │ ⑨ 重定向链       │
              └─────────┬────────┘
                        │
                        ▲（数据反向回流）
                        │
              ⑩ JSON {html, markdown, links, metadata}
                        │
                        ▼
              ┌──────────────────┐
              │ 分析引擎         │
              │ - form action    │
              │ - 输入字段类型   │
              │ - 仿冒域名比对   │
              │ - 紧迫话术匹配   │
              │ - HTML 混淆检测  │
              └─────────┬────────┘
                        │
                        ▼
              ┌──────────────────┐
              │ 钓鱼分析报告     │
              │ (Markdown)       │
              └──────────────────┘
```

---

## 核心原理

### 为什么能识别钓鱼

钓鱼站本质上是 **"骗你以为是 A 站，实际是 B 站"** 的游戏。这种"骗"会在 HTTP/HTML 层留下结构化痕迹：

```mermaid
graph TD
    A[可疑页面 HTML] --> B{结构分析}
    B --> C[form 标签]
    B --> D[input 标签]
    B --> E[script 内容]
    B --> F[文本内容]
    B --> G[资源域名]

    C --> C1[action 属性指向哪？<br/>同源 vs 跨域]
    D --> D1[type=password 存在？<br/>是凭证收集？]
    E --> E1[base64 大块？<br/>eval/setTimeout？]
    F --> F1[紧迫话术？<br/>'urgent/verify/24h']
    G --> G1[CDN/资源域名一致？<br/>vs 临时随机域]

    C1 --> H[风险信号汇总]
    D1 --> H
    E1 --> H
    F1 --> H
    G1 --> H

    H --> I{综合判定}
    I -->|高风险| J[钓鱼站]
    I -->|低风险| K[正常站]
    I -->|模糊| L[需人工复核]
```

### 五大判别信号

| 信号 | 真站表现 | 钓鱼表现 |
|---|---|---|
| **form action 域名** | 同源（相对路径或同主域）| 跨域到 telegram bot/discord webhook/陌生随机域 |
| **input 字段** | password+username 但来自正经登录页 | password+username 但出现在仿冒页 |
| **HTML 体积** | 真品牌站常有完整 SPA / 上 100KB | 钓鱼套件常 50KB+ 含大段 base64/eval 混淆 |
| **紧迫话术** | 无 | "urgent/verify/suspended/24 hours/click here" |
| **`<title>` vs URL** | 一致（Microsoft 365 + login.microsoftonline.com）| `<title>` 写 Microsoft 但 URL 是 random-xyz.com |

### 跨域+重定向追踪

钓鱼常用结构：

```
邮件链接 → bit.ly 短链 → cloaker JS → 真钓鱼页
   (A)        (B)           (C)         (D)
```

每一跳意图不同：
- **A** 看起来正常，绕过邮件网关 URL 检测
- **B** 短链，进一步混淆
- **C** cloaker 检测访问者（机器人/普通用户分流）
- **D** 实际的凭证收集页

工具链通过 Firecrawl 抓取最终落地页 + curl 前置探测 HTTP 重定向链，**还原整条攻击链**。

---

## 技术栈

### 后端（自托管在 VM 上）

| 组件 | 版本 | 作用 |
|---|---|---|
| [Firecrawl](https://github.com/firecrawl/firecrawl) | latest | 主 API 服务（Node.js）|
| [Playwright](https://playwright.dev/) | 内置 | 真浏览器渲染（Chromium）|
| Redis | alpine | 任务队列 |
| RabbitMQ | 3-management | 消息分发 |
| PostgreSQL | nuq-postgres 镜像 | 任务状态持久化 |
| Docker + Docker Compose | 29.5.2 / v5.1.4 | 容器编排 |
| Ubuntu | 24.04/26.04 LTS | OS |

### 前端/客户端

| 组件 | 作用 |
|---|---|
| curl / httpie | 命令行调用 API |
| Python 3 | 分析脚本 `tools/analyze.py` |
| Claude Code | 智能调度 + 自然语言分析 |

### 基础设施

| 组件 | 配置 |
|---|---|
| GCP Compute Engine | e2-medium (2 vCPU / 4GB RAM / 30GB disk) |
| GCP VPC Firewall | IP 白名单（仅你 Mac 公网 IP）|
| SSH 鉴权 | ed25519 公钥 |

---

## 快速开始

### 前提条件

- 一台 Ubuntu 24.04+ VM（≥4GB RAM, ≥30GB 磁盘, x86_64）
- VM 能访问互联网（拉 docker 镜像）
- 本地能 SSH 连接到这台 VM

### 一键部署

```bash
# 在 VM 上执行
curl -fsSL https://raw.githubusercontent.com/jerrymjonetfto/firecrawl/main/deploy/install.sh | bash
```

部署完成后，验证：

```bash
curl http://<VM公网IP>:3002/
# 应返回: {"message":"Firecrawl API","documentation_url":"..."}
```

### 测试一个 URL

```bash
# 在你本机
python3 tools/analyze.py https://news.ycombinator.com/login \
  --endpoint http://<VM公网IP>:3002
```

---

## 详细部署

### Step 1: 准备 VM

**Google Cloud（参考命令）**：

```bash
gcloud compute instances create firecrawl-host \
  --zone=us-central1-a \
  --machine-type=e2-medium \
  --image-family=ubuntu-2404-lts-amd64 \
  --image-project=ubuntu-os-cloud \
  --boot-disk-size=30GB \
  --boot-disk-type=pd-balanced \
  --tags=firecrawl-server
```

**AWS EC2 / Azure / 自有服务器** 同理，规格：≥2 vCPU、≥4GB RAM、≥30GB 磁盘、Ubuntu 24.04+。

### Step 2: 配置防火墙

只放行**你访问的 IP** 到 TCP 3002。

GCP 示例：

```bash
# 拿到你的公网 IP
curl ifconfig.me   # 例如 1.2.3.4

# 创建防火墙规则
gcloud compute firewall-rules create allow-firecrawl-3002 \
  --network=default \
  --source-ranges=1.2.3.4/32 \
  --allow=tcp:3002 \
  --target-tags=firecrawl-server
```

⚠️ **不要开 0.0.0.0/0**，自托管 Firecrawl 默认不强制 API Key，公网暴露 = 任何人都能用你的资源去爬目标站。

### Step 3: SSH 到 VM 并装 Docker

```bash
ssh user@<VM公网IP>

curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER

# 退出重连让 docker 组生效
exit
ssh user@<VM公网IP>
docker --version  # 验证
```

### Step 4: 部署 Firecrawl

```bash
git clone --depth 1 https://github.com/firecrawl/firecrawl.git
cd firecrawl

# 下载本仓库的 override 和 env 模板
curl -O https://raw.githubusercontent.com/jerrymjonetfto/firecrawl/main/deploy/docker-compose.override.yaml
curl https://raw.githubusercontent.com/jerrymjonetfto/firecrawl/main/deploy/.env.example > .env

# 启动
docker compose up -d

# 等 1 分钟，确认 5 个容器都 Up
docker compose ps
```

### Step 5: 冒烟测试

```bash
# 在本地 Mac
curl -X POST http://<VM公网IP>:3002/v1/scrape \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com","formats":["markdown"]}'
```

应该返回 `{"success":true,"data":{"markdown":"Example Domain..."}}`。

---

## 使用方法

### 方式 1：用 Python 分析脚本

```bash
python3 tools/analyze.py https://suspicious-link.com \
  --endpoint http://<VM公网IP>:3002 \
  --output report.md
```

输出结构化报告（参考 `samples/hn-login-analysis.md`）。

### 方式 2：直接调 API

```bash
curl -X POST http://<VM公网IP>:3002/v1/scrape \
  -H "Content-Type: application/json" \
  -d '{
    "url":"https://suspicious-link.com",
    "formats":["html","markdown","links"],
    "headers":{
      "Referer":"https://outlook.live.com/",
      "Accept-Language":"en-US,en;q=0.9"
    }
  }'
```

### 方式 3：通过 Claude Code

把 endpoint 写进 Claude 的 memory，然后：

> *"分析这个 URL：https://xxx.com，看是不是钓鱼"*

Claude 会自动调用 API、跑分析、出报告。

### 重要参数说明

| 参数 | 作用 | 钓鱼分析推荐 |
|---|---|---|
| `formats` | 返回内容类型 | `["html","markdown","links"]`（screenshot 自托管不支持）|
| `headers.Referer` | 模拟来路 | `https://outlook.live.com/`（模拟邮件点击）|
| `headers.User-Agent` | 模拟 UA | 设了但 Sec-CH-UA 会泄露 HeadlessChrome |
| `headers.Accept-Language` | 语言偏好 | 模拟目标受众语言 |

---

## 钓鱼分析方法论

### 流程图

```mermaid
sequenceDiagram
    participant U as 用户
    participant T as analyze.py
    participant F as Firecrawl
    participant P as Playwright
    participant W as 目标站点
    participant E as 分析引擎

    U->>T: analyze.py https://xxx.com
    T->>F: POST /v1/scrape
    F->>P: 启动 headless Chromium
    P->>W: GET https://xxx.com
    W-->>P: HTML + 重定向 + JS
    P-->>F: 渲染后内容
    F-->>T: JSON {html, markdown, links, metadata}
    T->>E: 跑 5 维度分析

    rect rgb(255, 240, 220)
    E->>E: 1. form action 域名比对
    E->>E: 2. input 字段类型识别
    E->>E: 3. HTML 体积/混淆检测
    E->>E: 4. 紧迫话术匹配
    E->>E: 5. 仿冒声明 vs URL 比对
    end

    E-->>T: 风险评分 + 命中证据
    T-->>U: 钓鱼分析报告（Markdown）
```

### 五维度评分表

每个维度独立评分，最终加权得风险等级。

#### 维度 1：form action 域名比对

```python
表单提交目标域名 == 页面域名 ?
  - 是 → +0 分（正常）
  - 否（跨域）→ +30 分
  - action 是 Telegram bot / Discord webhook → +50 分（强信号）
  - action 是 IP 地址 → +40 分
```

#### 维度 2：input 字段识别

```python
存在 type=password ?
  - 是 → 标记为登录页
    存在 type=text/email 用户名？→ 凭证收集结构
    存在 hidden 字段且名字像 token/csrf？→ 正常
    存在多个隐藏字段且值含 base64？→ +20 分（可疑）
```

#### 维度 3：HTML 体积与混淆

```python
HTML 字符数 < 5000 ?
  - 是 + 含登录表单 → 正常（极简登录页）
  - 否 → 检查混淆指标
    eval(...) 数量
    base64 字符串总长
    setTimeout(... , 0) 跳转
  > 阈值 → +25 分
```

#### 维度 4：紧迫话术

```python
正则匹配下列短语（多语言）：
  英文：urgent | verify | suspended | locked | expire | 24 hours
  中文：紧急 | 验证 | 已锁定 | 即将停用 | 立即
  匹配数 × 5 分（封顶 30 分）
```

#### 维度 5：仿冒声明 vs URL

```python
<title> 含已知品牌 ?
  - "Microsoft" / "Google" / "Apple" / "Amazon" / "PayPal" 等
URL 主域 == 该品牌官方主域 ?
  - 不匹配 → +60 分（极强信号）
  - 匹配 → +0 分
```

### 风险等级

| 总分 | 等级 | 建议 |
|---|---|---|
| 0–20 | 🟢 安全 | 可访问 |
| 21–50 | 🟡 可疑 | 不建议访问，人工复核 |
| 51–100 | 🟠 高风险 | 大概率钓鱼，上报 IT |
| 100+ | 🔴 确定钓鱼 | 立即拦截，加入 IOC 库 |

---

## 能力边界与限制

### ✅ 能做到

- 抓取 80% 的中低端钓鱼页（无高级 cloaking）
- 跟随 HTTP/JS 重定向，拿到最终内容
- 自定义 Referer 绕过来路校验
- 完整结构化分析（form/input/script/text）
- 完全本地运行，零额度限制

### ⚠️ 部分能做

- **跳转链溯源**：能拿最终内容，但中间每一跳的 URL 不能从 Firecrawl 直接拿到，需要配合 `curl -IL` 前置探测
- **User-Agent 伪装**：能设 UA 头，但 `Sec-CH-UA` 头会泄露 HeadlessChrome 身份

### ❌ 做不到

- **截图**：自托管阉割了 fire-engine，`screenshot` 格式不可用
- **Actions（click/wait/分步截图）**：同上
- **绕过 Cloudflare / 高级反爬**：约 20% 的精细化钓鱼站会拦
- **检测 geo-cloaking**：要看不同地区返回的内容差异，需配代理

### 替代/补充方案

| 场景 | 建议 |
|---|---|
| 需要截图 | 单独跑一个 [puppeteer 容器](https://github.com/puppeteer/puppeteer/blob/main/docker) |
| 需要绕 Cloudflare | 加 [FlareSolverr](https://github.com/FlareSolverr/FlareSolverr) |
| 需要 geo 多地抓取 | 接代理服务（Bright Data / Oxylabs） |
| 需要 IOC 库交叉验证 | 调 urlscan.io / VirusTotal 公开 API |

---

## 常见问题

### Q: 部署后 API 启动后崩溃（OOM）

**症状**：`docker compose logs api` 看到 `Killed exit code 137`

**原因**：Firecrawl API 容器内启 ~9 个 Node 进程，默认 mem_limit 不够。

**解决**：
1. 用本仓库的 `deploy/docker-compose.override.yaml`（已调好限制）
2. 把 `.env` 里的 `NUM_WORKERS_PER_QUEUE` 改成 1
3. 或者升级 VM 到 8GB RAM（e2-standard-2）

### Q: Mac curl 连不上 VM

**症状**：`curl: (28) Operation timed out`

**可能原因**：
1. Mac 有代理（Clash 等），加 `--noproxy '*'`
2. GCP 防火墙白名单不是当前 IP，跑 `curl ifconfig.me` 看实际出口 IP，更新防火墙
3. 走 IPv6 但 VM 只有 IPv4，curl 加 `-4`

### Q: 抓某个站返回 SCRAPE_ALL_ENGINES_FAILED

**原因**：目标站反爬（Cloudflare、Akamai bot manager 等）

**解决**：
1. 加更逼真的 headers（完整浏览器头）
2. 加代理
3. 接受这个站抓不下来（约 20% 高端站点）

### Q: 自托管能抓 banking/Microsoft 这种站吗

**通常不能**。它们有完整的反爬体系。但如果你只是想分析仿冒 Microsoft 的**钓鱼站**（不是 Microsoft 真站），通常能抓——钓鱼站没钱上反爬。

---

## 运维手册

### 日常监控

```bash
ssh user@<VM公网IP>
cd ~/firecrawl

# 查容器状态
docker compose ps

# 查内存
docker stats --no-stream

# 查最近日志
docker compose logs api --tail 50
docker compose logs playwright-service --tail 50
```

### 重启服务

```bash
# 只重启 API
docker compose restart api

# 全栈重启
docker compose down && docker compose up -d
```

### 更新 Firecrawl

```bash
cd ~/firecrawl
git pull
docker compose pull   # 拉最新镜像
docker compose up -d  # 重启
```

### 日志轮转

`docker-compose.yaml` 已配置 `max-size: 10m max-file: 3`，无需额外维护。

### 备份与恢复

主要状态在 PostgreSQL 容器里，但因为我们只用 Firecrawl 做即时分析，**任务结果不需要持久化**，所以无需备份。

如果你扩展了功能要持久化，加：

```yaml
nuq-postgres:
  volumes:
    - ./pg-data:/var/lib/postgresql/data
```

---

## 成本估算

### 单纯运行 Firecrawl（GCP us-central1-a）

| 项目 | 月费 |
|---|---|
| e2-medium VM（24×7）| ~$25 |
| 30GB pd-balanced 磁盘 | ~$1.2 |
| 出网流量（抓 1000 URL 约 1-3GB）| ~$0.4 |
| **合计** | **~$27/月** |

### 对比云端 Firecrawl

| 方案 | 价格 | 适用 |
|---|---|---|
| Firecrawl 云端 Free | 500 次/月 | 偶尔用 |
| Firecrawl 云端 Hobby | $16/月 / 3000 次 | 轻度 |
| Firecrawl 云端 Standard | $83/月 / 100k 次 | 团队 |
| **自托管** | **$27/月 / 无限**（受 VM 性能）| **重度个人/小团队** |

> 重度用户（每月抓取 >10000 次）自托管显著划算。

---

## 贡献

欢迎 PR！特别需要：

- 更多分析维度（如 favicon hash 比对仿冒）
- 接入更多威胁情报源（PhishTank/OpenPhish 等）
- 跨平台部署脚本（AWS/Azure/自建）
- Web UI

---

## 致谢

- [Firecrawl](https://github.com/firecrawl/firecrawl) — 强大的爬虫框架
- [Playwright](https://playwright.dev/) — 真浏览器渲染引擎

---

## License

MIT
