-- Aliases para matching de sanções CMF: holdings + subsidiárias/marcas
-- Permite que uma sanção contra "BANCO BICE" seja associada a BICECORP no watchlist.
CREATE TABLE IF NOT EXISTS company_aliases (
    rut_holding TEXT NOT NULL REFERENCES companies_cl(rut),
    alias       TEXT NOT NULL,
    tipo        TEXT NOT NULL DEFAULT 'subsidiaria',
    PRIMARY KEY (rut_holding, alias)
);

-- Aliases iniciais baseados em avaliação de gaps (mai/2026)
INSERT INTO company_aliases (rut_holding, alias, tipo) VALUES
    -- BICECORP: banco e gestora operam sob marca diferente
    ('85.741.000-9', 'banco bice',           'subsidiaria'),
    ('85.741.000-9', 'bice inversiones',     'subsidiaria'),
    ('85.741.000-9', 'bice vida',            'subsidiaria'),

    -- QUINENCO: holding com múltiplas subsidiárias financeiras e industriais
    ('91.705.000-7', 'banco de chile',        'subsidiaria'),
    ('91.705.000-7', 'sm-chile',              'subsidiaria'),
    ('91.705.000-7', 'canal 13',              'subsidiaria'),
    ('91.705.000-7', 'compañia chilena de tabacos', 'subsidiaria'),
    ('91.705.000-7', 'ccr',                   'subsidiaria'),

    -- EMPRESAS COPEC: Arauco é a principal subsidiária
    ('90.690.000-9', 'celulosa arauco',       'subsidiaria'),
    ('90.690.000-9', 'arauco',                'subsidiaria'),

    -- CENCOSUD: marcas de varejo distintas
    ('93.834.000-5', 'jumbo',                 'marca'),
    ('93.834.000-5', 'paris',                 'marca'),
    ('93.834.000-5', 'easy',                  'marca'),
    ('93.834.000-5', 'santa isabel',          'marca'),

    -- FALABELLA: marcas de varejo e financeiro
    ('90.749.000-9', 'sodimac',               'marca'),
    ('90.749.000-9', 'tottus',                'marca'),
    ('90.749.000-9', 'banco falabella',       'subsidiaria'),
    ('90.749.000-9', 'falabella retail',      'subsidiaria'),

    -- INVERSIONES LA CONSTRUCCION: subsidiárias previdenciárias
    ('94.139.000-5', 'isapre consalud',       'subsidiaria'),
    ('94.139.000-5', 'consalud',              'subsidiaria'),
    ('94.139.000-5', 'vida camara',           'subsidiaria'),

    -- GRUPO SECURITY: banco e corretora
    ('96.604.380-6', 'banco security',        'subsidiaria'),
    ('96.604.380-6', 'seguros security',      'subsidiaria'),
    ('96.604.380-6', 'corredora de bolsa security', 'subsidiaria'),

    -- EMPRESAS CMPC: subsidiária emissora de bonds já na watchlist
    ('90.222.000-3', 'inversiones cmpc',      'subsidiaria'),
    ('90.222.000-3', 'cmpc maderas',          'subsidiaria'),
    ('90.222.000-3', 'cmpc tissue',           'subsidiaria')
ON CONFLICT (rut_holding, alias) DO NOTHING;
