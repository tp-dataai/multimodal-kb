#!/bin/bash
# setup_env.sh - 自动化安装脚本（含虚拟环境管理）

set -e  # 遇到错误立即退出

GREEN='\033[0;32m'
YELLOW='\033[0;33m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${BLUE}🚀 开始安装企业多模态知识库环境依赖...${NC}"

# ============================================
# 1. 检查系统级依赖（Python / Docker / FFmpeg）
# ============================================
echo -e "\n${YELLOW}▶ 检查系统级依赖...${NC}"

# 检查 Python3
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}❌ Python3 未安装，请先安装。${NC}"
    exit 1
fi

# 检查 Docker
if ! command -v docker &> /dev/null; then
    echo -e "${RED}❌ Docker 未安装，请先安装。${NC}"
    exit 1
fi

# 检查 FFmpeg
if ! command -v ffmpeg &> /dev/null; then
    echo -e "${YELLOW}⚠️  FFmpeg 未安装，将自动安装...${NC}"
    sudo apt update
    sudo apt install -y ffmpeg
fi

echo -e "${GREEN}✅ 系统级依赖检查通过。${NC}"

# ============================================
# 2. 创建并激活虚拟环境
# ============================================
echo -e "\n${YELLOW}▶ 创建虚拟环境...${NC}"

if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo -e "${GREEN}✅ 虚拟环境已创建。${NC}"
else
    echo -e "${GREEN}✅ 虚拟环境已存在，直接使用。${NC}"
fi

# 激活虚拟环境（注意：必须 source，不能直接执行）
source venv/bin/activate

# 验证激活状态
if [ "$VIRTUAL_ENV" != "" ]; then
    echo -e "${GREEN}✅ 虚拟环境已激活: $VIRTUAL_ENV${NC}"
else
    echo -e "${RED}❌ 虚拟环境激活失败。${NC}"
    exit 1
fi

# ============================================
# 3. 安装 Python 依赖包
# ============================================
echo -e "\n${YELLOW}▶ 升级 pip 并安装 Python 依赖包...${NC}"
pip install --upgrade pip

# 核心包列表（按需添加/删除）
PACKAGES=(
    fastapi
    uvicorn
    psycopg2-binary
    pgvector
    sentence-transformers
    pymilvus
    boto3
    redis
    prometheus-client
    python-multipart
    openai-whisper
    pillow
)

for pkg in "${PACKAGES[@]}"; do
    echo -e "${YELLOW}  → 安装 $pkg ...${NC}"
    pip install "$pkg"
done

# ============================================
# 4. 验证安装
# ============================================
echo -e "\n${YELLOW}▶ 验证关键包导入...${NC}"
python3 -c "
import fastapi, uvicorn, psycopg2, pgvector, sentence_transformers, pymilvus, boto3, redis, prometheus_client, whisper, PIL
print('✅ 所有核心包导入成功！')
" || { echo -e "${RED}❌ 验证失败，请检查安装日志。${NC}"; exit 1; }

# ============================================
# 5. 完成输出（保持虚拟环境激活，不退出）
# ============================================
echo -e "\n${GREEN}✅ 所有依赖已安装完成！${NC}"
echo -e "${BLUE}💡 当前环境：虚拟环境已激活 (venv)${NC}"
echo -e "${BLUE}💡 如需退出虚拟环境，请执行: ${YELLOW}deactivate${NC}"
echo -e "${BLUE}💡 如需重新激活，请执行: ${YELLOW}source venv/bin/activate${NC}"