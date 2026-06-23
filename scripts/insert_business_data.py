# scripts/insert_business_data.py
# 模拟业务数据插入 PostgreSQL
# 运行：python scripts/insert_business_data.py
import sys
import os
# 添加项目根目录到 Python 路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
from src.db_utils import get_db_connection


# 连接字符串（与 app.py 保持一致）
conn_string = get_db_connection()

# 模拟数据（可根据需要扩展）
MOCK_DATA = [
    {
        "title": "客户主数据标准 V2.0",
        "content": "客户编号采用 UUID 格式，客户名称长度不超过 200 字符，状态取值：活跃、冻结、注销",
        "file_name": "customer_standard_v2.pdf",
        "file_type": "pdf",
        "domain": "客户主数据",
        "metadata": {"version": "2.0", "author": "数据治理部"}
    },
    {
        "title": "数据质量检核规则 DQ-001",
        "content": "检查客户表 customer_id 重复率 < 0.01%，空值率 < 5%",
        "file_name": "dq_rule_001.docx",
        "file_type": "docx",
        "domain": "数据质量",
        "metadata": {"rule_id": "DQ-001", "priority": "高"}
    },
    {
        "title": "数据血缘说明文档",
        "content": "报表 rpt_customer_retention 依赖 dwd_customer_active 表和 dim_date 表",
        "file_name": "data_lineage.md",
        "file_type": "txt",
        "domain": "数据仓库",
        "metadata": {"tables": ["dwd_customer_active", "dim_date"]}
    },
    {
        "title": "数据安全管理制度 V2.0",
        "content": "敏感字段必须进行脱敏处理后方可进入分析层",
        "file_name": "security_policy_v2.txt",
        "file_type": "txt",
        "domain": "数据安全",
        "metadata": {"version": "2.0", "status": "已发布"}
    },
    {
        "title": "ETL 任务配置说明",
        "content": "每日凌晨3点执行客户表增量抽取，若抽取失败则重试3次，间隔5分钟",
        "file_name": "etl_config.txt",
        "file_type": "txt",
        "domain": "数据集成",
        "metadata": {"task_id": "ETL-001", "schedule": "每天 3:00"}
    }
]

def main():
    conn = conn_string
    cur = conn.cursor()
    print("📝 插入模拟业务数据到 PostgreSQL...")
    for data in MOCK_DATA:
        cur.execute("""
            INSERT INTO business_documents 
            (title, content, file_name, file_type, domain, metadata, status)
            VALUES (%s, %s, %s, %s, %s, %s, 'pending')
        """, (
            data["title"],
            data["content"],
            data["file_name"],
            data["file_type"],
            data["domain"],
            json.dumps(data["metadata"])
        ))
        print(f"  ✅ 已插入: {data['title']}")
    conn.commit()
    cur.close()
    conn.close()
    print(f"🎉 成功插入 {len(MOCK_DATA)} 条业务数据")

if __name__ == "__main__":
    main()