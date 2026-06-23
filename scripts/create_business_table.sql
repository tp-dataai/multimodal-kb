-- 连接 PostgreSQL 执行（使用本地 psql）
-- 命令：psql -U admin -d knowledge_base -f scripts/create_business_table.sql

CREATE TABLE IF NOT EXISTS knowledge_base.business_documents (
    id SERIAL PRIMARY KEY,
    title VARCHAR(500) NOT NULL,
    content TEXT,
    file_path VARCHAR(500),
    file_name VARCHAR(255),
    file_size BIGINT,
    file_type VARCHAR(50),
    domain VARCHAR(100),
    status VARCHAR(20) DEFAULT 'pending',
    metadata JSONB,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_business_docs_status ON knowledge_base.business_documents(status);
CREATE INDEX idx_business_docs_domain ON knowledge_base.business_documents(domain);
CREATE INDEX idx_business_docs_created ON knowledge_base.business_documents(created_at);