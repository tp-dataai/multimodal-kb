#!/usr/bin/env python3
# src/minio_listener.py
# MinIO 增量文件监听服务（独立运行，配置硬编码）
# 启动命令：python src/minio_listener.py
import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
import sys
import time
import json
import hashlib
import tempfile
import signal
import logging
from datetime import datetime
from typing import Dict, Any, Optional, Set

import redis
from minio import Minio
from pymilvus import connections, Collection, utility
from sentence_transformers import SentenceTransformer
from PIL import Image

# ========== 硬编码配置 ==========
# MinIO
MINIO_ENDPOINT = "172.19.0.2:9000"
MINIO_ACCESS_KEY = "minioadmin"
MINIO_SECRET_KEY = "minioadmin123"
MINIO_BUCKET = "knowledge-base"
MINIO_SECURE = False

# Milvus
MILVUS_HOST = "172.19.0.5"
MILVUS_PORT = 19530
MILVUS_COLLECTION = "multimodal_kb"

# Redis
REDIS_HOST = "172.19.0.3"
REDIS_PORT = 6379
REDIS_DB = 0
CHECKPOINT_KEY = "minio_listener_processed"

# 模型
TEXT_MODEL = "all-MiniLM-L6-v2"
CLIP_MODEL = "clip-ViT-B-32"

# 监听间隔（秒）
CHECK_INTERVAL = 10

# ========== 日志配置 ==========
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ========== 全局运行标志 ==========
running = True

def signal_handler(sig, frame):
    global running
    logger.info("收到停止信号，正在退出...")
    running = False

signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)

# ========== 初始化客户端 ==========
# MinIO
minio_client = Minio(
    MINIO_ENDPOINT,
    access_key=MINIO_ACCESS_KEY,
    secret_key=MINIO_SECRET_KEY,
    secure=MINIO_SECURE
)

# Redis
redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    db=REDIS_DB,
    decode_responses=True
)

# Milvus
connections.connect(alias="default", host=MILVUS_HOST, port=MILVUS_PORT)
logger.info(f"Milvus 连接成功: {MILVUS_HOST}:{MILVUS_PORT}")

if not utility.has_collection(MILVUS_COLLECTION):
    logger.error(f"Collection '{MILVUS_COLLECTION}' 不存在，请先运行初始化脚本。")
    sys.exit(1)

collection = Collection(MILVUS_COLLECTION)
collection.load()
logger.info(f"Collection '{MILVUS_COLLECTION}' 已加载，当前记录数: {collection.num_entities}")

# ========== 加载 AI 模型 ==========
logger.info("正在加载文本Embedding模型...")
text_model = SentenceTransformer(TEXT_MODEL)
logger.info("正在加载CLIP模型...")
clip_model = SentenceTransformer(CLIP_MODEL)
logger.info("所有模型加载完成！")

# ========== 辅助函数 ==========
def compute_file_hash(file_content: bytes) -> str:
    return hashlib.sha256(file_content).hexdigest()

def encode_text(text: str) -> list:
    return text_model.encode(text).tolist()

def encode_image(image_path: str) -> list:
    img = Image.open(image_path).convert('RGB')
    return clip_model.encode(img).tolist()

