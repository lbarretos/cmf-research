# Backlog CMF Research — Expansão 9 Seções CMF & Engine RAG

> Prioridade central: Ingestão das 9 seções regulatórias da CMF Chile, estruturação de dados relacionais e indexação textual em chunks para consumo eficiente por LLMs/RAG.

---

## Portão 0: Sanidade da Infraestrutura Base
- [x] Criar banco local SQLite do zero e aplicar migrations 001–014 (`python scripts/run_migrations.py`)
- [x] Popular watchlist com as 91 empresas chilenas (`python scripts/seed_companies.py`)
- [x] **Stress Test 0.1:** 20 leituras simultâneas + 3 escritas concorrentes sob WAL mode sem lock error
- [x] **Stress Test 0.2:** Simular falhas de rede / HTTP 429 e validar retry exponencial de `utils.py`

---

## Sprint 1: Quick Wins Estruturados (Cadastral, Acionistas e Governança)
- [x] **Migration 015:** Criar tabela `cmf_constitucion_legal` (escritura, notaria, fojas, data)
- [x] **Migration 016:** Criar tabela `cmf_accionistas` (rut_empresa, periodo, ranking, acionista, %, serie)
- [x] **Migration 017:** Criar tabela `cmf_directores_ejecutivos` (rut_empresa, rut_pessoa, nome, cargo, data)
- [x] **Script Ingest:** `scripts/ingest/ingest_constitucion.py` (`pestania=2`)
- [x] **Script Ingest:** `scripts/ingest/ingest_accionistas.py` (`pestania=5` e `pestania=21`)
- [x] **Script Ingest:** `scripts/ingest/ingest_directores.py` (`pestania=46` e `pestania=47`)
- [x] **MCP Tools:** Implementar `buscar_constitucion`, `buscar_accionistas`, `buscar_directores`
- [x] **🛑 PORTÃO STRESS TEST 1:**
  - [x] 1.1 Idempotência: rodar 3x consecutivas sem duplicar linhas
  - [x] 1.2 Cobertura 91 empresas: validar multi-séries (SQM, Andina) e diretores estrangeiros
  - [x] 1.3 Text-to-SQL: 40 perguntas factuais com 100% de acurácia contra o banco

---

## Sprint 2: Core Documental Qualitativo (Análisis Razonado & Memoria Anual)
- [x] **Migration 018:** Criar tabela de chunks `cmf_doc_chunks` com metadados de página e seção
- [x] **Script Ingest:** `scripts/ingest/ingest_analisis_razonado.py` (captura links em `pestania=3` e baixa PDFs)
- [x] **Script Ingest:** `scripts/ingest/ingest_memorias.py` (varredura anual `pestania=49`)
- [x] **Chunking Engine:** Segmentação de PDFs em janelas de 600 tokens (100 overlap) com página de origem
- [x] **🛑 PORTÃO STRESS TEST 2:**
  - [x] 2.1 Memory Ceiling: extração de relatórios de 200MB+ sem ultrapassar 500MB de RAM (streaming)
  - [x] 2.2 Resiliência: re-execução idempotente de gravação de chunks sem duplicação
  - [x] 2.3 OCR Fallback: fallback suave em PDFs escaneados sem travar a execução

---

## Sprint 3: Filiais, Art. 12 & Expansão de Atas
- [x] **Migration 019:** Criar tabela `cmf_filiales_eeff` (rut_matriz, periodo, filial, link_download)
- [x] **Migration 020:** Criar tabela `cmf_art12_eventos` (eventos regulatórios de limiar 10% e blocos de 5%)
- [x] **Script Ingest:** `scripts/ingest/ingest_filiales.py` (`pestania=33`)
- [x] **Detecção Art. 12:** Algoritmo que detecta variações de participação >= 10% e blocos de 5% (`scripts/analysis/detect_art12.py`)
- [x] **Expansão Atas:** Coleta retroativa e contínua de atas ordinárias e extraordinárias (`scripts/ingest/ingest_actas.py`, `pestania=78` e `pestania=79`)
- [x] **MCP Tools:** Implementar `buscar_filiais`, `buscar_actas`, `buscar_transacoes_art12`
- [x] **🛑 PORTÃO STRESS TEST 3:**
  - [x] 3.1 High Fan-Out: testar holdings com 40+ subsidiárias (Quiñenco, AntarChile)
  - [x] 3.2 Art. 12 Benchmark: validar detecção de casos históricos reais (ex: entrada Tianqi na SQM)
  - [x] 3.3 Idempotência & MCP: re-execução sem duplicação e estabilidade das ferramentas MCP

---

