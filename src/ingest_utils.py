# src/ingest_utils.py
# 共享工具函数：向量化、文本提取、实体生成

import os
import tempfile
from typing import Dict, Any, Optional
from datetime import datetime
from sentence_transformers import SentenceTransformer
from minio import Minio
from PIL import Image
from pymilvus import Collection

# 全局模型（与 app.py 共用）
text_model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
clip_model = SentenceTransformer("clip-ViT-B-32")
minio_client = Minio(
    "172.19.0.2:9000",
    access_key="minioadmin",
    secret_key="minioadmin123",
    secure=False
)
BUCKET = "knowledge-base"

def encode_text(text: str) -> list:
    return text_model.encode(text).tolist()

def encode_image(image_path: str) -> list:
    img = Image.open(image_path).convert('RGB')
    return clip_model.encode(img).tolist()

def extract_text_from_file(file_content: bytes, file_name: str) -> str:
    """根据扩展名提取文本内容（简单实现，可扩展）"""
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

def generate_entity_from_minio_object(bucket: str, object_path: str) -> Optional[Dict[str, Any]]:
    """从 MinIO 读取对象，生成 Milvus Entity"""
    try:
        response = minio_client.get_object(bucket, object_path)
        file_content = response.read()
        response.close()
        response.release_conn()
        if not file_content:
            return None
        file_name = os.path.basename(object_path)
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
            "file_path": object_path,
            "file_size": len(file_content),
            "asset_type": asset_type,
            "ingested_at": datetime.now().isoformat(),
            "source": "minio_listener"
        }
        return {
            "file_path": f"s3://{bucket}/{object_path}",
            "content": content_text,
            "asset_type": asset_type,
            "metadata": metadata,
            "dense_vector": dense_vec,
        }
    except Exception as e:
        print(f"❌ 处理 {object_path} 失败: {e}")
        return None

def insert_entity_to_milvus(entity: Dict[str, Any], collection: Collection):
    try:
        collection.insert([entity])
        collection.flush()
    except Exception as e:
        print(f"❌ Milvus 插入失败: {e}")