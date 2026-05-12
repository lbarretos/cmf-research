# CMF Research — Database Testing & Validation Sprint

**Objetivo:** Validar o pipeline end-to-end contra o banco Neon PostgreSQL em cloud e ter a base de dados acessível para pesquisa de documentos CMF Chile.  
**Data:** 2026-05-12  
**Branch:** main

---

## Estado atual (auditado em 2026-05-12)

### Pronto (revisado no código)
| Componente | Arquivo | Status |
|---|---|---|
| Schema companies_cl | migrations/001 | ✅ |
| Schema cmf_docs | migrations/002 | ✅ |
| Schema cmf_ingest_state | migrations/003 | ✅ |
| Schema cmf_sanciones + link | migrations/004-005 | ✅ |
| Ferramenta de migration | scripts/run_migrations.py | ✅ |
| Seed watchlist → DB | scripts/seed_companies.py | ✅ |
| Scraper Hechos Esenciales | scripts/ingest/ingest_hechos.py | ✅ |
| Scraper Sanciones | scripts/ingest/ingest_sanciones.py | ✅ |
| Helpers DB/watchlist | scripts/ingest/utils.py | ✅ |
| Watchlist CSV (5 empresas) | watchlist_cl.csv | ✅ |
| GitHub Actions (daily/weekly) | .github/workflows/ | ✅ |
| Pré-flight check portal | scripts/preflight/ | ✅ |
| CLAUDE.md com queries | CLAUDE.md | ✅ (leve desatualização) |

### Não testado / pendente
1. `.env` não existe — Neon URL não configurado localmente
2. Migrations não confirmadas como aplicadas ao Neon
3. `companies_cl` não confirmada como populada
4. Scrapers não rodaram end-to-end contra o Neon real
5. GitHub Secret `NEON_DATABASE_URL` — status desconhecido

---

## Issues identificados na revisão de código

### Issue 1 — DRY violation em ingest_sanciones.py (MÉDIO)
`WATCHLIST_TERMOS` é um dict hardcoded com 5 RUTs e termos de busca:
```python
WATCHLIST_TERMOS = {
    "93.007.000-9": ["sociedad quimica", "sqm"],
    ...
}
```
Não lê automaticamente `watchlist_cl.csv`. Quando novas empresas forem adicionadas ao CSV, o matching de sanções não as cobrirá automaticamente.

**Fix:** Derivar de `load_watchlist()` + campo `nome_cmf` normalizado.

### Issue 2 — BCHILE PENDENTE sem plano de resolução (BAIXO)
Banco de Chile (`97.004.000-5`) marcado como PENDENTE porque não está no portal de valores da CMF (regulado pela divisão bancária). O scraper atual ignora empresas PENDENTE — funcionalidade OK para o sprint atual, mas sem caminho para cobertura bancária.

### Issue 3 — PDF extraction ausente (BAIXO — Sprint 2)
`pdfplumber` está em `requirements.txt` mas não existe código de extração. Coluna `texto_extraido` sempre NULL. Sem esse campo, pesquisa full-text em hechos não é possível.

### Issue 4 — Insider trading (Art. 20) não implementado (MÉDIO — Sprint 2)
Endpoint documentado no CLAUDE.md, mas `ingest_art20.py` não existe. Feature de alto valor para pesquisa.

### Issue 5 — Smoke test com falso positivo potencial (BAIXO)
Em `ingest_hechos.py:159`:
```python
if len(docs) == 0 and dias > 30:
    print(f"SMOKE TEST FALHOU: 0 docs para {rut}")
```
Empresas sem hechos nos últimos N dias (ex: BCHILE se fosse ATIVO) causariam falha mesmo sendo comportamento normal.

---

## Sprint 1 — Teste e Validação (este sprint)

### Tarefas
1. Criar `.env` local com NEON_DATABASE_URL real
2. Rodar `run_migrations.py` → confirmar tabelas criadas
3. Rodar `seed_companies.py` → confirmar 4 empresas em companies_cl
4. Rodar `ingest_hechos.py` → confirmar docs em cmf_docs
5. Rodar `ingest_sanciones.py` → confirmar sanciones
6. Executar queries de validação (do CLAUDE.md)
7. Corrigir Issue 1 (WATCHLIST_TERMOS DRY)
8. Confirmar GitHub Secret configurado para Actions

### Definição de "pronto" para o Sprint 1
- `SELECT COUNT(*) FROM cmf_docs` retorna > 0
- `SELECT COUNT(*) FROM cmf_sanciones` retorna > 0
- Pelo menos 1 Hecho Esencial recente por empresa ATIVA retornado

---

## Sprint 2 — Expansão (próximo)
- PDF extraction via pdfplumber
- Ingest Art. 20 (Transacciones insider trading)
- Expandir watchlist além das 5 empresas iniciais
- Busca full-text em texto_extraido

---

---

## CEO REVIEW — Phase 1

### Premises Gate Result
- **P1 (PDF extraction Sprint 1 vs 2):** → TASTE DECISION (surface at Final Gate)
- **P2 (research interface):** → deferred to Sprint 2 scope
- **P3 (scraping vs. official API):** → RESOLVED by investigation. `api.cmfchile.cl` covers banking only. XBRL covers financial statements only. No official API exists for Hechos Esenciales of listed companies. **Scraping is the correct and only available approach.**

