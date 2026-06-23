# scripts/insert_mock_data.py
# 快速插入模拟文本数据（直接调用 API）
# 运行：python scripts/insert_mock_data.py

import requests
import json

BASE_URL = "http://localhost:8000"

MOCK_DATA = [
    {"content": "客户主数据标准：客户编号采用UUID格式，客户名称长度不超过200字符。", "metadata": {"domain": "客户主数据"}},
    {"content": "数据质量检核规则 DQ-001：检查客户表customer_id重复率<0.01%", "metadata": {"domain": "数据质量"}},
    {"content": "数据血缘：报表rpt_customer_retention依赖dwd_customer_active表", "metadata": {"domain": "数据仓库"}},
]

for item in MOCK_DATA:
    resp = requests.post(f"{BASE_URL}/insert/text", json=item)
    print(f"✅ {resp.json()}")

print("🎉 模拟数据插入完成")