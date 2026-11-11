# Contas XBRL em `cmf_demonstrativos.conta`

Tags `ifrs-full` em minúsculas, sem namespace. Cobertura = nº de empresas (de 87) que reportam a tag. Para descobrir uma conta nova:

```sql
SELECT conta, count(*) n FROM cmf_demonstrativos
WHERE rut_empresa = :rut AND periodo = :p AND conta LIKE '%inventor%' GROUP BY 1;
```

Fluxos (DRE/DFC) = YTD; posições (balanço) = fim do período. Valores em milhares.

## DRE (fluxo)
| Métrica | Tag | Cobertura |
|---|---|---|
| Receita | `revenue` (alt.: `revenuefromsaleofgoods`) | 80 |
| Custo | `costofsales` | 71 |
| Lucro bruto | `grossprofit` | 75 |
| Despesa administrativa | `administrativeexpense` | 78 |
| Resultado operacional (EBIT) | `profitlossfromoperatingactivities` | ~87 |
| Receita / custo financeiro | `financeincome` / `financecosts` | 84 / 86 |
| Lucro antes de imposto | `profitlossbeforetax` | 87 |
| Imposto | `incometaxexpensecontinuingoperations` | 86 |
| Lucro (total) | `profitloss` | 87 |
| Lucro ao controlador | `profitlossattributabletoownersofparent` | 85 |
| Minoritários | `profitlossattributabletononcontrollinginterests` | 75 |
| LPA básico | `basicearningslosspershare` | 86 |
| D&A | `depreciationandamortisationexpense` (alt.: `depreciationexpense` + `amortisationexpense`) | 81 |
| Despesa de pessoal | `employeebenefitsexpense` | 70 |

## Balanço (posição)
| Métrica | Tag |
|---|---|
| Caixa e equivalentes | `cashandcashequivalents` |
| Contas a receber | `tradeandothercurrentreceivables` |
| Estoques | `inventories` |
| Ativo circulante / total | `currentassets` / `assets` |
| PP&E | `propertyplantandequipment` |
| Intangível / goodwill | `intangibleassetsotherthangoodwill` / `goodwill` |
| Investimentos em coligadas | `investmentaccountedforusingequitymethod` |
| Passivos financeiros CP / LP | `othercurrentfinancialliabilities` / `othernoncurrentfinancialliabilities` |
| Arrendamentos CP / LP | `currentleaseliabilities` / `noncurrentleaseliabilities` |
| Fornecedores | `tradeandothercurrentpayables` |
| Passivo circulante / não circ. / total | `currentliabilities` / `noncurrentliabilities` / `liabilities` |
| Patrimônio / ao controlador | `equity` / `equityattributabletoownersofparent` |
| Nº de ações | `numberofsharesissuedandfullypaid`, `numberofsharesoutstanding` |

**Dívida:** `vw_balanco_cl.divida_cp + divida_lp` = passivos financeiros (podem incluir arrendamentos e derivativos). Para dívida bancária estrita tente `currentborrowingsandcurrentportionofnoncurrentborrowings`, `longtermborrowings`, `borrowings` (cobertura parcial) e diga a escolha na resposta.

## DFC (fluxo)
| Métrica | Tag |
|---|---|
| CFO | `cashflowsfromusedinoperatingactivities` (variação *antes de impostos*: `cashflowsfromusedinoperations`) |
| CFI / CFF | `cashflowsfromusedininvestingactivities` / `cashflowsfromusedinfinancingactivities` |
| Capex PP&E | `purchaseofpropertyplantandequipmentclassifiedasinvestingactivities` |
| Dividendos pagos | `dividendspaidclassifiedasfinancingactivities` (Copec e outras usam `dividendspaidclassifiedasoperatingactivities`; a view já faz o fallback) |
| Captação / amortização de dívida | `proceedsfromborrowingsclassifiedasfinancingactivities` / `repaymentsofborrowingsclassifiedasfinancingactivities` |
| Impostos pagos | `incometaxespaidrefundclassifiedasoperatingactivities` |
| Juros pagos | `interestpaidclassifiedasfinancingactivities` |
| Pagamento de arrendamento | `paymentsofleaseliabilitiesclassifiedasfinancingactivities` |

## Alertas
- Empresas diferentes escolhem tags alternativas: se uma métrica vier NULL, procure a tag vizinha antes de concluir que não existe.
- Bancos/seguradoras usam tags próprias (margem financeira, provisões) — `revenue`/`grossprofit` costumam faltar.
- D&A pode vir negativo em algumas empresas (ex.: TRICOT); as views usam `ABS()`.