## Sprint 4: Camada de Indexação RAG & MCP Server 2.0
- [x] **Migration 021:** Criar tabela virtual FTS5 `cmf_doc_chunks_fts` sobre os chunks
- [x] **MCP Server 2.0:** Adicionar `buscar_trecho_analitico` (busca semântica/FTS5 em chunks com citação de página)
- [x] **Exportador RAG:** Script para exportação em formato padrão de vector stores (Chroma, Qdrant, LlamaIndex, JSONL)
- [x] **🛑 PORTÃO STRESS TEST 4:**
  - [x] 4.1 Latência FTS5: 1.000 buscas concorrentes com P95 < 40ms sobre chunks
  - [x] 4.2 Context Budget: garantia de respeito estrito ao limite de tokens sem cortes abruptos
  - [x] 4.3 RAG Triad Benchmark: Context Relevance (>90%), Groundedness (>95%), Answer Relevance (>95%)

---

## Operação & Produção
- [x] **Orquestrador Semanal Unificado:** `scripts/update_weekly.sh` com lock atômico, verificação de rede, rotação de logs e checkpoint WAL
- [x] **Orquestrador de Carga Pesada Histórica:** `scripts/run_heavy_extraction.sh` com suporte a `--status`, `--stop` e execução completa de 10 anos XBRL + RAG
- [x] **Agendamento macOS Launchd:** `scripts/install_weekly_launchd.sh` (com.cmf-research.weekly-update, substitui plists legados)
- [x] **Conexões MCP Multi-Cliente:** Claude Code, Claude Desktop, Antigravity IDE e Cursor configurados
- [x] **Skill CMF Research:** `SKILL.md` replicada e sincronizada globalmente no Claude
- [x] **Atualização da Documentação:** `README.md` e `CLAUDE.md` atualizados para 18 ferramentas e 9 seções
- [x] **Carga Histórica de Análisis Razonado e Memorias (2018–2025):** 91 empresas processadas (106k chunks de Memorias, 29,5k chunks de MD&A em 54 empresas ativas na CMF)

---

## Backlog / Tarefas Futuras
- [x] **Tokens Temporários `s567` (CMF SGD):** Atualizar `scripts/ingest/extract_docs.py` para consultar links frescos on-the-fly antes do download, recuperando os Hechos Esenciales históricos cujos links temporários expiraram (HTTP 403).
- [x] **Otimizações Prioridade 2 (Recuperação OCR Paralela e Contínua):**
  - Paralelização de OCR via `ThreadPoolExecutor` com `--workers` e controle atômico de taxa de download (`REQUEST_DELAY_S`), atingindo taxa de 1.38s/doc com 100% de sucesso.
  - Filtros temporais `--ano` e `--desde` em `recover_failed_ocr.py`.
  - Integração da recuperação OCR contínua no `update_weekly.sh` (ano corrente) e `run_heavy_extraction.sh` (acervo completo).

- [x] **Otimizações Prioridade 1 (Resiliência CMF & Execução Semanal Ágil):**
  - Cache persistente de entidades (`data/cmf_entity_cache.json`) com retries de backoff e fallback gracioso em `get_entity_params()`, blindando a esteira contra falhas de DNS no boot/wake do macOS e eliminando centenas de requisições redundantes a `consulta_busqueda.php`.
  - Modo incremental para atas de assembleia (`ingest_actas.py --dias 120`) e bypass de download/chunking para documentos já indexados em `cmf_doc_chunks`.
  - Ativação de `export PYTHONUNBUFFERED=1` em `update_weekly.sh` e `run_heavy_extraction.sh` garantindo logs cronológicos e imediatos em `launchd.out.log`.

- [x] **Otimizações Prioridade 3 (RAG Híbrido, Enriquecimento Contextual & CLI rag_search):**
  - Fallback progressivo e stopword filtering em `scripts/mcp/cmf_mcp.py` (`buscar_trecho_analitico`): execução estrita (`AND`) e fallback flexível (`OR` ponderado por pontuação BM25), eliminando falsos negativos em pesquisas conversacionais/linguagem natural.
  - Enriquecimento de contexto com `format_context_header()` em `scripts/export/export_rag.py` adicionando cabeçalhos estruturados `[TICKER] TipoDoc (Período) — Págs. X-Y | Seção: Z` em `jsonl`, `chroma` e `qdrant`.
  - Utilitário de linha de comando `scripts/analysis/rag_search.py` para pesquisas analíticas rápidas via terminal e saída formatada em JSON para agentes externos.

- [x] **Otimizações Prioridade 4 (Mapeamento de Grupos Econômicos & Controle Societário):**
  - Script analítico e CLI `scripts/analysis/map_holdings.py` com detecção de pirâmides acionárias, participações cruzadas diretas e via filiais para os maiores conglomerados chilenos (Grupos Luksic, Matte, Angelini, Pampa / Cascadas SQM, Paulmann / Cencosud, Claro, CAP / Invercap, Enel).
  - Algoritmo de descoberta automática de clusters e redes societárias (`detect_group_for_ticker` e `detect_all_clusters`).
  - Mapeamento de governança cruzada (*interlocking directorates*) identificando conselheiros que atuam simultaneamente em múltiplos conselhos de administração do grupo.
  - Alertas integrados de movimentações de limiares acionários conforme o Artigo 12 da Ley de Mercado de Valores.
  - Nova ferramenta MCP no `scripts/mcp/cmf_mcp.py`: `mapear_grupo_economico(grupo, ticker)`.
  - Cobertura completa de testes automatizados em `tests/test_priority4_holdings.py` e `tests/test_mcp_tools.py`.

