# src/app.py - 企业数据治理多模态知识库系统 (Milvus 版)
# 启动命令：python src/app.py
# API文档：http://127.0.0.1:8000/docs

import os
import io  # 确保文件顶部已导入
import json
import hashlib
import tempfile
from typing import List, Optional, cast, Any
from datetime import datetime
from prometheus_client import Histogram, Counter, Gauge, CollectorRegistry, generate_latest

# ===== 新增：强制离线模式 =====
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

from fastapi import FastAPI, HTTPException, UploadFile, File, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer
# from prometheus_client import Histogram, Counter, Gauge, generate_latest, REGISTRY
import redis
from minio import Minio

# PyMilvus 导入 - 使用 AnnSearchRequest
from pymilvus import (
    connections, Collection, CollectionSchema, FieldSchema, DataType,
    utility, Function, FunctionType, RRFRanker, AnnSearchRequest as MilvusSearchRequest
)


# ========== 配置 ==========
class Config:
    # Milvus - 使用容器 IP（根据实际修改）
    MILVUS_HOST = os.getenv("MILVUS_HOST", "172.19.0.5")   # 改为实际的容器 IP
    MILVUS_PORT = int(os.getenv("MILVUS_PORT", 19530))
    MILVUS_COLLECTION = os.getenv("MILVUS_COLLECTION", "multimodal_kb")
    
    # MinIO (S3兼容)
    # MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "172.19.0.2:9000")  # 改为实际的容器 IP
    MINIO_ENDPOINT = "172.19.0.2:9000"  # 使用容器内部 IP 和内部端口 9000
    MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin123")
    MINIO_BUCKET = os.getenv("MINIO_BUCKET", "knowledge-base")
    MINIO_SECURE = os.getenv("MINIO_SECURE", "false").lower() == "true"
    
    REDIS_HOST = "172.19.0.3"   # 直接指定容器 IP
    REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
    REDIS_DB = int(os.getenv("REDIS_DB", 0))
    
    # 模型
    EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")  # 更小更快（约90MB）
    CLIP_MODEL = os.getenv("CLIP_MODEL", "clip-ViT-B-32")
    DENSE_DIM = 384  # all-MiniLM-L6-v2 的维度是 384，原模型是 768

config = Config()