def get_asset_type(file_name: str) -> str:
    ext = os.path.splitext(file_name)[1].lower()
    image_exts = [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff"]
    if ext in image_exts:
        return "image"
    return "document"

def extract_text_from_file(file_content: bytes, file_name: str) -> str:
    """从文件中提取文本（仅支持纯文本、PDF、Word）"""
    ext = os.path.splitext(file_name)[1].lower()
    if ext in [".txt", ".md", ".csv", ".json", ".xml", ".py", ".js", ".html"]:
        try:
            return file_content.decode("utf-8")[:5000]
        except:
            return file_name
    elif ext == ".pdf":
        try:
            import PyPDF2
            from io import BytesIO
            reader = PyPDF2.PdfReader(BytesIO(file_content))
            text = ""
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text
            return text[:5000] if text else file_name
        except ImportError:
            logger.warning("PyPDF2 未安装，无法解析 PDF")
            return file_name
        except:
            return file_name
    elif ext in [".docx", ".doc"]:
        try:
            from docx import Document
            from io import BytesIO
            doc = Document(BytesIO(file_content))
            text = "\n".join([p.text for p in doc.paragraphs])
            return text[:5000] if text else file_name
        except ImportError:
            logger.warning("python-docx 未安装，无法解析 Word 文档")
            return file_name
        except:
            return file_name
    return file_name

def process_file(object_path: str) -> Optional[Dict[str, Any]]:
    """从 MinIO 下载文件，生成向量并返回 entity"""
    try:
        response = minio_client.get_object(MINIO_BUCKET, object_path)
        file_content = response.read()
        response.close()
        response.release_conn()

        if not file_content:
            logger.warning(f"文件为空: {object_path}")
            return None

        file_name = os.path.basename(object_path)
        asset_type = get_asset_type(file_name)
        file_hash = compute_file_hash(file_content)

        if asset_type == "image":
            with tempfile.NamedTemporaryFile(delete=True, suffix=os.path.splitext(file_name)[1]) as tmp:
                tmp.write(file_content)
                tmp.flush()
                dense_vec = encode_image(tmp.name)
            content_text = file_name
        else:
            content_text = extract_text_from_file(file_content, file_name)
            dense_vec = encode_text(content_text)

        metadata = {
            "original_name": file_name,
            "file_path": object_path,
            "file_size": len(file_content),
            "file_hash": file_hash,
            "asset_type": asset_type,
            "processed_at": datetime.now().isoformat(),
            "source": "minio_listener"
        }

        entity = {
            "file_path": f"s3://{MINIO_BUCKET}/{object_path}",
            "content": content_text,
            "asset_type": asset_type,
            "metadata": metadata,
            "dense_vector": dense_vec
        }
        return entity
    except Exception as e:
        logger.error(f"处理文件 {object_path} 失败: {e}")
        return None

def insert_entity(entity: Dict[str, Any]) -> bool:
    try:
        collection.insert([entity])
        collection.flush()
        return True
    except Exception as e:
        logger.error(f"Milvus 插入失败: {e}")
        return False

def list_all_objects() -> Set[str]:
    """列出 MinIO 存储桶中的所有对象路径（显式转换为 str）"""
    objects = set()
    try:
        objs = minio_client.list_objects(MINIO_BUCKET, recursive=True)
        for obj in objs:
            objects.add(str(obj.object_name))  # 显式转换为 str
    except Exception as e:
        logger.error(f"扫描 MinIO 失败: {e}")
    return objects

def load_processed_set() -> Set[str]:
    """从 Redis 加载已处理的对象路径（确保为 str）"""
    data = redis_client.smembers(CHECKPOINT_KEY)
    if data:
        return {str(item) for item in data}  # 显式转换为 str
    return set()

def save_processed_set(processed: Set[str]):
    if processed:
        redis_client.sadd(CHECKPOINT_KEY, *processed)

def main():
    logger.info("🚀 MinIO 增量监听服务启动")
    logger.info(f"   - MinIO 端点: {MINIO_ENDPOINT}")
    logger.info(f"   - 存储桶: {MINIO_BUCKET}")
    logger.info(f"   - Milvus Collection: {MILVUS_COLLECTION}")
    logger.info(f"   - 检查间隔: {CHECK_INTERVAL} 秒")
    logger.info("按 Ctrl+C 停止")

    processed = load_processed_set()
    logger.info(f"已处理记录数: {len(processed)}")

    while running:
        try:
            current_objects = list_all_objects()
            new_objects = current_objects - processed

            if new_objects:
                logger.info(f"发现 {len(new_objects)} 个新文件")
                for obj_path in new_objects:
                    logger.info(f"处理新文件: {obj_path}")
                    entity = process_file(obj_path)
                    if entity:
                        if insert_entity(entity):
                            processed.add(obj_path)
                            logger.info(f"✅ 成功入库: {obj_path}")
                        else:
                            logger.error(f"❌ 入库失败: {obj_path}")
                    else:
                        processed.add(obj_path)
                        logger.warning(f"⚠️ 跳过文件: {obj_path}")
                save_processed_set(processed)
            else:
                logger.debug("没有新文件")

            time.sleep(CHECK_INTERVAL)
        except Exception as e:
            logger.error(f"监听循环异常: {e}")
            time.sleep(CHECK_INTERVAL)

    logger.info("👋 监听服务已停止")

if __name__ == "__main__":
    main()