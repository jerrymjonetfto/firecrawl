#!/usr/bin/env python3
"""
URL 钓鱼分析工具 — 基于自托管 Firecrawl

用法：
    python3 analyze.py <URL> [--endpoint http://host:3002] [--output report.md]

输出：
    Markdown 格式的钓鱼分析报告，含 5 个维度评分。
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

# ===== 五维度阈值与权重 =====

# 维度 5：已知品牌关键字 → 官方主域
KNOWN_BRANDS = {
    "microsoft": ["microsoft.com", "live.com", "microsoftonline.com", "office.com", "msft.net"],
    "office365": ["microsoft.com", "office.com", "microsoftonline.com"],
    "google": ["google.com", "gmail.com", "googleusercontent.com"],
    "apple": ["apple.com", "icloud.com"],
    "amazon": ["amazon.com", "amazon.co.uk", "amazon.de"],
    "paypal": ["paypal.com", "paypalobjects.com"],
    "facebook": ["facebook.com", "fb.com", "messenger.com"],
    "instagram": ["instagram.com"],
    "linkedin": ["linkedin.com"],
    "netflix": ["netflix.com"],
    "dhl": ["dhl.com", "dhl.de"],
    "fedex": ["fedex.com"],
    "ups": ["ups.com"],
    "chase": ["chase.com", "jpmorgan.com"],
    "wellsfargo": ["wellsfargo.com"],
}

# 维度 4：紧迫话术（多语言）
URGENT_PATTERNS = [
    # 英文
    r"\burgent\b", r"\bverify\b", r"\bsuspended\b", r"\blocked\b",
    r"\bexpir\w*\b", r"24\s*hours", r"click here", r"act now",
    r"immediate", r"limited time",
    # 中文
    r"紧急", r"验证", r"已锁定", r"即将停用", r"立即", r"24\s*小时",
    r"账户异常", r"安全警告",
]


def fetch(endpoint: str, url: str, timeout: int = 90) -> dict:
    """调 Firecrawl /v1/scrape 抓取 URL，返回 JSON dict。"""
    payload = {
        "url": url,
        "formats": ["html", "markdown", "links"],
        "headers": {
            "Referer": "https://outlook.live.com/",
            "Accept-Language": "en-US,en;q=0.9",
        },
    }
    req = Request(
        f"{endpoint.rstrip('/')}/v1/scrape",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


# ===== 五个分析维度 =====

def analyze_form_actions(html: str, page_domain: str) -> tuple[int, list[str]]:
    """维度 1：form action 域名比对。"""
    score = 0
    evidence = []
    actions = re.findall(r"<form[^>]*action=[\"']([^\"']+)", html, re.IGNORECASE)
    for a in actions:
        if a.startswith("/") or a == "":
            evidence.append(f"form action 同源相对路径: '{a}' ✓")
            continue
        if not a.startswith("http"):
            evidence.append(f"form action 非 URL: '{a}'")
            continue
        action_domain = urlparse(a).netloc
        if not action_domain or action_domain.endswith(page_domain):
            evidence.append(f"form action 同源: {action_domain} ✓")
            continue
        # 跨域
        score += 30
        evidence.append(f"⚠️ form action 跨域: {action_domain} (+30)")
        # 高风险目标
        suspicious_endpoints = [
            ("t.me", 50, "Telegram"),
            ("api.telegram.org", 50, "Telegram bot API"),
            ("discord.com/api/webhook", 50, "Discord webhook"),
            ("hooks.slack.com", 30, "Slack webhook"),
        ]
        for needle, extra, label in suspicious_endpoints:
            if needle in a:
                score += extra
                evidence.append(f"🚨 form action 指向 {label} (+{extra})")
                break
        # IP 地址直接 action
        if re.match(r"^\d+\.\d+\.\d+\.\d+", action_domain):
            score += 40
            evidence.append(f"🚨 form action 指向裸 IP: {action_domain} (+40)")

    if not actions:
        evidence.append("未发现 <form> 标签")
    return score, evidence


def analyze_input_fields(html: str) -> tuple[int, list[str]]:
    """维度 2：input 字段识别凭证收集。"""
    score = 0
    evidence = []

    has_password = bool(re.search(r'<input[^>]*type=["\']password["\']', html, re.IGNORECASE))
    text_inputs = len(re.findall(r'<input[^>]*type=["\'](?:text|email)["\']', html, re.IGNORECASE))
    hidden_inputs = re.findall(r'<input[^>]*type=["\']hidden["\'][^>]*>', html, re.IGNORECASE)

    if has_password:
        evidence.append(f"✓ 含密码字段（凭证收集表单）")
        if text_inputs > 0:
            evidence.append(f"  + {text_inputs} 个文本/邮箱输入框（典型登录页结构）")

        # 隐藏字段含 base64 / 长字符串
        suspicious_hidden = 0
        for h in hidden_inputs:
            v = re.search(r'value=["\']([^"\']+)', h)
            if v and len(v.group(1)) > 100 and re.match(r"^[A-Za-z0-9+/=]{100,}", v.group(1)):
                suspicious_hidden += 1
        if suspicious_hidden:
            score += 20
            evidence.append(f"⚠️ {suspicious_hidden} 个隐藏字段含长 base64 串 (+20)")
    else:
        evidence.append("未发现密码字段（非登录页）")

    return score, evidence


def analyze_html_obfuscation(html: str) -> tuple[int, list[str]]:
    """维度 3：HTML 体积与混淆检测。"""
    score = 0
    evidence = []
    size = len(html)
    evidence.append(f"HTML 大小: {size:,} 字符")

    # eval() 出现次数
    eval_count = len(re.findall(r"\beval\s*\(", html))
    if eval_count > 0:
        score += min(eval_count * 5, 20)
        evidence.append(f"⚠️ eval() 出现 {eval_count} 次 (+{min(eval_count*5,20)})")

    # 长 base64 字符串（> 500 chars）
    long_b64 = re.findall(r"[A-Za-z0-9+/=]{500,}", html)
    if long_b64:
        score += min(len(long_b64) * 5, 15)
        evidence.append(f"⚠️ {len(long_b64)} 段长 base64 字符串 (+{min(len(long_b64)*5,15)})")

    # setTimeout 跳转
    if re.search(r"setTimeout\s*\([^,]+,\s*0\s*\)", html):
        score += 10
        evidence.append("⚠️ setTimeout(...,0) 即时跳转 (+10)")

    # window.location 跳转
    redirects = len(re.findall(r"(?:window\.)?location(?:\.href)?\s*=\s*['\"]https?://", html))
    if redirects > 0:
        evidence.append(f"  发现 {redirects} 个 JS 重定向语句（非加分项，仅记录）")

    return score, evidence


def analyze_urgency(markdown: str) -> tuple[int, list[str]]:
    """维度 4：紧迫话术检测。"""
    score = 0
    evidence = []
    hits = []
    md_lower = markdown.lower()
    for pat in URGENT_PATTERNS:
        if re.search(pat, md_lower, re.IGNORECASE):
            hits.append(pat)

    if hits:
        score = min(len(hits) * 5, 30)
        evidence.append(f"⚠️ 命中 {len(hits)} 个紧迫话术: {hits[:5]} (+{score})")
    else:
        evidence.append("✓ 无紧迫话术")

    return score, evidence


def analyze_brand_mismatch(html: str, page_url: str, title: str) -> tuple[int, list[str]]:
    """维度 5：title/正文 仿冒声明 vs 实际 URL 主域。"""
    score = 0
    evidence = []
    page_domain = urlparse(page_url).netloc.lower()
    title_lower = (title or "").lower()

    # 取主域（去 subdomain）
    main_domain = ".".join(page_domain.split(".")[-2:])

    for brand_kw, official_domains in KNOWN_BRANDS.items():
        if brand_kw in title_lower:
            on_brand = any(od in page_domain for od in official_domains)
            if on_brand:
                evidence.append(f"✓ <title> 含品牌 '{brand_kw}'，URL 主域匹配官方")
            else:
                score += 60
                evidence.append(
                    f"🚨 <title> 仿冒 '{brand_kw}'，但 URL 主域 '{main_domain}' "
                    f"不属于该品牌 (+60)"
                )
            break
    else:
        evidence.append("title 未匹配已知品牌仿冒名单")

    return score, evidence


# ===== 报告生成 =====

def grade(total: int) -> str:
    if total <= 20:  return "🟢 安全（0-20）"
    if total <= 50:  return "🟡 可疑，建议人工复核（21-50）"
    if total <= 100: return "🟠 高风险，大概率钓鱼（51-100）"
    return "🔴 确定钓鱼（100+）"


def render_report(url: str, scrape_data: dict, scores: dict, evidences: dict, endpoint: str) -> str:
    meta = scrape_data.get("metadata", {})
    html = scrape_data.get("html", "")
    md = scrape_data.get("markdown", "")
    links = scrape_data.get("links", [])
    total = sum(scores.values())

    return f"""# 钓鱼分析报告

