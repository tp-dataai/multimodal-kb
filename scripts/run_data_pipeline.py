# scripts/run_data_pipeline.py
# 一站式数据管道：PostgreSQL → MinIO → Milvus
# 运行：python scripts/run_data_pipeline.py

import subprocess
import sys
import os

def run_script(script_name):
    return subprocess.run([sys.executable, script_name], cwd=os.path.dirname(os.path.dirname(__file__))).returncode == 0

if __name__ == "__main__":
    print("🚀 执行完整数据管道...")
    if not run_script("scripts/insert_business_data.py"):
        print("❌ 插入业务数据失败")
        sys.exit(1)
    if not run_script("scripts/sync_postgres_to_minio.py"):
        print("❌ 同步到 MinIO 失败")
        sys.exit(1)
    if not run_script("scripts/migrate_minio_to_milvus.py"):
        print("❌ 迁移到 Milvus 失败")
        sys.exit(1)
    print("✅ 数据管道执行完成")