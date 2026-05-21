# 样本报告

本目录存放 `tools/analyze.py` 的真实运行输出，用于演示工具识别能力。

## 📄 报告列表

### [01-baseline-example.com.md](./01-baseline-example.com.md)
- 🟢 安全（0 分）
- 目标：`https://example.com`
- 用途：**基线**——非登录页、无可疑信号，工具应判定为安全

### [02-synthetic-phishing.md](./02-synthetic-phishing.md)
- 🔴 确定钓鱼（170 分）
- 目标：手工合成的钓鱼页（hosted on GitHub Gist）
- 用途：**正向用例**——演示工具识别钓鱼的所有维度
- 触发的信号：
  - form action 跨域指向 Telegram bot API（+80）
  - title 仿冒 Microsoft，URL 域不匹配（+60）
  - 6 处紧迫话术（+30）

## 🧪 如何复现

```bash
# 工具脚本
python3 ../tools/analyze.py <URL> --endpoint http://<你的Firecrawl>:3002 -o report.md
```

## ⚠️ 合成钓鱼样本来源

`02-synthetic-phishing.md` 分析的目标是我们**手工构造**的 HTML，托管在 GitHub Gist：
- HTML 源码：https://gist.github.com/jerrymjonetfto/3c1d6c2126fba18634d52a6776948def

这不是真实钓鱼，仅用于演示。HTML 包含的所有"钓鱼特征"（Telegram bot action、紧迫话术、品牌仿冒）都是教学性质的合成内容，不会真的窃取任何信息（Telegram bot ID 是无效的）。
