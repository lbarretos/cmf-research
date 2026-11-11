# Pesquisa operacional histórica (RAG)

Fontes por tipo de pergunta:

| Quer saber | `tipo_doc` | Periodicidade | Observação |
|---|---|---|---|
| Por que receita/margem/lucro mudou no trimestre | `analisis_razonado` | trimestral, 2018-Q1+ (54 empresas) | texto de MD&A; é o melhor ponto de partida |
| Estratégia, capacidade, operação, riscos, ESG, governança | `memoria` | anual, 2018–2025 (91 empresas) | NCG 461 a partir de 2021 |
| Deliberações de assembleia | `acta_junta` | 2024+ (67 empresas) | poucos anos |

**Estratégia de busca:** (1) `buscar_trecho_analitico` com termo específico + `tipo_doc` + `rut` + `periodo`, `limit=3`; (2) se vazio, troque sinônimos ou amplie o período antes de aumentar o limite; (3) para tendência histórica, rode a mesma busca em 3–4 períodos (um por ano) e compare — não puxe tudo de uma vez.

## Termos em espanhol por tema

| Tema | Termos de busca |
|---|---|
| Volumes / vendas físicas | `volumen de ventas`, `toneladas`, `unidades vendidas`, `despachos`, `ventas físicas` |
| Preços | `precio promedio`, `precio de venta`, `precios realizados`, `tarifa` |
| Produção / capacidade | `producción`, `capacidad instalada`, `utilización`, `factor de planta`, `expansión` |
| Custos | `costo unitario`, `costos de producción`, `costo de energía`, `inflación de costos`, `eficiencias` |
| Margens | `margen bruto`, `margen EBITDA`, `margen operacional` |
| Capex / projetos | `inversiones`, `plan de inversiones`, `proyecto`, `capex`, `puesta en marcha` |
| Dívida / liquidez | `deuda financiera`, `covenant`, `refinanciamiento`, `bonos`, `clasificación de riesgo` |
| Varejo / consumo | `ventas mismas tiendas`, `same store sales`, `tráfico`, `ticket promedio`, `e-commerce` |
| Energia | `generación`, `GWh`, `precio spot`, `contratos PPA`, `hidrología` |
| Mineração / commodities | `ley del mineral`, `cobre`, `litio`, `yodo`, `precio del litio`, `guía` |
| Guidance / perspectivas | `perspectivas`, `proyección`, `esperamos`, `estimamos`, `para el año`, `guía` |
| Riscos | `factores de riesgo`, `riesgo de tipo de cambio`, `riesgo regulatorio`, `riesgo climático` |
| Estratégia | `plan estratégico`, `visión`, `pilares`, `objetivos` |
| Pessoas / segurança | `dotación`, `trabajadores`, `accidentabilidad`, `rotación` |

## Padrões FTS5 úteis (via `query` ou `buscar_texto`)

```sql
-- frase exata + proximidade
... MATCH '"precio del litio"'
... MATCH 'NEAR(volumen toneladas, 8)'
-- booleano e prefixo
... MATCH 'capex AND (expansión OR proyecto) NOT covid'
... MATCH 'invers*'
```
```sql
-- consulta manual com página e relevância (use LIMIT pequeno)
SELECT k.ticker, k.periodo, k.pagina_inicio, k.pagina_fim, substr(k.texto,1,400) trecho
FROM cmf_doc_chunks_fts f JOIN cmf_doc_chunks k ON k.rowid=f.rowid
WHERE cmf_doc_chunks_fts MATCH '"volumen de ventas"'
  AND k.tipo_doc='analisis_razonado' AND k.ticker='CCU'
ORDER BY bm25(cmf_doc_chunks_fts) LIMIT 3;
```

## Citação

Sempre: `<Documento> <período> <TICKER>, págs. <pagina_inicio>–<pagina_fim>`. Chunks de início de PDF costumam ser notas contábeis genéricas — se o trecho não responde, descarte e refine o termo em vez de citá-lo.

## Limites

- `analisis_razonado` cobre 54 de 91 empresas; confira `scripts/coverage.py` antes de afirmar ausência.
- Valores citados no texto vêm do documento (podem estar em outra unidade/moeda que as views); reconcilie com `fin_summary.py` quando comparar.
- Textos de análise são a visão da administração, não verificada.
