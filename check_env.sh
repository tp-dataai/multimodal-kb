#!/bin/bash
# check_env.sh - 检查企业多模态知识库项目所有依赖

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[0;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "\n${BLUE}🔍 企业多模态知识库环境检查${NC}"
echo "=========================================="

# 1. 检查操作系统
echo -e "\n${BLUE}▶ 操作系统${NC}"
OS=$(lsb_release -d | cut -f2)
echo -e "  OS: $OS"

# 2. 检查 Python
echo -e "\n${BLUE}▶ Python${NC}"
if command -v python3 &> /dev/null; then
    PY_VER=$(python3 --version)
    echo -e "  ${GREEN}✅${NC} $PY_VER"
    PY_INSTALLED=true
else
    echo -e "  ${RED}❌${NC} Python3 未安装"
    PY_INSTALLED=false
fi

# 3. 检查 pip
echo -e "\n${BLUE}▶ pip${NC}"
if command -v pip3 &> /dev/null; then
    PIP_VER=$(pip3 --version | awk '{print $2}')
    echo -e "  ${GREEN}✅${NC} pip $PIP_VER"
    PIP_INSTALLED=true
else
    echo -e "  ${RED}❌${NC} pip3 未安装"
    PIP_INSTALLED=false
fi

# 4. 检查 Docker
echo -e "\n${BLUE}▶ Docker${NC}"
if command -v docker &> /dev/null; then
    DOCKER_VER=$(docker --version | awk '{print $3}' | sed 's/,//')
    echo -e "  ${GREEN}✅${NC} Docker $DOCKER_VER"
    DOCKER_INSTALLED=true
else
    echo -e "  ${RED}❌${NC} Docker 未安装"
    DOCKER_INSTALLED=false
fi

# 5. 检查 Docker Compose (v2)
echo -e "\n${BLUE}▶ Docker Compose${NC}"
if docker compose version &> /dev/null; then
    COMPOSE_VER=$(docker compose version | awk '{print $4}')
    echo -e "  ${GREEN}✅${NC} Docker Compose $COMPOSE_VER"
    COMPOSE_INSTALLED=true
else
    echo -e "  ${RED}❌${NC} Docker Compose 未安装"
    COMPOSE_INSTALLED=false
fi

# 6. 检查 Docker 服务是否运行
echo -e "\n${BLUE}▶ Docker 服务${NC}"
if docker ps &> /dev/null; then
    echo -e "  ${GREEN}✅${NC} Docker 服务正在运行"
    DOCKER_RUNNING=true
else
    echo -e "  ${RED}❌${NC} Docker 服务未运行 (或权限不足)"
    DOCKER_RUNNING=false
fi

# 7. 检查 FFmpeg
echo -e "\n${BLUE}▶ FFmpeg${NC}"
if command -v ffmpeg &> /dev/null; then
    FFMPEG_VER=$(ffmpeg -version | head -n1 | awk '{print $3}')
    echo -e "  ${GREEN}✅${NC} FFmpeg $FFMPEG_VER"
    FFMPEG_INSTALLED=true
else
    echo -e "  ${RED}❌${NC} FFmpeg 未安装"
    FFMPEG_INSTALLED=false
fi

# 8. 检查 Python 依赖包
echo -e "\n${BLUE}▶ Python 依赖包${NC}"
if [ "$PIP_INSTALLED" = true ]; then
    PKGS=("fastapi" "uvicorn" "psycopg2-binary" "pgvector" "sentence-transformers" "pymilvus" "boto3" "redis" "prometheus-client" "python-multipart" "openai-whisper" "pillow")
    MISSING_PKGS=()
    for pkg in "${PKGS[@]}"; do
        if pip3 show "$pkg" &> /dev/null; then
            echo -e "  ${GREEN}✅${NC} $pkg"
        else
            echo -e "  ${RED}❌${NC} $pkg"
            MISSING_PKGS+=("$pkg")
        fi
    done
else
    echo -e "  ${YELLOW}⚠️${NC} pip3 未安装，无法检查 Python 包"
    MISSING_PKGS=()
fi

# 9. 汇总
echo -e "\n${BLUE}==========================================${NC}"
echo -e "${BLUE}📊 检查结果汇总${NC}"

ALL_OK=true
[ "$PY_INSTALLED" = true ] && echo -e "  Python: ${GREEN}✅${NC}" || { echo -e "  Python: ${RED}❌${NC}"; ALL_OK=false; }
[ "$PIP_INSTALLED" = true ] && echo -e "  pip: ${GREEN}✅${NC}" || { echo -e "  pip: ${RED}❌${NC}"; ALL_OK=false; }
[ "$DOCKER_INSTALLED" = true ] && echo -e "  Docker: ${GREEN}✅${NC}" || { echo -e "  Docker: ${RED}❌${NC}"; ALL_OK=false; }
[ "$COMPOSE_INSTALLED" = true ] && echo -e "  Docker Compose: ${GREEN}✅${NC}" || { echo -e "  Docker Compose: ${RED}❌${NC}"; ALL_OK=false; }
[ "$DOCKER_RUNNING" = true ] && echo -e "  Docker 服务: ${GREEN}✅${NC}" || { echo -e "  Docker 服务: ${RED}❌${NC}"; ALL_OK=false; }
[ "$FFMPEG_INSTALLED" = true ] && echo -e "  FFmpeg: ${GREEN}✅${NC}" || { echo -e "  FFmpeg: ${RED}❌${NC}"; ALL_OK=false; }

if [ ${#MISSING_PKGS[@]} -eq 0 ]; then
    echo -e "  Python 包: ${GREEN}✅${NC} (全部已安装)"
else
    echo -e "  Python 包: ${RED}❌${NC} 缺失 ${#MISSING_PKGS[@]} 个"
    ALL_OK=false
fi

echo ""

if [ "$ALL_OK" = true ]; then
    echo -e "${GREEN}🎉 所有依赖已就绪，可以开始开发！${NC}"
else
    echo -e "${YELLOW}⚠️  部分依赖缺失，请运行安装脚本 setup_env.sh 完成安装。${NC}"
fi