"""
Motor de Detecção e Auditoria do Artigo 12 da Ley de Mercado de Valores (Ley 18.045 Chile).

Regras Regulatórias Auditadas:
1. Limiar de 10%: Aquisição direta ou indireta que permita alcançar 10% ou mais das ações emitidas.
2. Variação em Bloco de 5%: Para detentores de >= 10%, variações (aumento ou redução) de pelo menos 5.0% de participação.
3. Comunicações Formais: Hechos esenciales e comunicados de mudanças no controle acionário.

Uso:
  python scripts/analysis/detect_art12.py                     # audita todas as empresas
  python scripts/analysis/detect_art12.py --ticker SQM-B      # audita empresa específica
  python scripts/analysis/detect_art12.py --dry-run
"""
import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).parents[1] / "ingest"))
from utils import get_db, make_id, upsert


def detect_art12_changes(conn, rut_empresa: Optional[str] = None) -> List[Dict]:
    """
    Analisa as séries temporais de estrutura acionária em cmf_accionistas
    e identifica eventos que violam ou acionam o Artigo 12.
    """
    where_clause = "WHERE rut_empresa = ?" if rut_empresa else ""
    params = [rut_empresa] if rut_empresa else []

    # 1. Busca períodos distintos ordenados cronologicamente por empresa
    query_periods = f"""
        SELECT DISTINCT rut_empresa, ticker, periodo
        FROM cmf_accionistas
        {where_clause}
        ORDER BY rut_empresa, periodo ASC
    """
    empresa_periodos = conn.execute(query_periods, params).fetchall()

    # Agrupa períodos por empresa
    timeline: Dict[str, List[str]] = {}
    ticker_map: Dict[str, str] = {}
    for row in empresa_periodos:
        r_rut = row["rut_empresa"]
        timeline.setdefault(r_rut, []).append(row["periodo"])
        if row["ticker"]:
            ticker_map[r_rut] = row["ticker"]

    eventos = []

    # 2. Compara trimestres consecutivos (periodo_anterior -> periodo_atual)
    for r_rut, periodos in timeline.items():
        if len(periodos) < 2:
            # Se só tem 1 período, verifica se já há acionistas com >= 10% para registro de baseline
            query_single = """
                SELECT nombre_accionista, rut_accionista, pct_propiedad, serie
                FROM cmf_accionistas
                WHERE rut_empresa = ? AND periodo = ? AND serie = 'TOTAL' AND pct_propiedad >= 10.0
            """
            for acc in conn.execute(query_single, [r_rut, periodos[0]]).fetchall():
                evt_id = make_id(r_rut, periodos[0], acc["nombre_accionista"], "BASELINE_10_PCT")
                eventos.append({
                    "id": evt_id,
                    "rut_empresa": r_rut,
                    "ticker": ticker_map.get(r_rut, ""),
                    "nombre_accionista": acc["nombre_accionista"],
                    "rut_accionista": acc["rut_accionista"],
                    "periodo_anterior": None,
                    "periodo_atual": periodos[0],
                    "pct_anterior": None,
                    "pct_atual": float(acc["pct_propiedad"]),
                    "delta_pct": float(acc["pct_propiedad"]),
                    "tipo_evento": "CRUZO_10_PCT",
                    "descricao_evento": f"Acionista qualificado (>=10%) registrado no baseline com {acc['pct_propiedad']:.2f}% de participação.",
                    "doc_fonte_id": None,
                })
            continue

        for i in range(1, len(periodos)):
            p_prev = periodos[i - 1]
            p_curr = periodos[i]

            # Carrega posições TOTAL de ambos os períodos
            query_acc = """
                SELECT nombre_accionista, rut_accionista, pct_propiedad
                FROM cmf_accionistas
                WHERE rut_empresa = ? AND periodo = ? AND serie = 'TOTAL'
            """
            map_prev = {r["nombre_accionista"]: r for r in conn.execute(query_acc, [r_rut, p_prev]).fetchall()}
            map_curr = {r["nombre_accionista"]: r for r in conn.execute(query_acc, [r_rut, p_curr]).fetchall()}

            all_names = set(map_prev.keys()).union(set(map_curr.keys()))

            for name in all_names:
                prev_info = map_prev.get(name)
                curr_info = map_curr.get(name)

                prev_pct = float(prev_info["pct_propiedad"]) if prev_info and prev_info["pct_propiedad"] is not None else 0.0
                curr_pct = float(curr_info["pct_propiedad"]) if curr_info and curr_info["pct_propiedad"] is not None else 0.0
                rut_acc = curr_info["rut_accionista"] if curr_info else (prev_info["rut_accionista"] if prev_info else None)

                delta = curr_pct - prev_pct

                # Regra 1: Cruzamento do limiar de 10%
                if prev_pct < 10.0 and curr_pct >= 10.0:
                    evt_id = make_id(r_rut, p_curr, name, "CRUZO_10_PCT_ALTA")
                    eventos.append({
                        "id": evt_id,
                        "rut_empresa": r_rut,
                        "ticker": ticker_map.get(r_rut, ""),
                        "nombre_accionista": name,
                        "rut_accionista": rut_acc,
                        "periodo_anterior": p_prev,
                        "periodo_atual": p_curr,
                        "pct_anterior": prev_pct,
                        "pct_atual": curr_pct,
                        "delta_pct": round(delta, 2),
                        "tipo_evento": "CRUZO_10_PCT",
                        "descricao_evento": f"Atingiu o limiar de controle relevante do Art. 12: passou de {prev_pct:.2f}% para {curr_pct:.2f}% (+{delta:.2f}%).",
                        "doc_fonte_id": None,
                    })

                elif prev_pct >= 10.0 and curr_pct < 10.0:
                    evt_id = make_id(r_rut, p_curr, name, "CRUZO_10_PCT_BAIXA")
                    eventos.append({
                        "id": evt_id,
                        "rut_empresa": r_rut,
                        "ticker": ticker_map.get(r_rut, ""),
                        "nombre_accionista": name,
                        "rut_accionista": rut_acc,
                        "periodo_anterior": p_prev,
                        "periodo_atual": p_curr,
                        "pct_anterior": prev_pct,
                        "pct_atual": curr_pct,
                        "delta_pct": round(delta, 2),
                        "tipo_evento": "CRUZO_10_PCT",
                        "descricao_evento": f"Caiu abaixo do limiar relevante do Art. 12: reduziu de {prev_pct:.2f}% para {curr_pct:.2f}% ({delta:.2f}%).",
                        "doc_fonte_id": None,
                    })

                # Regra 2: Variação em bloco de 5.0% por detentor qualificado (>=10%)
                elif prev_pct >= 10.0 and curr_pct >= 10.0 and abs(delta) >= 5.0:
                    evt_id = make_id(r_rut, p_curr, name, "VARIACAO_5_PCT")
                    direcao = "Aumento" if delta > 0 else "Redução"
                    eventos.append({
                        "id": evt_id,
                        "rut_empresa": r_rut,
                        "ticker": ticker_map.get(r_rut, ""),
                        "nombre_accionista": name,
                        "rut_accionista": rut_acc,
                        "periodo_anterior": p_prev,
                        "periodo_atual": p_curr,
                        "pct_anterior": prev_pct,
                        "pct_atual": curr_pct,
                        "delta_pct": round(delta, 2),
                        "tipo_evento": "VARIACAO_5_PCT",
                        "descricao_evento": f"{direcao} substancial de participação conforme Art. 12: variou {delta:+.2f}% (de {prev_pct:.2f}% para {curr_pct:.2f}%).",
                        "doc_fonte_id": None,
                    })

    # 3. Regra 3: Cruzamento com Hechos Esenciales classificados como movimentação acionária relevante
    query_he = f"""
        SELECT id, rut_empresa, ticker, fecha, tipo, descripcion
        FROM cmf_docs
        WHERE (categoria = 'accionario' OR descripcion LIKE '%cambios en la propiedad%' OR descripcion LIKE '%art%12%')
        {f'AND rut_empresa = "{rut_empresa}"' if rut_empresa else ''}
        ORDER BY fecha DESC
    """
    he_docs = conn.execute(query_he).fetchall()
    for doc in he_docs:
        evt_id = make_id(doc["rut_empresa"], doc["fecha"], doc["id"], "HECHO_ART12")
        eventos.append({
            "id": evt_id,
            "rut_empresa": doc["rut_empresa"],
            "ticker": doc["ticker"],
            "nombre_accionista": "Comunicação Formal CMF",
            "rut_accionista": None,
            "periodo_anterior": None,
            "periodo_atual": doc["fecha"][:7],
            "pct_anterior": None,
            "pct_atual": 0.0,
            "delta_pct": 0.0,
            "tipo_evento": "HECHO_ESENCIAL_ART12",
            "descricao_evento": f"{doc['tipo']}: {doc['descripcion']}",
            "doc_fonte_id": doc["id"],
        })

    return eventos


