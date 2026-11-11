"""
Módulo de inicialização e população de dados de referência para a suíte de testes.
Garante isolamento hermético dos testes: nenhuma execução de pytest encosta no banco de produção.
"""
import sqlite3
from pathlib import Path

PROJ_ROOT = Path(__file__).resolve().parent.parent


def init_test_db(conn: sqlite3.Connection) -> None:
    """Executa todas as migrations SQL no banco de teste."""
    migrations_dir = PROJ_ROOT / "migrations" / "sqlite"
    for sql_file in sorted(migrations_dir.glob("*.sql")):
        script = sql_file.read_text(encoding="utf-8")
        conn.executescript(script)
    conn.commit()


def seed_test_data(conn: sqlite3.Connection) -> None:
    """Popula dados mínimos e representativos necessários para os testes unitários e de integração."""
    cur = conn.cursor()

    # 1. Empresas essenciais
    companies = [
        ("93.007.000-9", "SQM-B", "SOCIEDAD QUIMICA Y MINERA DE CHILE S.A.", "Mineria", "ATIVO", "CL"),
        ("90.749.000-9", "FALABELLA", "FALABELLA S.A.", "Varejo", "ATIVO", "CL"),
        ("93.834.000-5", "CENCOSUD", "CENCOSUD S.A.", "Varejo", "ATIVO", "CL"),
        ("91.705.000-7", "QUINENCO", "QUIÑENCO S.A.", "Holdings", "ATIVO", "CL"),
        ("90.160.000-7", "VAPORES", "COMPAÑIA SUD AMERICANA DE VAPORES S.A.", "Transporte Maritimo", "ATIVO", "CL"),
        ("90.413.000-1", "CCU", "COMPAÑIA CERVECERIAS UNIDAS S.A.", "Bebidas", "ATIVO", "CL"),
        ("76.196.718-5", "SAAM", "SOCIEDAD MATRIZ SAAM S.A.", "Portuario/Logistica", "ATIVO", "CL"),
        ("91.041.000-8", "VSPT", "VIÑA SAN PEDRO TARAPACA S.A.", "Bebidas/Vinho", "ATIVO", "CL"),
        ("96.556.310-5", "ANTARCHILE", "ANTARCHILE S.A.", "Holdings", "ATIVO", "CL"),
        ("90.690.000-9", "COPEC", "EMPRESAS COPEC S.A.", "Energia/Combustiveis", "ATIVO", "CL"),
        ("93.458.000-1", "ARAUCO", "CELULOSA ARAUCO Y CONSTITUCION S.A.", "Papel/Celulose", "ATIVO", "CL"),
        ("96.511.530-7", "CALICHERA", "SOCIEDAD DE INVERSIONES PAMPA CALICHERA S.A.", "Holdings", "ATIVO", "CL"),
        ("96.532.830-0", "OROBLANCO", "SOCIEDAD DE INVERSIONES ORO BLANCO S.A.", "Holdings", "ATIVO", "CL"),
        ("96.529.340-K", "NORTEGRAN", "NORTE GRANDE S.A.", "Holdings", "ATIVO", "CL"),
        ("90.222.000-3", "CMPC", "EMPRESAS CMPC S.A.", "Papel/Celulose", "ATIVO", "CL"),
        ("96.505.760-9", "COLBUN", "COLBUN S.A.", "Energia Eletrica", "ATIVO", "CL"),
        ("89.862.200-2", "LATAM", "LATAM AIRLINES GROUP S.A.", "Transporte Aereo", "ATIVO", "CL"),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO companies_cl (rut, ticker, nome_cmf, setor, status, country)
           VALUES (?, ?, ?, ?, ?, ?)""",
        companies,
    )

    # 2. Constituição SQM
    cur.execute(
        """INSERT OR IGNORE INTO cmf_constitucion_legal
           (rut_empresa, ticker, razon_social, notaria, ciudad_notaria, fecha_escritura,
            registro_comercio_ciudad, fojas, numero, fecha_registro, publicacion_diario_oficial,
            organismo_autorizo, nro_decreto_resolucion)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("93.007.000-9", "SQM-B", "SOCIEDAD QUIMICA Y MINERA DE CHILE S.A.", "SERGIO RODRIGUEZ GARCES", "SANTIAGO",
         "17/06/1968", "SANTIAGO", "4533", "1991", "29/06/1968", "29/06/1968",
         "MINISTERIO DE HACIENDA", "1164"),
    )

    # 3. Filiais de grupos econômicos
    filiais = [
        ("fil_qui_01", "91.705.000-7", "QUINENCO", "2024-12", "INVERSIONES RIO BRAVO SA", "2025-01-01", "f1.pdf", "http://cmf.cl/f1.pdf", 1024, "Texto filial Rio Bravo"),
        ("fil_ccu_01", "90.413.000-1", "CCU", "2024-12", "CCU INVERSIONES  S A", "2025-01-01", "f2.pdf", "http://cmf.cl/f2.pdf", 1024, "Texto filial CCU Inversiones"),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO cmf_filiales_eeff
           (id, rut_matriz, ticker, periodo, nombre_filial, fecha_presentacion, archivo_nome, link_download, tamanho_bytes, texto_extraido)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        filiais,
    )

    # 4. Acionistas (Luksic, Pampa, Angelini, Matte) com num_acciones_pagadas
    accionistas = [
        # Luksic
        ("acc_qui_01", "91.705.000-7", "QUINENCO", "2024-12", 1, "ANDSBERG INVERSIONES SPA", "76.123.456-7", 1000000.0, 41.29, "TOTAL"),
        ("acc_qui_02", "91.705.000-7", "QUINENCO", "2024-12", 2, "RUANA COPPER A G  AGENCIA CHILE", "76.234.567-8", 500000.0, 17.01, "TOTAL"),
        ("acc_vap_01", "90.160.000-7", "VAPORES", "2024-12", 1, "INVERSIONES RIO BRAVO SA", "76.345.678-9", 1000000.0, 34.03, "TOTAL"),
        ("acc_vap_02", "90.160.000-7", "VAPORES", "2024-12", 2, "QUINENCO S.A.", "91.705.000-7", 800000.0, 25.21, "TOTAL"),
        ("acc_saam_01", "76.196.718-5", "SAAM", "2024-12", 1, "INVERSIONES RIO BRAVO SA", "76.345.678-9", 1000000.0, 33.25, "TOTAL"),
        ("acc_saam_02", "76.196.718-5", "SAAM", "2024-12", 2, "QUINENCO S.A.", "91.705.000-7", 900000.0, 29.44, "TOTAL"),
        ("acc_ccu_01", "90.413.000-1", "CCU", "2024-12", 1, "INV  Y RENTAS S A", "76.456.789-0", 2000000.0, 59.03, "TOTAL"),
        ("acc_vspt_01", "91.041.000-8", "VSPT", "2024-12", 1, "CCU INVERSIONES  S A", "76.567.890-1", 3000000.0, 85.17, "TOTAL"),
        # Pampa
        ("acc_sqm_01", "93.007.000-9", "SQM-B", "2024-12", 1, "INVERSIONES TLC SPA", "76.678.901-2", 62556568.0, 21.90, "TOTAL"),
        ("acc_sqm_02", "93.007.000-9", "SQM-B", "2024-12", 2, "SOCIEDAD DE INVERSIONES ORO BLANCO SA", "96.532.830-0", 48073928.0, 16.83, "TOTAL"),
        ("acc_sqm_03", "93.007.000-9", "SQM-B", "2024-12", 3, "THE BANK OF NEW YORK MELLON ADRS", "12.345.678-9", 47628637.0, 16.67, "TOTAL"),
        ("acc_sqm_aa", "93.007.000-9", "SQM-B", "2024-12", 1, "INVERSIONES TLC SPA", "76.678.901-2", 62556568.0, 21.90, "AA"),
        ("acc_cal_01", "96.511.530-7", "CALICHERA", "2024-12", 1, "SOCIEDAD DE INVERSIONES ORO BLANCO SA", "96.532.830-0", 5000000.0, 88.0, "TOTAL"),
        ("acc_oro_01", "96.532.830-0", "OROBLANCO", "2024-12", 1, "NORTE GRANDE S.A.", "96.529.340-K", 6000000.0, 76.0, "TOTAL"),
        ("acc_nor_01", "96.529.340-K", "NORTEGRAN", "2024-12", 1, "INVERSIONES SQYA SPA", "76.789.012-3", 7000000.0, 50.0, "TOTAL"),
        # Angelini
        ("acc_ant_01", "96.556.310-5", "ANTARCHILE", "2024-12", 1, "INVERSIONES ANGELINI Y CIA LTDA", "76.890.123-4", 1000000.0, 60.0, "TOTAL"),
        ("acc_cop_01", "90.690.000-9", "COPEC", "2024-12", 1, "ANTARCHILE S.A.", "96.556.310-5", 2000000.0, 60.82, "TOTAL"),
        # Matte
        ("acc_cmp_01", "90.222.000-3", "CMPC", "2024-12", 1, "FORESTAL O HIGGINS S A", "76.901.234-5", 1500000.0, 30.0, "TOTAL"),
        ("acc_col_01", "96.505.760-9", "COLBUN", "2024-12", 1, "MINERA VALPARAISO S A", "76.012.345-6", 2500000.0, 20.0, "TOTAL"),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO cmf_accionistas
           (id, rut_empresa, ticker, periodo, ranking, nombre_accionista, rut_accionista, num_acciones_pagadas, pct_propiedad, serie)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        accionistas,
    )

    # 5. Diretores e Executivos (Interlocking Directorates)
    directores = [
        # Luksic
        ("dir_gra_01", "91.705.000-7", "QUINENCO", "DIRECTOR", "6.972.382-9", "PABLO JOSÉ GRANIFO LAVIN", "Director", None, 0, "01/01/2020"),
        ("dir_gra_02", "90.160.000-7", "VAPORES", "DIRECTOR", "6.972.382-9", "PABLO JOSÉ GRANIFO LAVIN", "Director", None, 0, "01/01/2020"),
        ("dir_gra_03", "90.413.000-1", "CCU", "DIRECTOR", "6.972.382-9", "PABLO JOSÉ GRANIFO LAVIN", "Director", None, 0, "01/01/2020"),
        ("dir_gra_04", "76.196.718-5", "SAAM", "DIRECTOR", "6.972.382-9", "PABLO JOSÉ GRANIFO LAVIN", "Director", None, 0, "01/01/2020"),
        ("dir_gra_05", "91.041.000-8", "VSPT", "DIRECTOR", "6.972.382-9", "PABLO JOSÉ GRANIFO LAVIN", "Director", None, 0, "01/01/2020"),
        ("dir_has_01", "91.705.000-7", "QUINENCO", "DIRECTOR", "11.632.255-2", "OSCAR EDUARDO HASBÚN MARTÍNEZ", "Director", None, 0, "01/01/2020"),
        ("dir_has_02", "90.160.000-7", "VAPORES", "DIRECTOR", "11.632.255-2", "OSCAR EDUARDO HASBÚN MARTÍNEZ", "Director", None, 0, "01/01/2020"),
        ("dir_has_03", "90.413.000-1", "CCU", "DIRECTOR", "11.632.255-2", "OSCAR EDUARDO HASBÚN MARTÍNEZ", "Director", None, 0, "01/01/2020"),
        ("dir_has_04", "76.196.718-5", "SAAM", "DIRECTOR", "11.632.255-2", "OSCAR EDUARDO HASBÚN MARTÍNEZ", "Director", None, 0, "01/01/2020"),
        # Pampa / SQM
        ("dir_pon_01", "93.007.000-9", "SQM-B", "DIRECTOR", "4.123.456-7", "JULIO CESAR PONCE LEROU", "Director", None, 0, "01/01/2020"),
        ("dir_pon_02", "96.511.530-7", "CALICHERA", "DIRECTOR", "4.123.456-7", "JULIO CESAR PONCE LEROU", "Director", None, 0, "01/01/2020"),
        ("dir_pon_03", "96.532.830-0", "OROBLANCO", "DIRECTOR", "4.123.456-7", "JULIO CESAR PONCE LEROU", "Director", None, 0, "01/01/2020"),
        ("dir_pon_04", "96.529.340-K", "NORTEGRAN", "DIRECTOR", "4.123.456-7", "JULIO CESAR PONCE LEROU", "Director", None, 0, "01/01/2020"),
        # SQM Governança detalhada para Text-to-SQL
        ("dir_sqm_pre", "93.007.000-9", "SQM-B", "DIRECTOR", "8.431.507-9", "GINA OCQUETEAU TACCHINI", "Presidente", None, 0, "27/05/2025"),
        ("dir_sqm_vic", "93.007.000-9", "SQM-B", "DIRECTOR", "10.581.580-8", "GONZALO GUERRERO YAMAMOTO", "Vicepresidente", None, 0, "27/05/2025"),
        ("dir_sqm_buc", "93.007.000-9", "SQM-B", "DIRECTOR", "5.718.666-6", "HERNAN ALBERTO BÜCHI BUC", "Director", None, 0, "25/04/2024"),
        ("dir_sqm_con", "93.007.000-9", "SQM-B", "DIRECTOR", "15.315.085-0", "PATRICIO ALBERTO CONTESSE FICA", "Director", None, 0, "27/05/2025"),
        ("dir_sqm_k",   "93.007.000-9", "SQM-B", "DIRECTOR", "9.876.543-K", "DIRECTOR DV K", "Director", None, 0, "27/05/2025"),
        ("dir_sqm_ceo", "93.007.000-9", "SQM-B", "EJECUTIVO", "8.037.690-1", "RICARDO RAMOS RODRIGUEZ", "Gerente General", "Gerente General", 1, "08/01/2019"),
        ("dir_sqm_cfo", "93.007.000-9", "SQM-B", "EJECUTIVO", "13.904.120-8", "GERARDO ILLANES GONZALEZ", "Ejecutivo Principal", "VICEPRESIDENTE FINANZAS CORP", 1, "30/10/2018"),
        ("dir_sqm_leg", "93.007.000-9", "SQM-B", "EJECUTIVO", "13.441.419-7", "GONZALO AGUIRRE TORO", "Ejecutivo Principal", "VICEPRESIDENTE LEGAL", 1, "01/09/2016"),
        # Matte
        ("dir_mat_01", "90.222.000-3", "CMPC", "DIRECTOR", "5.111.222-3", "BERNARDO MATTE LARRAIN", "Director", None, 0, "01/01/2020"),
        ("dir_mat_02", "96.505.760-9", "COLBUN", "DIRECTOR", "5.111.222-3", "BERNARDO MATTE LARRAIN", "Director", None, 0, "01/01/2020"),
        ("dir_mat_03", "90.222.000-3", "CMPC", "DIRECTOR", "4.222.333-4", "ELIODORO MATTE LARRAIN", "Director", None, 0, "01/01/2020"),
        ("dir_mat_04", "96.505.760-9", "COLBUN", "DIRECTOR", "4.222.333-4", "ELIODORO MATTE LARRAIN", "Director", None, 0, "01/01/2020"),
        # Angelini
        ("dir_ang_01", "96.556.310-5", "ANTARCHILE", "DIRECTOR", "4.333.444-5", "ROBERTO ANGELINI ROSSI", "Director", None, 0, "01/01/2020"),
        ("dir_ang_02", "90.690.000-9", "COPEC", "DIRECTOR", "4.333.444-5", "ROBERTO ANGELINI ROSSI", "Director", None, 0, "01/01/2020"),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO cmf_directores_ejecutivos
           (id, rut_empresa, ticker, tipo_persona, rut_persona, nombre, cargo, cargo_ejecutivo_principal, es_ejecutivo_principal, fecha_nombramiento)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        directores,
    )

    # 6. Eventos Artigo 12
    art12 = [
        ("art12_vspt", "91.041.000-8", "VSPT", "CCU INVERSIONES  S A", "76.567.890-1", "2024-09", "2024-12", 0.0, 85.17, 85.17, "CRUZO_10_PCT", "Cruzo 10%"),
        ("art12_ccu",  "90.413.000-1", "CCU", "INV  Y RENTAS S A", "76.456.789-0", "2024-09", "2024-12", 0.0, 59.03, 59.03, "CRUZO_10_PCT", "Cruzo 10%"),
        ("art12_qui",  "91.705.000-7", "QUINENCO", "ANDSBERG INVERSIONES SPA", "76.123.456-7", "2024-09", "2024-12", 0.0, 41.29, 41.29, "CRUZO_10_PCT", "Cruzo 10%"),
        ("art12_vap",  "90.160.000-7", "VAPORES", "INVERSIONES RIO BRAVO SA", "76.345.678-9", "2024-09", "2024-12", 0.0, 34.03, 34.03, "CRUZO_10_PCT", "Cruzo 10%"),
        ("art12_saam", "76.196.718-5", "SAAM", "INVERSIONES RIO BRAVO SA", "76.345.678-9", "2024-09", "2024-12", 0.0, 33.25, 33.25, "CRUZO_10_PCT", "Cruzo 10%"),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO cmf_art12_eventos
           (id, rut_empresa, ticker, nombre_accionista, rut_accionista, periodo_anterior, periodo_atual, pct_anterior, pct_atual, delta_pct, tipo_evento, descricao_evento)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        art12,
    )

    # 7. Documento e Chunks RAG com termos chave para FTS5 e Triad benchmark
    cur.execute(
        """INSERT OR IGNORE INTO cmf_docs
           (id, rut_empresa, ticker, fecha, tipo, descripcion, texto_extraido, extracao_falhou, categoria)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        ("doc_sqm_mem_2024", "93.007.000-9", "SQM-B", "2024-04-15", "Memoria Anual", "Memoria Anual 2024",
         "Texto completo da memoria anual SQM 2024...", 0, "outro")
    )

    rag_chunks = [
        # SQM 2024 Memoria Triad benchmark chunk
        ("chk_sqm_01", "doc_sqm_mem_2024", "93.007.000-9", "SQM-B", "memoria", "2024", 1, 10, 12, "Operaciones de Litio",
         "Los ingresos por ventas de litio alcanzaron 2.241 millones de dolares. Las ventas de litio en el salar de Atacama se destinaron en 93% a Asia a los principales clientes. La capacidad carbonato litio alcanzo 210 miles de toneladas metricas y el yodo precio promedio fue de US$67 por kilo.",
         70),
        # Chunks com termos do benchmark de latência FTS5
        ("chk_02", "doc_sqm_mem_2024", "93.007.000-9", "SQM-B", "memoria", "2024", 2, 13, 15, "Finanzas",
         "El dividendo aprobado por el directorio representa una parte sustancial del balance e ingresos operacionales.",
         40),
        ("chk_03", "doc_sqm_mem_2024", "93.007.000-9", "SQM-B", "memoria", "2024", 3, 16, 18, "Produccion",
         "La extraccion de salmuera y derivados requiere continuas inversiones reduciendo costos de mercado y elevando la utilidad.",
         40),
        ("chk_04", "doc_sqm_mem_2024", "93.007.000-9", "SQM-B", "memoria", "2024", 4, 19, 21, "Regulacion",
         "Los accionistas y el contrato con Corfo definen la produccion de carbonato e hidroxido de litio.",
         40),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO cmf_doc_chunks
           (id, doc_id, rut_empresa, ticker, tipo_doc, periodo, chunk_index, pagina_inicio, pagina_fim, secao, texto, token_count)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        rag_chunks,
    )

    # 8. Títulos de Dívida e Bonos Corporativos
    bonos = [
        ("bono_fala_ae", "90.749.000-9", "FALABELLA", "857", "2022050170587", "BFALA-AE", "AE", "857", "CORPORATIVO", "UF", 3000000.0, "3.5%", "25 años", "2022-05-02", "2047-05-02", "PROSPECTO", "PROSPECTO REFERIDO A EMISIÓN DE BONOS SERIE AE EMITIDOS CON CARGO A LA LÍNEA N°857", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_ae"),
        ("bono_fala_ac", "90.749.000-9", "FALABELLA", "857", "2020060181164", "BFALA-AC", "AC", "857", "CORPORATIVO", "UF", 2500000.0, "2.8%", "10 años", "2020-06-02", "2030-06-02", "PROSPECTO", "PROSPECTO EMISIÓN BONOS SERIE AC EMITIDOS CON CARGO A LA LINEA 857", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_ac"),
        ("bono_fala_1123", "90.749.000-9", "FALABELLA", "1123", None, None, None, "1123", "CORPORATIVO", "UF", 5000000.0, None, "30 años", "2022-10-26", None, "ESCRITURA_PUBLICA", "Inscripción N° 1123 - Copia digitalizada de escritura pública de la emisión.", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_1123"),
        ("bono_sqm_r", "93.007.000-9", "SQM-B", "700", "2025110834970", "BSQMB-R", "R", "700", "CORPORATIVO", "USD", 400000000.0, "5.2%", "10 años", "2025-11-28", "2035-11-28", "PROSPECTO", "Presentacion Inversionistas Bonos Series R y S", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_sqm_r"),
        ("bono_cenco_1230", "93.834.000-5", "CENCOSUD", "1230", None, None, None, "1230", "CORPORATIVO", "UF", 4000000.0, None, "30 años", "2025-08-25", None, "ESCRITURA_PUBLICA", "Inscripción N° 1230 - Copia digitalizada de escritura pública de la emisión.", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_cenco_1230"),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO cmf_bonos_emisiones
           (id, rut_empresa, ticker, nro_inscripcion, numero_cmf, nemotecnico, serie, linea_bonos, tipo_bono, moneda, monto_colocado, tasa_caratula, plazo, fecha_emision, fecha_vencimiento, tipo_documento, descripcion, link_documento)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        bonos,
    )

    # 9. Ratings de Crédito e Classificações de Risco
    ratings = [
        ("rat_fala_01", "90.749.000-9", "FALABELLA", "Fitch Ratings", "AA(cl)", "Estable", "2022-10-26", "Líneas de Bonos / Dívida Corporativa", "Línea N° 1123", "1123", "Línea de Bonos a 30 años Categoría AA(cl) Perspectiva Estable", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_rfitch_01"),
        ("rat_fala_02", "90.749.000-9", "FALABELLA", "Feller Rate", "AA", "Estable", "2023-01-06", "Líneas de Bonos / Dívida Corporativa", "Línea N° 1138", "1138", "Clasificación solvencia y líneas de bonos AA tendencia estable", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_rfeller_02"),
        ("rat_sqm_01", "93.007.000-9", "SQM-B", "Fitch Ratings", "BBB+", "Estable", "2024-05-10", "Bonos Corporativos", "Largo Plazo", "700", "Solvencia en escala internacional BBB+ con perspectiva estable", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_rsqm_01"),
        ("rat_sqm_02", "93.007.000-9", "SQM-B", "ICR Chile", "AA", "Estable", "2024-06-15", "Solvencia / Emisor", "General", None, "Clasificación de solvencia corporativa AA con fundamento en bajo apalancamiento", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_rsqm_02"),
        ("rat_cenco_01", "93.834.000-5", "CENCOSUD", "Feller Rate", "AA-", "Estable", "2025-08-25", "Líneas de Bonos / Dívida Corporativa", "Línea N° 1230", "1230", "Línea de bonos 1230 ratificada en AA- tendencia estable", "https://www.cmfchile.cl/sitio/aplic/serdoc/ver_sgd.php?s567=test_rcenco_01"),
    ]
    cur.executemany(
        """INSERT OR IGNORE INTO cmf_ratings_credito
           (id, rut_empresa, ticker, agencia, categoria, tendencia, fecha_clasificacion, tipo_instrumento, serie_o_instrumento, nro_inscripcion, fundamento, link_documento)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        ratings,
    )

    conn.commit()
    cur.close()