---

## Sprint 5: Blindagem de Qualidade, Isolamento de Testes & Notificações
- [x] **Isolamento Hermético de Banco em Testes (`tests/conftest.py` e `tests/seed_test_db.py`):**
  - Criado bootstrap automático no hook `pytest_configure` que inicializa um SQLite temporário com as 21 migrations e seeds de referência.
  - Testes rodam 100% isolados sem tocar no banco de produção (`/Volumes/BARRETO_DBS/cmf_research.db`), sem risco de poluição de dados e sem depender de volumes externos montados.
  - 177 de 177 testes passando em ~10s (`177 passed in 10.83s`).
- [x] **Notificações Nativas macOS no Orquestrador (`scripts/update_weekly.sh`):**
  - Notificação nativa via `osascript` ao término de execuções com sucesso ou com alerta de falhas.
  - Geração automática de sumário executivo em `logs/ultimo_resumo_semanal.md` com status de cada etapa e métricas da base.
- [x] **Pipeline CI/CD Automatizado:**
  - Configurado `.github/workflows/ci.yml` para execução automatizada da suíte completa de testes no GitHub Actions.

---

## Próximos Sprints Planejados

---

## Sprint 7: RAG 3.0 Vetorial Híbrido (BM25 + Dense Embeddings + RRF)
- [x] **Módulo de Busca Híbrida (`scripts/analysis/hybrid_search.py`):**
  - Implementado cálculo de similaridade densa vetorial em `numpy` e expansão de conceitos semânticos em espanhol financeiro (descarbonización, litio, litigios, pasivos, capex, dividendos, gobernanza).
  - Implementado algoritmo de Fusão Recíproca de Ranks (RRF) com fórmula padronizada de Cormack et al. ($k=60$) combinando correntes léxica e semântica.
- [x] **Integração com MCP Server (`scripts/mcp/cmf_mcp.py`):**
  - Atualizada a ferramenta `buscar_trecho_analitico` para orquestrar busca híbrida transparente unindo FTS5 BM25 e similaridade vetorial densa.
  - Indicador do método de recuperação no cabeçalho dos resultados (`Híbrido RRF (BM25 + Vetorial)`).
- [x] **Suíte de Testes Automatizados (`tests/test_hybrid_rag.py`):**
  - 7 novos testes unitários e de integração cobrindo matemática do RRF, similaridade densa, recuperação fim a fim e respeito ao orçamento de tokens.
  - Suíte completa do projeto ampliada para 184 testes verdes (`184 passed in 10.70s`).

---

## Sprint 6: Módulo de Dívida Corporativa, Bonos & Ratings CMF
- [x] **Migration 022 (`migrations/sqlite/022_bonos_ratings.sql`):**
  - Criação das tabelas relacionais `cmf_bonos_emisiones` e `cmf_ratings_credito` com índices otimizados por RUT, ticker, agência, série e data.
- [x] **Ingestão de Bonos (`scripts/ingest/ingest_bonos.py`):**
  - Scraper de `pestania=42` (Prospectos de Bonos Corporativos) e `pestania=100` (Registro de Inscrição de Títulos de Dívida) com extração de séries, linhas, prazos, moedas e montantes.
- [x] **Ingestão de Ratings CMF (`scripts/ingest/ingest_ratings.py`):**
  - Scraper e parser de certificados oficiais de classificação de risco em `pestania=100`, extraindo agência (Fitch, Feller Rate, ICR, Humphreys), categoria (AAA a BBB), perspectivas (Estable, Positiva, Negativa) e fundamentos.
- [x] **Novas Ferramentas MCP (21 ferramentas no total):**
  - `buscar_titulos_divida(ticker_ou_rut, limit)`: Consulta de títulos, linhas de bonos autorizadas, séries e prospectos oficiais.
  - `buscar_rating_credito(ticker_ou_rut, limit)`: Histórico de classificações de risco e fundamentos analíticos.
- [x] **Integração no Orquestrador Semanal (`scripts/update_weekly.sh`):**
  - Inclusão das etapas de bonos e ratings na esteira semanal automatizada (15/15 etapas OK).
- [x] **Suíte de Testes Automatizados (`tests/test_bonos_ratings.py`):**
  - 15 novos testes unitários e de integração; base ampliada para **199 testes verdes** (`199 passed in 11.00s`).

---

## Status da Base e Próximas Frentes
- Todas as 22 migrations aplicadas e validadas (incluindo Módulo de Bonos & Ratings).
- 21 ferramentas MCP universais operacionais e documentadas.
- 100% de testes automatizados passando hermeticamente (199 testes).
- Orquestrador semanal e agendamento macOS launchd ativos.


