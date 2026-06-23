# src/db_utils.py
import psycopg2

def get_db_connection():
    """返回已设置 search_path 的数据库连接"""
    conn = psycopg2.connect(
        host="localhost",
        port=5432,
        user="postgres",
        password="123456",
        dbname="postgres"
    )
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SET search_path TO knowledge_base;")
    cur.close()
    return conn