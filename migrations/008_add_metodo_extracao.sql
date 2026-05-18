-- Rastreia qual método foi usado para extrair o texto de cada documento.
-- 'pdfplumber' = extração direta de PDF digital
-- 'ocr'        = OCR via tesseract (PDF escaneado)
-- NULL         = não tentado ainda
ALTER TABLE cmf_docs ADD COLUMN IF NOT EXISTS metodo_extracao TEXT;
