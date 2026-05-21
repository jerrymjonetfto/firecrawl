#!/usr/bin/env bash
# Firecrawl 自托管一键部署脚本
# 用法：在目标 Ubuntu VM 上执行
#   curl -fsSL https://raw.githubusercontent.com/jerrymjonetfto/firecrawl/main/deploy/install.sh | bash
#
# 前提：
#   - Ubuntu 24.04+ (x86_64)
#   - ≥4 GB RAM
#   - ≥30 GB 磁盘
#   - 当前用户在 sudo 组

set -euo pipefail

# ===== 颜色输出 =====
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log()  { echo -e "${BLUE}[*]${NC} $*"; }
ok()   { echo -e "${GREEN}[✓]${NC} $*"; }
warn() { echo -e "${YELLOW}[!]${NC} $*"; }
err()  { echo -e "${RED}[✗]${NC} $*" >&2; }

# ===== 预检 =====
log "环境预检..."

if [[ "$(uname -m)" != "x86_64" ]]; then
  err "需要 x86_64 架构，当前: $(uname -m)"
  exit 1
fi

TOTAL_MEM_KB=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
TOTAL_MEM_GB=$((TOTAL_MEM_KB / 1024 / 1024))
if (( TOTAL_MEM_GB < 4 )); then
  warn "RAM 仅 ${TOTAL_MEM_GB}GB，推荐 ≥4GB（可能 OOM）"
fi

FREE_DISK_GB=$(df -BG / | awk 'NR==2 {gsub("G","",$4); print $4}')
if (( FREE_DISK_GB < 15 )); then
  err "磁盘剩余 ${FREE_DISK_GB}GB，至少需 15GB"
  exit 1
fi

ok "环境 OK（RAM ${TOTAL_MEM_GB}GB / 磁盘剩 ${FREE_DISK_GB}GB）"

# ===== 装 Docker =====
if ! command -v docker &>/dev/null; then
  log "安装 Docker..."
  curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
  sudo sh /tmp/get-docker.sh
  sudo usermod -aG docker "$USER"
  ok "Docker 已装：$(docker --version)"
  warn "你需要重新登录 shell 让 docker 组生效，或者本脚本剩下用 sudo 跑 docker"
else
  ok "Docker 已装：$(docker --version)"
fi

# 后续 docker 命令统一加 sudo（兼容当前 session 还没生效组）
DOCKER="sudo docker"

# ===== 拉 Firecrawl 源码 =====
INSTALL_DIR="$HOME/firecrawl"
if [[ -d "$INSTALL_DIR" ]]; then
  warn "$INSTALL_DIR 已存在，跳过 clone"
else
  log "Clone Firecrawl 到 $INSTALL_DIR..."
  git clone --depth 1 https://github.com/firecrawl/firecrawl.git "$INSTALL_DIR"
  ok "Clone 完成"
fi

cd "$INSTALL_DIR"

# ===== 下载本仓库的 override 和 env =====
log "下载本仓库的部署配置..."
REPO_RAW="https://raw.githubusercontent.com/jerrymjonetfto/firecrawl/main/deploy"

curl -fsSL "$REPO_RAW/docker-compose.override.yaml" -o docker-compose.override.yaml
ok "已写入 docker-compose.override.yaml"

if [[ -f .env ]]; then
  warn ".env 已存在，跳过覆盖"
else
  curl -fsSL "$REPO_RAW/.env.example" -o .env
  ok "已写入 .env"
fi

# ===== 启动栈 =====
log "拉镜像 + 启动栈（首次可能 5-10 分钟）..."
$DOCKER compose up -d

log "等服务就绪（最多 2 分钟）..."
for i in $(seq 1 24); do
  if curl -fs http://localhost:3002/ &>/dev/null; then
    ok "Firecrawl API 已上线：http://localhost:3002/"
    break
  fi
  sleep 5
done

# 最终验证
log "冒烟测试..."
RESULT=$(curl -s -m 30 -X POST http://localhost:3002/v1/scrape \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com","formats":["markdown"]}')

if echo "$RESULT" | grep -q '"success":true'; then
  ok "✅ 部署成功！"
  echo ""
  echo "============================================"
  echo "  Firecrawl 自托管已就绪"
  echo "  API 端点（VM 内）: http://localhost:3002"
  echo "  对外端点          : http://$(curl -s ifconfig.me):3002"
  echo "============================================"
  echo ""
  echo "下一步："
  echo "  1. 在云防火墙放行 TCP 3002，仅允许你的 IP"
  echo "  2. 在你本机测试: curl http://<本VM公网IP>:3002/"
  echo "  3. 用分析脚本: python3 tools/analyze.py <url>"
else
  err "冒烟测试失败"
  echo "$RESULT" | head -c 500
  exit 1
fi