> 生成时间：{datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")}
> 分析引擎：自托管 Firecrawl @ `{endpoint}`

## 📊 总评

| 项目 | 值 |
|---|---|
| **目标 URL** | `{url}` |
| **最终 URL** | `{meta.get('url') or url}` |
| **HTTP 状态** | {meta.get('statusCode', 'N/A')} |
| **页面标题** | {meta.get('title', '(无)')} |
| **HTML 大小** | {len(html):,} 字符 |
| **Markdown 大小** | {len(md):,} 字符 |
| **链接数** | {len(links)} |
| **风险总分** | **{total}** |
| **风险等级** | **{grade(total)}** |

## 🔬 五维度详细评分

### 维度 1：form action 域名（{scores['form_actions']} 分）

{chr(10).join(f"- {e}" for e in evidences['form_actions'])}

### 维度 2：input 字段识别（{scores['input_fields']} 分）

{chr(10).join(f"- {e}" for e in evidences['input_fields'])}

### 维度 3：HTML 体积与混淆（{scores['html_obfuscation']} 分）

{chr(10).join(f"- {e}" for e in evidences['html_obfuscation'])}

### 维度 4：紧迫话术（{scores['urgency']} 分）

{chr(10).join(f"- {e}" for e in evidences['urgency'])}

### 维度 5：品牌仿冒声明 vs URL（{scores['brand_mismatch']} 分）

{chr(10).join(f"- {e}" for e in evidences['brand_mismatch'])}

## 🔗 出站链接抽样（前 20）

{chr(10).join(f"- {l}" for l in links[:20]) if links else "（无）"}

## 📝 页面 Markdown 摘要（前 800 字）

```
{md[:800]}
```
"""


# ===== Main =====

def main():
    parser = argparse.ArgumentParser(description="URL 钓鱼分析工具（基于自托管 Firecrawl）")
    parser.add_argument("url", help="要分析的 URL")
    parser.add_argument("--endpoint", default="http://localhost:3002",
                        help="Firecrawl API endpoint（默认 http://localhost:3002）")
    parser.add_argument("--output", "-o", help="输出报告到文件（默认 stdout）")
    args = parser.parse_args()

    print(f"[*] 调用 Firecrawl 抓取: {args.url}", file=sys.stderr)
    try:
        resp = fetch(args.endpoint, args.url)
    except (HTTPError, URLError) as e:
        print(f"[✗] API 调用失败: {e}", file=sys.stderr)
        sys.exit(1)

    if not resp.get("success"):
        print(f"[✗] 抓取失败: {resp.get('error', 'unknown')}", file=sys.stderr)
        sys.exit(1)

    data = resp["data"]
    html = data.get("html", "")
    md = data.get("markdown", "")
    meta = data.get("metadata", {})

    page_domain = urlparse(args.url).netloc.lower()

    print("[*] 跑五维度分析...", file=sys.stderr)
    scores, evidences = {}, {}

    scores["form_actions"], evidences["form_actions"] = analyze_form_actions(html, page_domain)
    scores["input_fields"], evidences["input_fields"] = analyze_input_fields(html)
    scores["html_obfuscation"], evidences["html_obfuscation"] = analyze_html_obfuscation(html)
    scores["urgency"], evidences["urgency"] = analyze_urgency(md)
    scores["brand_mismatch"], evidences["brand_mismatch"] = analyze_brand_mismatch(
        html, args.url, meta.get("title", "")
    )

    report = render_report(args.url, data, scores, evidences, args.endpoint)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"[✓] 报告已写入: {args.output}", file=sys.stderr)
    else:
        print(report)

    total = sum(scores.values())
    print(f"\n[✓] 总分: {total} — {grade(total)}", file=sys.stderr)
    sys.exit(0 if total <= 50 else 1)


if __name__ == "__main__":
    main()