# ========== FastAPI 应用 ==========
app = FastAPI(title="企业数据治理多模态知识库 (Milvus)", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

# 创建自定义注册表（避免 reload 时重复注册）
METRICS_REGISTRY = CollectorRegistry()

# ========== Prometheus 监控指标 ==========
search_latency = Histogram('kb_search_latency_seconds', '检索延迟分布（秒）', registry=METRICS_REGISTRY)
ingest_total = Counter('kb_ingest_total', '入库总记录数', registry=METRICS_REGISTRY)
ingest_failure = Counter('kb_ingest_failure_total', '入库失败记录数', registry=METRICS_REGISTRY)
vector_count = Gauge('kb_vector_count', '当前向量总数', registry=METRICS_REGISTRY)


# ========== Milvus 连接与 Collection 初始化 ==========
connections.connect(alias="default", host=config.MILVUS_HOST, port=config.MILVUS_PORT)
print(f"✅ Milvus 连接成功: {config.MILVUS_HOST}:{config.MILVUS_PORT}")

def ensure_collection():
    collection_name = config.MILVUS_COLLECTION
    # 如果存在，先删除（便于重建，开发环境适用）
    # if utility.has_collection(collection_name):
    #     utility.drop_collection(collection_name)
    #     print(f"🗑️ 已删除旧 Collection '{collection_name}'，准备重建")
    
    print(f"⚠️ Collection '{collection_name}' 不存在，正在创建...")
    fields = [
        FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
        FieldSchema(name="file_path", dtype=DataType.VARCHAR, max_length=500),
        # 关键：content 字段必须启用分析器，BM25 函数才能工作
        FieldSchema(name="content", dtype=DataType.VARCHAR, max_length=65535, enable_analyzer=True),
        FieldSchema(name="asset_type", dtype=DataType.VARCHAR, max_length=20),
        FieldSchema(name="metadata", dtype=DataType.JSON),
        FieldSchema(name="dense_vector", dtype=DataType.FLOAT_VECTOR, dim=config.DENSE_DIM),
        FieldSchema(name="sparse_vector", dtype=DataType.SPARSE_FLOAT_VECTOR),
    ]
    schema = CollectionSchema(
        fields,
        description="企业多模态知识库 - 统一存储文本/图像/音频/视频向量",
        functions=[
            Function(
                name="bm25_func",
                function_type=FunctionType.BM25,
                input_field_names=["content"],
                output_field_names=["sparse_vector"]
            )
        ]
    )
    collection = Collection(name=collection_name, schema=schema)
    print(f"✅ Collection '{collection_name}' 创建成功")
    
    # 稠密向量索引（HNSW，余弦相似度）
    dense_index = {
        "metric_type": "COSINE",
        "index_type": "HNSW",
        "params": {"M": 16, "efConstruction": 200}
    }
    collection.create_index(field_name="dense_vector", index_params=dense_index)
    print("✅ 稠密向量索引 (HNSW) 创建成功")
    
    # 稀疏向量索引（BM25 专用索引）
    sparse_index = {
        "metric_type": "BM25",   # 必须是 BM25
        "index_type": "SPARSE_INVERTED_INDEX",
        "params": {"drop_ratio_build": 0.2}
    }
    collection.create_index(field_name="sparse_vector", index_params=sparse_index)
    print("✅ 稀疏向量索引 (BM25 倒排) 创建成功")
    
    collection.load()
    print("✅ Collection 已加载到内存")
    return collection

collection = ensure_collection()
vector_count.set(collection.num_entities)


# ========== 加载 AI 模型 ==========
print("正在加载文本Embedding模型 (BGE)...")
text_model = SentenceTransformer(config.EMBEDDING_MODEL)
print("正在加载CLIP模型...")
clip_model = SentenceTransformer(config.CLIP_MODEL)
print("所有模型加载完成！")


# ========== MinIO 客户端 ==========
minio_client = Minio(
    config.MINIO_ENDPOINT,
    access_key=config.MINIO_ACCESS_KEY,
    secret_key=config.MINIO_SECRET_KEY,
    secure=config.MINIO_SECURE
)
if not minio_client.bucket_exists(config.MINIO_BUCKET):
    minio_client.make_bucket(config.MINIO_BUCKET)
    print(f"✅ MinIO bucket '{config.MINIO_BUCKET}' 创建成功")


# ========== Redis 客户端 ==========
redis_client = redis.Redis(
    host=config.REDIS_HOST,
    port=config.REDIS_PORT,
    db=config.REDIS_DB,
    decode_responses=True
)
try:
    redis_client.ping()
    print("✅ Redis 连接成功")
except Exception:
    print("⚠️ Redis 连接失败，缓存功能将不可用")


# ========== 辅助函数 ==========
def encode_text(text: str) -> list:
    """将文本转换为384维稠密向量"""
    return text_model.encode(text).tolist()

def encode_image(image_path: str) -> list:
    """将图像转换为768维向量（CLIP）"""
    from PIL import Image
    img = Image.open(image_path).convert('RGB')
    return clip_model.encode(img).tolist()

def compute_file_hash(file_content: bytes) -> str:
    """计算文件SHA-256哈希值"""
    return hashlib.sha256(file_content).hexdigest()

def upload_to_minio(file_content: bytes, file_name: str) -> str:
    date_prefix = datetime.now().strftime("%Y/%m/%d")
    object_key = f"{date_prefix}/{file_name}"
    file_stream = io.BytesIO(file_content)  # 关键：包装为文件流
    minio_client.put_object(
        bucket_name=config.MINIO_BUCKET,
        object_name=object_key,
        data=file_stream,
        length=len(file_content)
    )
    return f"s3://{config.MINIO_BUCKET}/{object_key}"

def get_from_minio(file_path: str) -> bytes:
    """从MinIO读取文件内容"""
    parts = file_path.replace("s3://", "").split("/", 1)
    bucket = parts[0]
    key = parts[1] if len(parts) > 1 else ""
    response = minio_client.get_object(bucket, key)
    return response.read()


# ========== Pydantic 请求/响应模型 ==========
class SearchRequest(BaseModel):
    query: str
    modality: Optional[str] = None
    domain: Optional[str] = None
    top_k: int = 10
    use_hybrid: bool = True

class SearchResult(BaseModel):
    asset_type: str
    file_path: str
    content: str
    similarity: float
    metadata: dict

class TextInsert(BaseModel):
    content: str
    metadata: dict = {}


# ========== API 接口 ==========

@app.get("/")
async def root():
    """根路径，返回服务状态"""
    return {
        "service": "企业数据治理多模态知识库 (Milvus)",
        "version": "2.0.0",
        "status": "running",
        "docs": "/docs",
        "metrics": "/metrics"
    }


@app.post("/search", response_model=List[SearchResult])
@search_latency.time()
async def search(req: SearchRequest):
    """
    混合检索接口（稠密向量 + 稀疏向量）
    支持按模态类型和业务域过滤，结果通过 RRF 融合排序。
    """
    # 1. 检查 Redis 缓存
    cache_key = f"search:{req.query}:{req.modality}:{req.domain}:{req.top_k}:{req.use_hybrid}"
    cached = redis_client.get(cache_key)
    if cached:
        return json.loads(cached)
    
    # 2. 生成查询稠密向量
    query_dense = encode_text(req.query)
    
    # 3. 构建过滤表达式
    filter_expr = ""
    conditions = []
    if req.modality:
        conditions.append(f"asset_type == '{req.modality}'")
    if req.domain:
        conditions.append(f"metadata['domain'] == '{req.domain}'")
    if conditions:
        filter_expr = " and ".join(conditions)
    
    # 4. 构建检索请求（并行）
    search_reqs = []
    # 4.1 稠密向量检索
    dense_req = MilvusSearchRequest(
        data=[query_dense],
        anns_field="dense_vector",
        param={"metric_type": "COSINE", "params": {"ef": 64}},
        limit=req.top_k * 2,
        expr=filter_expr
    )
    search_reqs.append(dense_req)
    
    # 4.2 稀疏向量检索（BM25）
    if req.use_hybrid:
        sparse_req = MilvusSearchRequest(
            data=[req.query],
            anns_field="sparse_vector",
            param={"metric_type": "BM25"},   # 注意：稀疏向量检索的 metric_type 应为 BM25
            limit=req.top_k * 2,
            expr=filter_expr
        )
        search_reqs.append(sparse_req)
    
    # 5. 执行检索
    if len(search_reqs) == 1:
        # 仅稠密检索
        results = collection.search(
            data=[query_dense],
            anns_field="dense_vector",
            param={"metric_type": "COSINE", "params": {"ef": 64}},
            limit=req.top_k,
            expr=filter_expr,
            output_fields=["file_path", "content", "asset_type", "metadata"]
        )
        formatted = []
        for hits in results:  # type: ignore
            for hit in hits:
                formatted.append({
                    "asset_type": hit.entity.get("asset_type"),
                    "file_path": hit.entity.get("file_path"),
                    "content": hit.entity.get("content"),
                    "metadata": hit.entity.get("metadata"),
                    "similarity": hit.score
                })
    else:
        # 混合检索（稠密+稀疏），使用 RRF 融合
        results = collection.hybrid_search(
            reqs=search_reqs,
            rerank=RRFRanker(k=60),
            limit=req.top_k,
            output_fields=["file_path", "content", "asset_type", "metadata"]
        )
        formatted = []
        for hits in results:  # type: ignore
            for hit in hits:
                formatted.append({
                    "asset_type": hit.entity.get("asset_type"),
                    "file_path": hit.entity.get("file_path"),
                    "content": hit.entity.get("content"),
                    "metadata": hit.entity.get("metadata"),
                    "similarity": hit.score
                })
    
    # 6. 缓存结果（5分钟）
    redis_client.setex(cache_key, 300, json.dumps(formatted))
    return formatted


@app.post("/insert/text")
async def insert_text(req: TextInsert):
    """
    纯文本数据入库（稠密向量 + BM25 稀疏向量自动生成）
    """
    try:
        vec = encode_text(req.content)
        entity = {
            "content": req.content,
            "file_path": "",
            "asset_type": "text",
            "metadata": req.metadata,
            "dense_vector": vec,
            # sparse_vector 由 BM25 Function 自动填充
        }
        result = collection.insert([entity])
        collection.flush()
        ingest_total.inc()
        vector_count.set(collection.num_entities)
        return {"status": "ok", "insert_count": len(result.primary_keys)}
    except Exception as e:
        ingest_failure.inc()
        raise HTTPException(500, str(e))


@app.post("/insert/file")
async def insert_file(
    file: UploadFile,
    description: Optional[str] = None,
    domain: Optional[str] = None,
    asset_type: str = "document"
):
    """
    文件上传入库（存储到 MinIO + 向量化）
    支持图片（CLIP编码）和其他文档（BGE编码）
    """
    try:
        file_content = await file.read()
        file_hash = compute_file_hash(file_content)
        file_name = file.filename or "unknown_file"
        file_path = upload_to_minio(file_content, file_name)
        content = description or file.filename or "untitled"
        
        # 生成稠密向量
        if asset_type == "image":
            suffix = os.path.splitext(file_name)[1] or ".tmp"
            with tempfile.NamedTemporaryFile(delete=True, suffix=suffix) as tmp:
                tmp.write(file_content)
                tmp.flush()
                vec = encode_image(tmp.name)
        else:
            vec = encode_text(content)
        
        metadata = {
            "original_name": file_name,
            "domain": domain,
            "file_size": len(file_content),
            "file_hash": file_hash,
            "upload_time": datetime.now().isoformat()
        }
        
        entity = {
            "file_path": file_path,
            "content": content,
            "asset_type": asset_type,
            "metadata": metadata,
            "dense_vector": vec,
            # sparse_vector 自动生成
        }
        result = collection.insert([entity])
        collection.flush()
        ingest_total.inc()
        vector_count.set(collection.num_entities)
        return {"status": "ok", "file_path": file_path, "insert_count": len(result.primary_keys)}
    except Exception as e:
        ingest_failure.inc()
        raise HTTPException(500, str(e))


@app.post("/upload_to_minio_only")
async def upload_to_minio_only(
    file: UploadFile,
    domain: Optional[str] = None,
    asset_type: str = "document"
):
    """
    模拟场景接口：仅上传文件到 MinIO，不进行向量化入库。
    用于测试存量迁移和增量监听功能。
    """
    try:
        file_content = await file.read()
        if not file_content:
            raise HTTPException(400, "文件内容为空")
        file_hash = compute_file_hash(file_content)
        file_name = file.filename or "unknown_file"
        file_path = upload_to_minio(file_content, file_name)
        print(f"📤 [模拟] 文件已上传至 MinIO: {file_path}, domain={domain}, type={asset_type}, size={len(file_content)}")
        return {
            "status": "success",
            "file_path": file_path,
            "file_name": file_name,
            "file_size": len(file_content),
            "file_hash": file_hash,
            "domain": domain,
            "asset_type": asset_type,
            "message": "文件已存入 MinIO，等待后续处理（迁移/监听）"
        }
    except Exception as e:
        raise HTTPException(500, f"上传失败: {str(e)}")


@app.get("/file/{file_path:path}")
async def get_file(file_path: str):
    """
    从 MinIO 回源获取原始文件
    """
    try:
        content = get_from_minio(f"s3://{config.MINIO_BUCKET}/{file_path}")
        return Response(content=content, media_type="application/octet-stream")
    except Exception as e:
        raise HTTPException(404, f"文件不存在: {e}")


@app.get("/metrics")
async def metrics():
    """
    暴露 Prometheus 格式的监控指标
    """
    return Response(generate_latest(METRICS_REGISTRY), media_type="text/plain")

# ========== 启动入口 ==========
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)