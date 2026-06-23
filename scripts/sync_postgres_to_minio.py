#!/usr/bin/env python3
# scripts/sync_postgres_to_minio.py
# 数据管道：PostgreSQL → MinIO
# 运行：python scripts/sync_postgres_to_minio.py

import os
import sys
import json
import psycopg2
from datetime import datetime
from typing import List, Dict, Any, Optional
import io

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.app import config, minio_client

BATCH_SIZE = 50
MINIO_BUCKET = config.MINIO_BUCKET
PG_CONN_STRING = "postgresql://postgres:123456@localhost:5432/postgres"

def get_db_connection():
    conn = psycopg2.connect(PG_CONN_STRING)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SET search_path TO knowledge_base;")
    cur.close()
    return conn

def get_pending_documents(limit: int = BATCH_SIZE) -> List[Dict[str, Any]]:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, title, content, file_name, file_type, domain, metadata
        FROM business_documents
        WHERE status = 'pending'
        ORDER BY created_at ASC
        LIMIT %s
    """, (limit,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    
    result = []
    for r in rows:
        result.append({
            "id": r[0],
            "title": r[1],
            "content": r[2] or "",
            "file_name": r[3] or f"doc_{r[0]}.txt",
            "file_type": r[4] or "txt",
            "domain": r[5],
            "metadata": r[6] or {}
        })
    return result

def update_document_status(doc_ids: List[int], status: str, minio_path: Optional[str] = None):
    if not doc_ids:
        return
    conn = get_db_connection()
    cur = conn.cursor()
    if minio_path:
        cur.execute("""
            UPDATE business_documents 
            SET status = %s, file_path = %s, updated_at = NOW()
            WHERE id = ANY(%s)
        """, (status, minio_path, doc_ids))
    else:
        cur.execute("""
            UPDATE business_documents 
            SET status = %s, updated_at = NOW()
            WHERE id = ANY(%s)
        """, (status, doc_ids))
    conn.commit()
    cur.close()
    conn.close()

def export_to_minio(doc: Dict[str, Any]) -> str:
    content = doc.get("content") or doc.get("title", "")
    file_name = doc.get("file_name", f"doc_{doc['id']}.txt")
    date_prefix = datetime.now().strftime("%Y/%m/%d")
    object_key = f"{date_prefix}/{file_name}"
    file_content = content.encode("utf-8")
    file_stream = io.BytesIO(file_content)
    minio_client.put_object(
        bucket_name=MINIO_BUCKET,
        object_name=object_key,
        data=file_stream,
        length=len(file_content)
    )
    return f"s3://{MINIO_BUCKET}/{object_key}"

def main():
    print("🔄 数据管道：PostgreSQL → MinIO")
    print(f"   MinIO 存储桶: {MINIO_BUCKET}")
    docs = get_pending_documents()
    if not docs:
        print("✅ 没有待同步的文档")
        return
    print(f"📦 发现 {len(docs)} 个待同步文档")
    success_ids, fail_ids = [], []
    for doc in docs:
        try:
            minio_path = export_to_minio(doc)
            print(f"  ✅ 已同步: {doc['title']} → {minio_path}")
            success_ids.append(doc['id'])
        except Exception as e:
            print(f"  ❌ 同步失败: {doc['title']} - {e}")
            fail_ids.append(doc['id'])
    if success_ids:
        update_document_status(success_ids, "synced", minio_path if success_ids else None)
    if fail_ids:
        update_document_status(fail_ids, "failed")
    print(f"📊 同步完成: 成功 {len(success_ids)}, 失败 {len(fail_ids)}")

if __name__ == "__main__":
    main()