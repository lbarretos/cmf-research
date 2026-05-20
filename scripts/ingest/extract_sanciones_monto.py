"""
Extrai valores de multa (em UF) dos PDFs de resoluções de sanções CMF.

Estratégia:
  1. Re-scrapa a página de sanções para obter links frescos (s567 expira)
  2. Calcula o ID de cada sanção (MD5 como em ingest_sanciones.py)
  3. Para cada sanção sem monto_uf no banco, baixa o PDF e extrai o valor
  4. Faz UPDATE em cmf_sanciones.monto_uf

Uso:
  python extract_sanciones_monto.py              # processa todas sem monto_uf
  python extract_sanciones_monto.py --limit 50   # processa até 50
  python extract_sanciones_monto.py --dry-run    # mostra sem salvar
"""
import argparse
import io
import re
import sys
import time
from pathlib import Path
from typing import Optional

import httpx
import pdfplumber
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, make_id

SANCIONES_URL = (
    "https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php"
)
CMF_BASE = "https://www.cmfchile.cl"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}

# Padrões para extrair o valor da multa das resoluções CMF.
# Ordenados do mais específico ao mais geral.
# CMF usa "Unidades de Fomento" por extenso na seção RESUELVE; "UF" aparece
# em listas de sanções históricas referenciadas no texto.
_UF_PATTERNS = [
    # Padrão da seção RESUELVE: "ascendente a X Unidades de Fomento"
    r"ascendente\s+a\s+([\d.,]+)\s+Unidades\s+de\s+Fomento",
    # Variantes com "Unidades de Fomento" por extenso
    r"multa\s+de\s+([\d.,]+)\s+Unidades\s+de\s+Fomento",
    r"(?:suma|monto)\s+de\s+([\d.,]+)\s+Unidades\s+de\s+Fomento",
    r"([\d.,]+)\s+[Uu]nidades\s+de\s+[Ff]omento",
    # Variantes com abreviação "UF"
    r"MULTA\s+de\s+UF\s*([\d.,]+)",
    r"multa\s+de\s+UF\s*([\d.,]+)",
    r"(?:suma|monto)\s+de\s+UF\s*([\d.,]+)",
    r"aplicar\s+(?:una\s+)?(?:sanci[oó]n\s+de\s+)?(?:multa\s+de\s+)?UF\s*([\d.,]+)",
    r"sanci[oó]n\s+(?:de\s+)?(?:MULTA\s+de\s+)?UF\s*([\d.,]+)",
    r"corresponde\s+aplicar\b.*?UF\s*([\d.,]+)",
    r"pena\s+de\s+multa\s+de\s+UF\s*([\d.,]+)",
    r"multa\s+equivalente\s+a\s+UF\s*([\d.,]+)",
    r"\bde\s+UF\s+([\d.,]+)\b",
]


def _parse_uf(text: str) -> Optional[float]:
    """Extrai o valor em UF do texto do PDF.

    Para "ascendente a X Unidades de Fomento" (seção RESUELVE), retorna o
    ÚLTIMO match — a seção RESUELVE aparece no final do documento, após as
    listas de sanções históricas que usam o mesmo formato.
    """
    for i, pat in enumerate(_UF_PATTERNS):
        matches = re.findall(pat, text, re.IGNORECASE)
        if not matches:
            continue
        # Para os padrões "Unidades de Fomento" pega o último match
        # (seção RESUELVE fica no final do PDF, após referências históricas)
        candidates = matches[-1:] if i < 4 else matches
        for m in candidates:
            clean = m.replace(".", "").replace(",", ".")
            try:
                val = float(clean)
                if 1 <= val <= 100_000:  # sanidade: 1 UF a 100k UF
                    return val
            except ValueError:
                continue
    return None


def _fetch_pdf_text(url: str, client: httpx.Client) -> Optional[str]:
    """Baixa um PDF e retorna o texto extraído (todas as páginas).

    A seção RESUELVE com o valor da multa fica nas últimas páginas do documento
    (resoluções CMF costumam ter 15-40 páginas).
    """
    try:
        resp = client.get(url, timeout=30, follow_redirects=True)
        if resp.status_code != 200 or b"%PDF" not in resp.content[:10]:
            return None
        with pdfplumber.open(io.BytesIO(resp.content)) as pdf:
            return " ".join(p.extract_text() or "" for p in pdf.pages)
    except Exception:
        return None


def scrape_sanciones_with_links(client: httpx.Client) -> list[dict]:
    """Re-scrapa a página de sanções para obter links frescos."""
    from datetime import datetime

    resp = client.get(SANCIONES_URL, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.find("table")
    if not table:
        raise RuntimeError("Tabela de sanções não encontrada")

    results = []
    for row in table.find_all("tr")[1:]:
        cells = row.find_all(["th", "td"])
        if len(cells) < 4:
            continue
        fecha_str = cells[1].get_text(strip=True)
        materia = cells[2].get_text(strip=True)
        try:
            fecha = datetime.strptime(fecha_str, "%d.%m.%Y").date()
        except ValueError:
            continue
        link = row.find("a", href=True)
        if not link:
            continue
        href = re.sub(r"&t=\d+", "", link["href"])
        link_url = CMF_BASE + href if href.startswith("/") else href
        doc_id = make_id(str(fecha), materia[:200])
        results.append({"id": doc_id, "link_url": link_url, "materia": materia})
    return results


def get_ids_sem_monto(conn) -> set[str]:
    """Retorna IDs de sanções sem monto_uf preenchido."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM cmf_sanciones WHERE monto_uf IS NULL AND link_download IS NOT NULL"
        )
        return {r[0] for r in cur.fetchall()}


def update_monto(conn, doc_id: str, monto_uf: float) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE cmf_sanciones SET monto_uf = %s WHERE id = %s",
            (monto_uf, doc_id),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = get_db()
    ids_sem_monto = get_ids_sem_monto(conn)
    print(f"-> {len(ids_sem_monto)} sanções sem monto_uf")

    if not ids_sem_monto:
        print("Nenhuma sanção pendente.")
        conn.close()
        return

    print("-> Re-scraping página de sanções para links frescos...")
    with httpx.Client(headers=HEADERS) as client:
        all_sancoes = scrape_sanciones_with_links(client)
        print(f"  {len(all_sancoes)} sanções na página")

        # Filtra apenas as que precisam de monto
        pendentes = [s for s in all_sancoes if s["id"] in ids_sem_monto]
        pendentes = pendentes[: args.limit]
        print(f"  {len(pendentes)} com ID no banco e sem monto_uf (limite={args.limit})")

        extraidos = 0
        nao_encontrados = 0
        for i, s in enumerate(pendentes, 1):
            print(f"  [{i}/{len(pendentes)}] {s['materia'][:60]}", end=" ... ")
            text = _fetch_pdf_text(s["link_url"], client)
            if not text:
                print("PDF inacessível")
                nao_encontrados += 1
                time.sleep(0.5)
                continue
            uf = _parse_uf(text)
            if uf is None:
                print("valor não encontrado no PDF")
                nao_encontrados += 1
            else:
                print(f"UF {uf:,.2f}")
                if not args.dry_run:
                    update_monto(conn, s["id"], uf)
                    conn.commit()
                extraidos += 1
            time.sleep(0.5)

    conn.close()
    print(f"\nConcluído: {extraidos} valores extraídos, {nao_encontrados} não encontrados.")


if __name__ == "__main__":
    main()
