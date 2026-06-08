"""
Ingest de Transações Art. 20 (insider trading) da CMF Chile.

Endpoint: GET art_20.php?soc=<RUT_sem_DV>&desde=&hasta=&dias=<N>
A tabela retorna 22 colunas por linha de transação.
Tipo de Transação: E = Enajenación (venda), A = Adquisición (compra)
"""
import sys
import time
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, List, Optional

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, load_watchlist, make_id, upsert
from classify_art20 import classify_transacao

CMF_BASE = "https://www.cmfchile.cl"
ART20_URL = CMF_BASE + "/institucional/inc/tra/art_20.php"
REQUEST_DELAY_S = 1.5
DIAS_PRIMEIRA_EXECUCAO = 3650  # 10 anos

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}


def _rut_sin_dv(rut: str) -> str:
    """'93.007.000-9' → '93007000'"""
    return rut.replace(".", "").replace("-", "")[:-1]


def _parse_date(s: str) -> Optional[date]:
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def _parse_int(s: str) -> Optional[int]:
    """Chilean format: '18.926.401' → 18926401"""
    s = s.strip().replace(".", "").replace(",", "")
    try:
        return int(s) if s else None
    except ValueError:
        return None


def _parse_decimal(s: str) -> Optional[Decimal]:
    """Chilean format: '1.234,56' → 1234.56; '1234' → 1234"""
    s = s.strip()
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(".", "")
    try:
        return Decimal(s) if s else None
    except InvalidOperation:
        return None


def _parse_bool_sn(s: str) -> Optional[bool]:
    """'S'/'SI'/'SÍ' → True, 'N'/'NO' → False"""
    v = s.strip().upper()
    if v in ("S", "SI", "SÍ"):
        return True
    if v in ("N", "NO"):
        return False
    return None


