# CMF Research Database

Pipeline local de dados e motor de inteligência analítica sobre empresas abertas chilenas listadas na Bolsa de Santiago e reguladas pela **Comisión para el Mercado Financiero (CMF Chile)**. 

Cobre **9 seções regulatórias completas da CMF**, dados cadastrais/notariais, governança corporativa, histórico acionário detalhado por séries, transações societárias (Art. 12 e Art. 20), demonstrações contábeis IFRS padronizadas e uma **Engine RAG de alta fidelidade** com mais de 137 mil chunks de relatórios anuais e análises razoáveis indexados em BM25/FTS5 com citação de página.

Projeto irmão de [cvm-research](https://github.com/lbarretos/cvm-research) (Brasil/CVM).

> **Backend:** 100% SQLite local (`data/cmf_research.db`) em modo WAL — sem nuvem, sem custos de API externa, dados persistidos localmente.

---

## 1. O que Coleta (9 Seções CMF + Eventos Regulatórios)

| Seção CMF | Portal CMF | Tabela SQLite | O que armazena |
|---|---|---|---|
| **Constituição Legal** | `pestania=2` | `cmf_constitucion_legal` | Escritura pública, Notaría, Fojas, Nro Registro de Comércio, Diário Oficial, autorizações. |
| **Hechos Esenciales** | `pestania=1` | `cmf_docs` | 15 anos de comunicados de fatos relevantes com links diretos para PDF e texto extraído. |
| **Análisis Razonado (MD&A)** | `pestania=3` | `cmf_docs` & `cmf_doc_chunks` | Relatórios de análise da administração trimestrais, segmentados em janelas de 600 tokens com página. |
| **Estados Financeiros IFRS** | `pestania=3` | `cmf_financials` & `cmf_demonstrativos` | DRE, Balanço Patrimonial e DFC completos, contas IFRS padronizadas de 2017 a 2026. |
| **Estrutura Acionária** | `pestania=5` / `pestania=21` | `cmf_accionistas` | 12 maiores acionistas por fechamento (trimestral/anual), número de ações, percentual e série (A, B, AA). |
| **Filiais e Coligadas** | `pestania=33` | `cmf_filiales_eeff` | Subsidiárias com demonstrações financeiras próprias arquivadas na CMF e links de download. |
| **Governança & Executivos** | `pestania=46` / `pestania=47` | `cmf_directores_ejecutivos` | Composição completa do conselho de administração e gerentes de primeira linha com data de nomeação. |
| **Memorias Anuais** | `pestania=49` | `cmf_docs` & `cmf_doc_chunks` | Relatórios anuais integrais (2018–2025), extraídos e indexados para busca analítica com página exata. |
| **Atas de Assembleias** | `pestania=78` / `pestania=79` | `cmf_docs` | Atas Ordinárias e Extraordinárias com deliberações de dividendos, aumento de capital e estatutos. |
| **Insider Trading (Art. 20)** | Módulo Art. 20 | `cmf_art20` | Transações de diretores, gerentes e controladores (compra, venda, volume, preço). |
| **Sanções CMF** | Sanciones | `cmf_sanciones` | Histórico de multas regulatórias aplicadas pela CMF em CLP e UF. |
| **Eventos Artigo 12** | Ley 18.045 | `cmf_art12_eventos` | Detecção algorítmica de cruzamentos de limiar de 10% e transações em blocos de 5% de ações. |
| **Títulos de Dívida & Bonos** | `pestania=42` / `pestania=100` | `cmf_bonos_emisiones` | Emissões corporativas, prospectos, séries (AE, AC, R), linhas de bonos e escrituras. |
| **Ratings de Crédito** | `pestania=100` | `cmf_ratings_credito` | Classificações de risco oficiais de agências (Fitch, Feller Rate, ICR, Humphreys). |

---

## 2. Guia de Inicialização e Replicação do Zero (Nova Máquina)

O projeto é **100% autônomo, local e portátil**: não depende de containers Docker, contas em nuvem ou bancos pagos. Para configurar em outro computador e extrair a base completa:

### Pré-requisitos
* **Python 3.10+** instalado.
* **Ferramentas CLI auxiliares:**
  * **macOS:** `brew install jq poppler tesseract tesseract-lang`
  * **Linux (Ubuntu/Debian):** `sudo apt install jq poppler-utils tesseract-ocr tesseract-ocr-spa`
  *(Nota: poppler e tesseract são necessários apenas para OCR de documentos digitalizados em papel; sem eles, 95%+ dos documentos nativos digitais ainda são extraídos normalmente via pdfplumber/pypdf).*

### Passo 1: Clonar e Rodar o Setup Automático (~2 minutos)
```bash
git clone https://github.com/lbarretos/cmf-research.git
cd cmf-research
./setup.sh
```

O script [`./setup.sh`](file:///Users/lucasbarreto/Documents/cmf-research/setup.sh) executa automaticamente:
1. Instalação das dependências Python (`requirements.txt`).
2. Criação do banco local `data/cmf_research.db` com aplicação das **21 migrations SQL**.
3. Ativação do modo WAL (`PRAGMA journal_mode=WAL`) e foreign keys.
4. População da watchlist das 91 empresas chilenas a partir do `watchlist_cl.csv`.
5. Configuração automática do MCP Server no Claude Code (`~/.claude.json`) e Claude Desktop.
6. Instalação do agendamento semanal unificado no `launchd` (se macOS).

---

### Passo 2: Extrair os Dados para o Banco Local

Após o setup, a nova máquina pode extrair os dados de três formas:

#### Opção A: Orquestrador Semanal Unificado (Recomendado)
Executa a esteira sequencial das 9 seções regulatórias, com rate limiting respeitoso e lock atômico:
```bash
bash scripts/update_weekly.sh
```

#### Opção B: Carga Inicial de Relatórios Históricos Analíticos (2018–2026)
Para baixar relatórios anuais integrais e análises da administração para o motor RAG:
```bash
# Relatórios anuais (Memorias) de todas as 91 empresas:
python scripts/ingest/ingest_memorias.py --desde-ano 2018

# Análises da administração (Análisis Razonado / MD&A):
python scripts/ingest/ingest_analisis_razonado.py --desde-ano 2018
```

#### Opção C: Ingestores Pontuais em Segundo Plano
```bash
python scripts/ingest/ingest_hechos.py &         # Hechos Esenciales (15 anos)
python scripts/ingest/ingest_art20.py &          # Art. 20 Insider Trading
python scripts/ingest/ingest_sanciones.py &      # Sanções CMF
python scripts/ingest/ingest_actas.py &          # Atas de assembleia
python scripts/ingest/ingest_constitucion.py &   # Dados notariais e escrituras
python scripts/ingest/ingest_directores.py &     # Governança e conselho
python scripts/ingest/ingest_filiales.py &       # Subsidiárias com EEFF
python scripts/ingest/ingest_accionistas.py &    # 12 maiores acionistas (2018–2026)
python scripts/analysis/detect_art12.py &        # Detecção de limiares do Art. 12
```

#### Opção D: Backfill de Demonstrativos Financeiros IFRS (XBRL-first)
O pipeline financeiro adota arquitetura **XBRL-first**: baixa os arquivos `.xbrl` oficiais diretamente da CMF, processa as tags IFRS internacionais e extrai a linha de D&A da reconciliação do método indireto (IAS 7.20), garantindo que `EBITDA = EBIT + D&A` seja calculado com precisão tanto para companhias de método direto quanto indireto.

Para rodar o histórico completo (10 anos / ~40 trimestres para as 91 empresas):
```bash
# 10 anos completos (apenas consolidado — recomendado para valuation):
caffeinate -i python scripts/ingest/ingest_financials.py --apenas-consolidado

# Em background com nohup (tempo estimado: ~4h30):
nohup python -u scripts/ingest/ingest_financials.py --apenas-consolidado > ingest_financials.log 2>&1 &

# Ou filtrar por ano específico / empresa:
python scripts/ingest/ingest_financials.py --ano 2024 --apenas-consolidado
python scripts/ingest/ingest_financials.py --rut 93.007.000-9
```

#### Opção E: Indexação RAG de Atas de Assembleias (Actas)
Para indexar os PDFs de atas já extraídos na tabela de chunks para busca semântica:
```bash
python scripts/ingest/chunk_extracted_actas.py
```

#### Opção F: Orquestrador de Carga Pesada Histórica (XBRL 10 Anos + RAG + Docs)
Para executar a esteira pesada completa (XBRL 10 anos consolidado, Memorias 2018–2025, Análisis Razonado, extração de texto e checkpoint WAL) com proteção contra sleep (`caffeinate`) e lock atômico:
```bash
# Iniciar em background:
bash scripts/run_heavy_extraction.sh &

# Monitorar estado e contagens em tempo real:
bash scripts/run_heavy_extraction.sh --status

# Interromper se necessário:
bash scripts/run_heavy_extraction.sh --stop
```

> **Idempotência Garantida:** Todos os scrapers usam identificadores determinísticos (MD5) e cláusulas de upsert (`INSERT OR IGNORE` / `ON CONFLICT DO UPDATE`). Se a execução for interrompida a qualquer momento (queda de rede, fechamento de terminal), basta rodar novamente: **nenhum registro é duplicado e o processo retoma de onde parou**.

---

## 3. Ferramentas MCP (21 Ferramentas Universais)

O servidor MCP (`scripts/mcp/cmf_mcp.py`) disponibiliza 21 ferramentas com suporte a **resolução universal de identificadores** (aceita Ticker oficial como `FALABELLA`, `SQM`, `CENCOSUD`, RUT formatado `93.007.000-9` ou apelidos):

### RAG & Documentos
* `buscar_trecho_analitico(query, rut, tipo_doc, periodo, limit, max_tokens_budget)`: Busca textual avançada via FTS5 BM25 sobre chunks com metadados de página e respeita estritamente o orçamento de tokens.
* `buscar_documentos(rut, desde, ate, tipo, categoria, limit)`: Consulta Hechos Esenciales e relatórios da CMF por empresa, data e categoria temática.
* `ler_documento(doc_id)`: Recupera a íntegra do texto extraído de um documento específico pelo seu ID.
* `buscar_texto(termo, rut, limit)`: Busca lexical rápida via FTS5 ou LIKE em PDFs extraídos.

### Governança & Cadastro
* `mapear_grupo_economico(grupo, ticker)`: Mapeamento de controle societário, pirâmide acionária (% direta e via filiais), veículos de topo, conselheiros cruzados (*interlocking directorates*) e alertas do Artigo 12.
* `buscar_constitucion(rut)`: Consulta notaria, data da escritura, registro de comércio e decreto de autorização.
* `buscar_directores(rut, tipo)`: Retorna lista de conselheiros (Directorio) e gerentes executivos principais.
* `buscar_accionistas(rut, periodo, serie)`: Retorna os maiores acionistas por período e distribuição por classes de ações.
* `buscar_filiais(rut, periodo)`: Lista subsidiárias registradas com balanços arquivados na CMF.
* `buscar_actas(rut, tipo_junta, limit)`: Localiza atas de assembleias ordinárias ou extraordinárias.

### Dívida Corporativa & Crédito
* `buscar_titulos_divida(ticker_ou_rut, limit)`: Títulos de dívida corporativa, linhas autorizadas, séries (AE, AC, R), prazos, moedas e prospectos oficiais arquivados na CMF.
* `buscar_rating_credito(ticker_ou_rut, limit)`: Classificações de risco oficiais das agências reguladas (Fitch, Feller Rate, ICR, Humphreys), notas (AAA a BBB), perspectivas e fundamentos analíticos.

### Finanças & Transações
* `buscar_financeiros(rut, periodo)`: Dados sintéticos consolidados (Receita, EBITDA, Lucro Líquido, Caixa, Dívida Líquida, Capex).
* `buscar_serie_financeira(rut, conta, desde, ate, tipo)`: Série histórica de qualquer linha contábil IFRS (ex: "Ingresos de actividades ordinarias").
* `buscar_transacoes(rut, desde, ate, tipo, categoria, limit)`: Transações de insiders (Art. 20) com cargo, preço e quantidade.
* `buscar_movimentacoes_acionarias(rut, desde, ate, limit)`: Combina transações Art. 20 com Hechos Esenciales acionários.
* `buscar_transacoes_art12(rut, tipo_evento, limit)`: Eventos regulatórios de limiar acionário (entradas/saídas de bloco relevante).
* `buscar_sancoes(rut)`: Processos sancionatórios e multas em UF aplicadas pela CMF.

### Inspeção de Dados
* `listar_empresas()`: Catálogo das 91 empresas chilenas acompanhadas na watchlist.
* `list_tables()`: Relação das tabelas e quantidade de registros no banco SQLite local.
* `describe_table(table)`: Estrutura de colunas, tipos e índices de uma tabela.
* `query(sql, limit)`: Execução de consultas SQL `SELECT` arbitrárias (somente leitura).

---

## 4. Conexão MCP nos Clientes de IA

### Claude Code (`~/.claude.json`)
```json
{
  "mcpServers": {
    "cmf-research": {
      "type": "stdio",
      "command": "/Users/lucasbarreto/Documents/cmf-research/.venv/bin/python3",
      "args": [
        "/Users/lucasbarreto/Documents/cmf-research/scripts/mcp/cmf_mcp.py"
      ],
      "env": {
        "SQLITE_PATH": "/Users/lucasbarreto/Documents/cmf-research/data/cmf_research.db"
      }
    }
  }
}
```

### Claude Desktop (`claude_desktop_config.json`)
Adicionado em `~/Library/Application Support/Claude/claude_desktop_config.json`:
```json
{
  "mcpServers": {
    "cmf-research": {
      "command": "/Users/lucasbarreto/Documents/cmf-research/.venv/bin/python3",
      "args": [
        "/Users/lucasbarreto/Documents/cmf-research/scripts/mcp/cmf_mcp.py"
      ],
      "env": {
        "SQLITE_PATH": "/Users/lucasbarreto/Documents/cmf-research/data/cmf_research.db"
      }
    }
  }
}
```

### Antigravity IDE & Cursor
- **Antigravity:** Registrado em `~/.gemini/config/mcp_config.json` e integrado com lazy-loading de ferramentas.
- **Cursor:** Configurado em `.cursor/mcp.json`.

---

## 5. Engine RAG & Chunking

1. **Chunking Estruturado:**
   - Janelas deslizantes de **600 tokens** (aproximadamente 2.400 caracteres) com overlap de **100 tokens**.
   - Preservação estrita dos números de página original (`pagina_inicio`, `pagina_fim`) e seções detectadas.
   - Streaming em baixa memória via `pypdf`, com fallback OCR suave para páginas escaneadas.
2. **Indexação FTS5 (BM25):**
   - Tabela virtual `cmf_doc_chunks_fts` com pesos por conteúdo e cabeçalhos de seção.
   - Latência sub-10ms em mais de 100.000 chunks indexados.
3. **Exportador para Bancos Vetoriais:**
   - `scripts/export/export_rag.py` permite exportar chunks para **ChromaDB**, **Qdrant**, **LlamaIndex** ou arquivo **JSONL**.

```bash
# Exportar base para JSONL compatível com vector databases
python scripts/export/export_rag.py --format jsonl --output chunks_export.jsonl
```

---

## 6. Sincronização e Automação Recorrente (macOS Launchd)

Para manter a base de dados sincronizada automaticamente sem intervenção manual, o projeto utiliza um orquestrador semanal com controle atômico de lock e verificação de vencimento:

```bash
# Instalar ou atualizar o agendamento semanal no launchd
bash scripts/install_weekly_launchd.sh

# Verificar o estado atual e último sucesso
bash scripts/install_weekly_launchd.sh --status

# Forçar uma execução de atualização imediata
bash scripts/install_weekly_launchd.sh --run-now

# Desinstalar o agendamento
bash scripts/install_weekly_launchd.sh --uninstall
```

O script `scripts/update_weekly.sh` roda de forma incremental e ordenada:
1. `seed_companies.py` (watchlist de 91 empresas)
2. `ingest_hechos.py` (novos Hechos Esenciales)
3. `ingest_art20.py` (novas transações de insiders)
4. `ingest_sanciones.py` (novas sanções publicadas)
5. `ingest_actas.py` (novas atas de assembleias)
6. `ingest_financials.py` (demonstrativos trimestrais)
7. `ingest_constitucion.py` (atualizações societárias)
8. `ingest_directores.py` (renovações de diretoria)
9. `ingest_filiales.py` (novas filiais)
10. `ingest_accionistas.py` (fechamentos acionários)
11. `detect_art12.py` (detecção de compras/vendas de blocos)
12. `ingest_bonos.py` (emissões corporativas, séries e prospectos de bônus)
13. `ingest_ratings.py` (certificados de classificação de risco e notas de crédito)
14. `extract_docs.py` (extração de texto de novos documentos)
15. `PRAGMA wal_checkpoint(TRUNCATE)` (limpeza e compactação do WAL do SQLite)
16. `notify_telegram.py` (envio de aviso de sucesso ou falha via bot do Telegram)

### Notificações via Telegram (opcional)

Ao término de cada execução (sucesso ou falha), uma notificação é enviada para o Telegram.

1. Obtenha o **Token** com [@BotFather](https://t.me/BotFather) e seu **Chat ID** (ex: via [@userinfobot](https://t.me/userinfobot)).
2. Configure as credenciais no `.env` do projeto ou globalmente em `~/.telegram_notifier.env`:
   ```bash
   TELEGRAM_BOT_TOKEN="123456789:ABCdefGHI..."
   TELEGRAM_CHAT_ID="12345678"
   ```
3. Teste a conexão:
   ```bash
   .venv/bin/python scripts/notify_telegram.py --test
   ```
*(Caso não configurado, a notificação é silenciada automaticamente).*

---

## 7. Estrutura do Repositório

```
data/
  cmf_research.db              # Banco SQLite local (modo WAL)
migrations/sqlite/             # 21 migrations SQL idempotentes
scripts/
  ingest/                      # Scrapers das seções regulatórias da CMF
    ingest_constitucion.py
    ingest_accionistas.py
    ingest_directores.py
    ingest_filiales.py
    ingest_memorias.py
    ingest_analisis_razonado.py
    ingest_hechos.py
    ingest_art20.py
    ingest_sanciones.py
    ingest_actas.py
    ingest_financials.py
    extract_docs.py
    chunking.py                # Engine de chunking estruturado 600t/100o
  analysis/
    detect_art12.py            # Detector de limiares acionários (Art. 12)
  export/
    export_rag.py              # Exportador RAG para Chroma/Qdrant/JSONL
  mcp/
    cmf_mcp.py                 # Servidor MCP stdio com 18 ferramentas
  update_weekly.sh             # Orquestrador semanal completo
  install_weekly_launchd.sh    # Instalador do launchd no macOS
tests/                         # Suíte de testes (126 testes de estresse e validação)
  test_stress_gate0.py         # Portão 0: Concorrência SQLite WAL e resiliência HTTP
  test_stress_gate1.py         # Portão 1: Idempotência, multi-séries e Text-to-SQL
  test_stress_gate2.py         # Portão 2: Streaming de memória, resiliência e OCR
  test_stress_gate3.py         # Portão 3: Holdings complexas e benchmark Art. 12
  test_stress_gate4.py         # Portão 4: Latência FTS5, context budget e RAG Triad
  test_mcp_tools.py            # Testes unitários das ferramentas MCP
```

---

## 8. Suíte de Testes

Todos os testes podem ser executados via pytest:

```bash
pytest -v
# 126 passed in ~40s
```

## Licença

MIT