### Dream State Delta
```
NOW (2026-05-12):
  - Schema designed, scrapers written, 0 rows in DB
  - No .env configured, not validated end-to-end
  - 5 companies in CSV, 0 in cloud DB

AFTER SPRINT 1:
  - Neon populated: companies_cl (4 rows), cmf_docs (N rows), cmf_sanciones (N rows)
  - GitHub Actions running on schedule
  - SQL queries from CLAUDE.md returning data

12-MONTH IDEAL:
  - 30+ companies in watchlist
  - PDF text extracted → full-text search on hechos
  - Art. 20 insider trading integrated
  - Research interface (API or alerts layer)
```

### Existing Code Leverage Map
| Sub-problem | Existing Code | Status |
|---|---|---|
| DB connection | `utils.get_db()` | ✅ reused by all scripts |
| Watchlist loading | `utils.load_watchlist()` | ⚠️ NOT used by sanciones matching |
| Idempotent upsert | `utils.upsert()` | ✅ used consistently |
| ID generation | `utils.make_id()` | ✅ deterministic MD5 |
| Migrations | `IF NOT EXISTS` everywhere | ✅ safe to re-run |

### CEO Sections 1–10 (auto-decided)

**S1 — Strategic alignment:** Goal (research DB for CMF documents) is valid and scoped. Scraping approach confirmed as only option. ✅

**S2 — Error & Rescue Registry:**
| Failure Mode | Impact | Auto-decision |
|---|---|---|
| CMF portal unreachable | 0 hechos ingested, no error | Add to backlog → Sprint 2 (pragmatic) |
| CMF form structure changes | Silent zero-count | Add HTML hash check → Sprint 2 |
| Neon connection failure | sys.exit(1) | Acceptable — Actions will mark run failed |
| Name-match miss in sanciones | Watchlist company not matched | Mitigated by fix to WATCHLIST_TERMOS |

**S3 — Scope:** 5-company validation scope is correct for Sprint 1. BCHILE PENDENTE is acceptable. ✅

**S4 — Alternatives:** Scraping is the only option (confirmed). ✅

**S5 — Risk:** CMF portal availability is the main operational risk. No mitigation needed for Sprint 1. ✅

**S6 — Timeline:** Sprint 1 completable in 2–4 hours once NEON_DATABASE_URL is configured. ✅

**S7–S10:** No major issues for this focused data pipeline. ✅

### CEO "NOT in scope" for Sprint 1
- PDF text extraction
- Art. 20 insider trading
- Front-end / alerts layer
- Watchlist expansion beyond 5 companies
- HTML structure change detection

### CEO Completion Summary
```
Issues found: 3 (Issue 1 DRY critical, Issue 3 PDF taste, Issue 5 smoke test low)
CEO dual voice: [subagent-only] — Codex unavailable
Consensus: 5/6 confirmed, 1 taste decision (PDF scope)
```

---

## GSTACK REVIEW REPORT
| Review | Status | Findings |
|---|---|---|
| CEO | DONE | 3 issues (1 critical DRY, 1 taste PDF scope, 1 low smoke test) |
| Eng | DONE | 3 high (DRY, smoke test, ultima_data), 1 critical (SQL injection pattern), 2 medium |
| Design | skipped — no UI scope | — |
| DX | DONE | No QUICKSTART, stale preflight, silent watchlist.csv failure |

<!-- AUTONOMOUS DECISION LOG -->
## Decision Audit Trail

| # | Phase | Decision | Classification | Principle | Rationale | Rejected |
|---|-------|----------|-----------|-----------|----------|---------|
| 1 | CEO | P3: scraping vs API | Mechanical | P6 (bias to action + research) | Confirmed by investigation: no official API exists for Hechos Esenciales | Official API |
| 2 | CEO | P1: PDF extraction scope | Taste | — | Both options valid — surface at Final Gate | — |
| 3 | CEO | HTML change detection | Mechanical | P3 (pragmatic) | Deferred to Sprint 2; not needed for validation sprint | Sprint 1 |
| 4 | CEO | Retry logic | Mechanical | P3 (pragmatic) | Deferred to Sprint 2; Sprint 1 is local execution | Sprint 1 |
| 5 | Eng | SQL injection in upsert() | Mechanical | P1 (completeness) | Add table whitelist + column name regex; fix in Sprint 1 alongside WATCHLIST_TERMOS | Leave as-is |
| 6 | Eng | WATCHLIST_TERMOS DRY | Mechanical | P4 (DRY) | Remove hardcoded dict; derive from load_watchlist() + nome_cmf normalization | Keep hardcoded |
| 7 | Eng | Smoke test false positive | Mechanical | P1 (completeness) | Only apply smoke test on first ingest (dias == DIAS_PRIMEIRA_EXECUCAO) | Keep as-is |
| 8 | Eng | ultima_data on empty response | Mechanical | P1 (completeness) | Only update ultima_data when docs is non-empty | Keep as-is |
| 9 | Eng | Double commit (upsert + caller) | Mechanical | P5 (explicit) | Remove commit from upsert(); callers own transaction boundaries | Leave both commits |
| 10 | Eng | MD5 truncated ID | Mechanical | P3 (pragmatic) | Deferred to Sprint 2; no collision risk at current scale | Fix now |
| 11 | Eng | _rut_con_dv crash on malformed RUT | Mechanical | P1 (completeness) | Add RUT format guard in load_watchlist() | Leave unguarded |
| 12 | DX | No setup sequence documented | Mechanical | P5 (explicit) | Add QUICKSTART block to CLAUDE.md (5 commands in order) | Leave undocumented |
| 13 | DX | Bare open() on watchlist CSV | Mechanical | P1 (completeness) | Add FileNotFoundError with helpful message | Leave as-is |
| 14 | DX | Stale preflight script text | Mechanical | P5 (explicit) | Update check_cmf_portal.py to reflect implemented endpoints | Leave stale |
