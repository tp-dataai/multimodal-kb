# scripts/migrate_minio_to_milvus.py
# 企业存量数据迁移：MinIO → Milvus
# 运行：python scripts/migrate_minio_to_milvus.py

import os
import sys
import json
import tempfile
from datetime import datetime
from typing import Dict, Any, List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.app import config, collection, encode_text, encode_image, minio_client

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

MIGRATION_CONFIG = {
    "bucket": config.MINIO_BUCKET,
    "prefix": "",
    "batch_size": 50,
    "max_workers": 4,
    "checkpoint_file": "migration_checkpoint.json"
}

def extract_text_from_file(file_content: bytes, file_name: str) -> str:
    """根据扩展名提取文本内容（简化版，可扩展）"""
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
                text += page.extract_text() or ""
            return text[:5000] if text else file_name
        except:
            return file_name
    elif ext in [".docx", ".doc"]:
        try:
            from docx import Document
            from io import BytesIO
            doc = Document(BytesIO(file_content))
            text = "\n".join([p.text for p in doc.paragraphs])
            return text[:5000] if text else file_name
        except:
            return file_name
    return file_name

def get_asset_type(file_name: str) -> str:
    ext = os.path.splitext(file_name)[1].lower()
    image_exts = [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff"]
    if ext in image_exts:
        return "image"
    return "document"

def scan_minio_files(bucket: str, prefix: str = "") -> List[Dict[str, Any]]:
    files = []
    try:
        objects = minio_client.list_objects(bucket, prefix=prefix, recursive=True)
        for obj in objects:
            files.append({
                "name": obj.object_name.split("/")[-1],  # type: ignore
                "path": obj.object_name,
                "size": obj.size,
                "last_modified": obj.last_modified.isoformat() if obj.last_modified else ""
            })
        logger.info(f"扫描完成，共发现 {len(files)} 个文件")
        return files
    except Exception as e:
        logger.error(f"扫描 MinIO 失败: {e}")
        return []

def process_single_file(file_info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        file_name = file_info["name"]
        if file_info.get("size", 0) == 0:
            logger.warning(f"跳过空文件: {file_name}")
            return None
        response = minio_client.get_object(MIGRATION_CONFIG["bucket"], file_info["path"])
        file_content = response.read()
        response.close()
        response.release_conn()
        asset_type = get_asset_type(file_name)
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
            "file_path": file_info["path"],
            "file_size": file_info["size"],
            "asset_type": asset_type,
            "last_modified": file_info.get("last_modified", ""),
            "migrated_at": datetime.now().isoformat(),
            "source": "minio_migration"
        }
        entity = {
            "file_path": f"s3://{MIGRATION_CONFIG['bucket']}/{file_info['path']}",
            "content": content_text,
            "asset_type": asset_type,
            "metadata": metadata,
            "dense_vector": dense_vec,
        }
        return entity
    except Exception as e:
        logger.error(f"处理文件 {file_info.get('name', 'unknown')} 失败: {e}")
        return None

def load_checkpoint() -> set:
    if os.path.exists(MIGRATION_CONFIG["checkpoint_file"]):
        with open(MIGRATION_CONFIG["checkpoint_file"], "r") as f:
            return set(json.load(f))
    return set()

def save_checkpoint(processed: set):
    with open(MIGRATION_CONFIG["checkpoint_file"], "w") as f:
        json.dump(list(processed), f)

def main():
    logger.info("🚀 开始 MinIO → Milvus 存量数据迁移")
    files = scan_minio_files(MIGRATION_CONFIG["bucket"], MIGRATION_CONFIG["prefix"])
    if not files:
        logger.info("没有需要迁移的文件")
        return
    processed = load_checkpoint()
    pending = [f for f in files if f["path"] not in processed]
    logger.info(f"总数: {len(files)}, 已处理: {len(processed)}, 待处理: {len(pending)}")
    if not pending:
        logger.info("所有文件已迁移完成")
        return
    
    batch = []
    total_success = 0
    with ThreadPoolExecutor(max_workers=MIGRATION_CONFIG["max_workers"]) as executor:
        future_to_file = {executor.submit(process_single_file, f): f for f in pending}
        for future in as_completed(future_to_file):
            file_info = future_to_file[future]
            entity = future.result()
            if entity:
                batch.append(entity)
                processed.add(file_info["path"])
                if len(batch) >= MIGRATION_CONFIG["batch_size"]:
                    collection.insert(batch)
                    collection.flush()
                    total_success += len(batch)
                    logger.info(f"已插入 {total_success} 条")
                    batch = []
            else:
                processed.add(file_info["path"])
    if batch:
        collection.insert(batch)
        collection.flush()
        total_success += len(batch)
    save_checkpoint(processed)
    logger.info(f"迁移完成，成功 {total_success} 条")

if __name__ == "__main__":
    main()