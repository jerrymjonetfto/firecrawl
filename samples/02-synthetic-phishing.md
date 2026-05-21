# 钓鱼分析报告

> 生成时间：2026-05-21 05:30:03 UTC
> 分析引擎：自托管 Firecrawl @ `http://34.171.86.190:3002`

## 📊 总评

| 项目 | 值 |
|---|---|
| **目标 URL** | `https://gist.githubusercontent.com/jerrymjonetfto/3c1d6c2126fba18634d52a6776948def/raw/synthetic_phish.html` |
| **最终 URL** | `https://gist.githubusercontent.com/jerrymjonetfto/3c1d6c2126fba18634d52a6776948def/raw/synthetic_phish.html` |
| **HTTP 状态** | 200 |
| **页面标题** | Microsoft 365 - Sign In |
| **HTML 大小** | 880 字符 |
| **Markdown 大小** | 189 字符 |
| **链接数** | 0 |
| **风险总分** | **170** |
| **风险等级** | **🔴 确定钓鱼（100+）** |

## 🔬 五维度详细评分

### 维度 1：form action 域名（80 分）

- ⚠️ form action 跨域: api.telegram.org (+30)
- 🚨 form action 指向 Telegram bot API (+50)

### 维度 2：input 字段识别（0 分）

- ✓ 含密码字段（凭证收集表单）
-   + 1 个文本/邮箱输入框（典型登录页结构）

### 维度 3：HTML 体积与混淆（0 分）

- HTML 大小: 880 字符

### 维度 4：紧迫话术（30 分）

- ⚠️ 命中 6 个紧迫话术: ['\\burgent\\b', '\\bverify\\b', '\\bsuspended\\b', '24\\s*hours', 'click here'] (+30)

### 维度 5：品牌仿冒声明 vs URL（60 分）

- 🚨 <title> 仿冒 'microsoft'，但 URL 主域 'githubusercontent.com' 不属于该品牌 (+60)

## 🔗 出站链接抽样（前 20）

（无）

## 📝 页面 Markdown 摘要（前 800 字）

```
![Microsoft](https://c.s-microsoft.com/favicon.ico)

Sign in
-------

⚠️ URGENT: Your account will be suspended in 24 hours unless you verify immediately. Click here to verify.

    Sign in
```