def run_art12_detection(ticker_filter: Optional[str] = None, dry_run: bool = False):
    conn = get_db()
    rut_filter = None
    if ticker_filter:
        row = conn.execute("SELECT rut FROM companies_cl WHERE ticker = ?", [ticker_filter]).fetchone()
        if not row:
            print(f"[ERRO] Ticker {ticker_filter} não encontrado.")
            conn.close()
            sys.exit(1)
        rut_filter = row["rut"]

    print("Executando detecção regulatória Art. 12 (Ley 18.045)...")
    eventos = detect_art12_changes(conn, rut_empresa=rut_filter)

    print(f"Total de eventos regulatórios detectados: {len(eventos)}")
    if dry_run:
        for ev in eventos[:10]:
            print(f"  [{ev['tipo_evento']}] {ev['ticker'] or ev['rut_empresa']} | {ev['periodo_atual']} | {ev['nombre_accionista']} -> {ev['descricao_evento']}")
    else:
        if eventos:
            upsert(conn, "cmf_art12_eventos", eventos, conflict_col="id")
            conn.commit()
            print(f"Sucesso: {len(eventos)} eventos gravados na tabela cmf_art12_eventos.")

    conn.close()


def main():
    parser = argparse.ArgumentParser(description="Detector Regulatório do Artigo 12 da Ley 18.045")
    parser.add_argument("--ticker", help="Filtrar por ticker (ex: SQM-B)")
    parser.add_argument("--dry-run", action="store_true", help="Apenas exibe os eventos sem salvar")
    args = parser.parse_args()

    run_art12_detection(ticker_filter=args.ticker, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
