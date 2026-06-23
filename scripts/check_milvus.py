# scripts/check_milvus.py
# 检查 Milvus 记录数及样例
# 运行：python scripts/check_milvus.py

from pymilvus import connections, Collection

connections.connect(host="localhost", port="19530")
collection = Collection("multimodal_kb")
collection.load()

print(f"📊 总记录数: {collection.num_entities}")

if collection.num_entities > 0:
    results = collection.query(expr="id > 0", output_fields=["file_path", "asset_type", "content"], limit=5)
    print("📋 示例数据:")
    for i, r in enumerate(results, 1):
        print(f"  {i}. {r.get('file_path', '')[:50]}... [{r.get('asset_type')}]")
else:
    print("⚠️ 当前无数据")