def download_art20_por_rut(rut: str, dias: int) -> List[Dict]:
    """Baixa transações Art. 20 via GET. Retorna lista de dicts prontos para upsert."""
    r = httpx.get(
        ART20_URL,
        params={"soc": _rut_sin_dv(rut), "desde": "", "hasta": "", "dias": str(dias)},
        headers=HEADERS,
        timeout=30,
        follow_redirects=True,
    )
    soup = BeautifulSoup(r.text, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    results = []
    rows = table.find_all("tr")
    # Linha 0: nome da empresa; linha 1: RUT; linha 2: cabeçalhos; dados a partir da linha 3
    for row in rows[3:]:
        cells = row.find_all("td")
        if len(cells) < 22:
            continue

        tipo_persona       = cells[0].get_text(strip=True)
        extranjero_str     = cells[1].get_text(strip=True)
        rut_num            = cells[2].get_text(strip=True)
        dv                 = cells[3].get_text(strip=True)
        apellido_pat       = cells[4].get_text(strip=True)
        apellido_mat       = cells[5].get_text(strip=True)
        nombre             = cells[6].get_text(strip=True)
        relacion           = cells[7].get_text(strip=True)
        relacion_outro     = cells[8].get_text(strip=True)
        fecha_tx_str       = cells[9].get_text(strip=True)
        fecha_com_str      = cells[10].get_text(strip=True)
        tipo_tx            = cells[11].get_text(strip=True)
        tipo_tx_outro      = cells[12].get_text(strip=True)
        tipo_valor         = cells[13].get_text(strip=True)
        nemotecnico        = cells[14].get_text(strip=True)
        serie              = cells[15].get_text(strip=True)
        num_acc_str        = cells[16].get_text(strip=True)
        precio_str         = cells[17].get_text(strip=True)
        monto_str          = cells[18].get_text(strip=True)
        en_bolsa_str       = cells[19].get_text(strip=True)
        observaciones      = cells[20].get_text(strip=True)
        modifica_str       = cells[21].get_text(strip=True)

        fecha_tx = _parse_date(fecha_tx_str)
        if not fecha_tx:
            continue

        rut_sujeto = f"{rut_num}-{dv}" if rut_num and dv else rut_num or ""
        nome_parts = [p for p in [apellido_pat, apellido_mat, nombre] if p]
        nome_sujeto = " ".join(nome_parts)

        num_acciones    = _parse_int(num_acc_str)
        precio_unitario = _parse_decimal(precio_str)
        monto_transacao = _parse_int(monto_str)

        results.append({
            "rut_sujeto":          rut_sujeto,
            "fecha_transacao":     fecha_tx,
            "tipo_transacao":      tipo_tx,
            "nemotecnico":         nemotecnico,
            "num_acciones":        num_acciones,
            "precio_unitario":     precio_unitario,
            "tipo_persona":        tipo_persona,
            "es_extranjero":       _parse_bool_sn(extranjero_str),
            "nome_sujeto":         nome_sujeto,
            "relacion":            relacion,
            "relacion_outro":      relacion_outro,
            "fecha_comunicacao":   _parse_date(fecha_com_str),
            "tipo_transacao_outro": tipo_tx_outro,
            "tipo_valor":          tipo_valor,
            "serie":               serie,
            "monto_transacao":     monto_transacao,
            "en_bolsa":            _parse_bool_sn(en_bolsa_str),
            "observaciones":       observaciones or None,
            "modifica_info":       _parse_bool_sn(modifica_str),
        })

    return results


def main():
    conn = get_db()
    watchlist = load_watchlist()
    total_inseridos = 0

    for rut, info in watchlist.items():
        ticker = info["ticker"]
        print(f"\n→ {ticker} ({rut})")

        cur = conn.cursor()
        cur.execute(
            "SELECT ultima_data_art20 FROM cmf_ingest_state WHERE rut_empresa = ?",
            (rut,),
        )
        row = cur.fetchone()
        cur.close()

        if row and row[0]:
            ultima = date.fromisoformat(row[0]) if isinstance(row[0], str) else row[0]
            dias = (date.today() - ultima).days + 10
        else:
            dias = DIAS_PRIMEIRA_EXECUCAO

        print(f"  Baixando últimos {dias} dias...")
        try:
            transacoes = download_art20_por_rut(rut, dias=dias)
        except Exception as e:
            print(f"  ERRO: {e}", file=sys.stderr)
            time.sleep(REQUEST_DELAY_S)
            continue

        print(f"  {len(transacoes)} transação(ões) encontrada(s)")

        if transacoes:
            rows = []
            for t in transacoes:
                row_id = make_id(
                    rut,
                    str(t["fecha_transacao"]),
                    t["rut_sujeto"],
                    t["tipo_transacao"],
                    t["nemotecnico"],
                    str(t["num_acciones"]),
                    str(t["precio_unitario"]),
                )
                row = {"id": row_id, "rut_empresa": rut, "ticker": ticker}
                for k, v in t.items():
                    if isinstance(v, bool):
                        row[k] = 1 if v else 0
                    elif hasattr(v, "isoformat"):
                        row[k] = v.isoformat()
                    elif hasattr(v, "__float__"):  # Decimal
                        row[k] = float(v)
                    else:
                        row[k] = v
                row["categoria"] = classify_transacao(
                    row.get("tipo_transacao"), row.get("relacion")
                )
                rows.append(row)
            upsert(conn, "cmf_art20", rows, conflict_col="id")
            total_inseridos += len(rows)

        conn.execute(
            """INSERT INTO cmf_ingest_state (rut_empresa, ultima_data_art20)
               VALUES (?, ?)
               ON CONFLICT (rut_empresa) DO UPDATE
                 SET ultima_data_art20 = excluded.ultima_data_art20""",
            (rut, date.today().isoformat()),
        )
        conn.commit()

        time.sleep(REQUEST_DELAY_S)

    conn.close()
    print(f"\nIngest Art. 20 concluído. {total_inseridos} transações inseridas/atualizadas.")


if __name__ == "__main__":
    main()
