-- Classificação temática automática dos hechos esenciales
-- Valores: dividendo | m_a | resultado | regulatorio | capital | directorio | credito | accionario | outro
-- Nota: run_migrations.py ignora erros de coluna já existente
ALTER TABLE cmf_docs ADD COLUMN categoria TEXT;
