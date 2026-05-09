-- Adiciona coluna de link para download da resolução de sanção
ALTER TABLE cmf_sanciones ADD COLUMN IF NOT EXISTS link_download TEXT;
