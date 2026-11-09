"""
Extrai valores de multa (em UF e CLP) dos PDFs de resoluções de sanções CMF.

Estratégia:
  1. Re-scrapa a página de sanções para obter links frescos (s567 expira).
  2. Deduplica sanções e compara IDs com cmf_sanciones onde monto_uf IS NULL.
  3. Baixa cada PDF com rate-limit e extrai o valor de multa:
     a. Analisa as últimas páginas (onde fica a seção RESUELVE) via pdfplumber.
     b. Se necessário, busca em todo o documento.
     c. Fallback para OCR (tesseract espanhol via pypdfium2) para PDFs escaneados
        ou com fontes customizadas/CID.
  4. Faz UPDATE em cmf_sanciones (monto_uf e monto_clp).

Uso:
  python extract_sanciones_monto.py              # processa todas sem monto_uf
  python extract_sanciones_monto.py --limit 50   # processa até 50
  python extract_sanciones_monto.py --workers 4  # 4 threads paralelas
  python extract_sanciones_monto.py --dry-run    # mostra sem salvar
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Optional, Tuple

import httpx
import pdfplumber
from bs4 import BeautifulSoup
from dotenv import load_dotenv

REPO = Path(__file__).parents[2].resolve()
load_dotenv(REPO / ".env")

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db, make_id

# Configura diretório tessdata local para o modelo de língua espanhola (spa)
TESSDATA_DIR = REPO / "data" / "tessdata"
if TESSDATA_DIR.exists() and (TESSDATA_DIR / "spa.traineddata").exists():
    os.environ.setdefault("TESSDATA_PREFIX", str(TESSDATA_DIR.resolve()))

try:
    import pypdfium2 as pdfium
except ImportError:
    pdfium = None  # type: ignore

try:
    import pytesseract
    _OCR_AVAILABLE = True
except ImportError:
    pytesseract = None         # type: ignore
    _OCR_AVAILABLE = False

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
DOWNLOAD_DELAY_S = 0.3
MAX_PAGES_OCR = 4
MAX_SLICE_PAGES = 15

# Padrões para extrair o valor da multa em UF das resoluções CMF.
# Ordenados do mais específico ao mais geral.
# Suporta notações com dot-dash (ex: "25.000.-"), abreviações U.F./UF e variações de fraseado.
_UF_PATTERNS = [
    # Padrão da seção RESUELVE: "ascendente a X Unidades de Fomento"
    r"ascendente\s+a\s+(?:la\s+suma\s+de\s+)?([\d.,]+)(?:\.-)?\s+Unidades\s+de\s+Fomento",
    # Variantes com "Unidades de Fomento" por extenso
    r"(?:sanci[oó]n\s+de\s+)?multa\s+(?:de\s+|por\s+)?(?:la\s+suma\s+de\s+)?([\d.,]+)(?:\.-)?\s+Unidades\s+de\s+Fomento",
    r"(?:suma|monto)\s+de\s+([\d.,]+)(?:\.-)?\s+Unidades\s+de\s+Fomento",
    r"(?:reducir|rebajar|mantener|fijar)\s+la\s+multa\s+en\s+([\d.,]+)(?:\.-)?\s+Unidades\s+de\s+Fomento",
    r"([\d.,]+)(?:\.-)?\s+[Uu]nidades\s+de\s+[Ff]omento",
    # Variantes com abreviação "UF" ou "U.F."
    r"(?:sanci[oó]n\s+de\s+)?(?:MULTA|multa)\s+(?:de\s+|por\s+)?U\.?F\.?\s*([\d.,]+)(?:\.-)?",
    r"(?:sanci[oó]n\s+de\s+)?(?:MULTA|multa)\s+(?:de\s+|por\s+)?([\d.,]+)(?:\.-)?\s*U\.?F\.?",
    r"(?:suma|monto)\s+de\s+U\.?F\.?\s*([\d.,]+)(?:\.-)?",
    r"aplicar\s+(?:una\s+)?(?:sanci[oó]n\s+de\s+)?(?:multa\s+de\s+)?U\.?F\.?\s*([\d.,]+)(?:\.-)?",
    r"aplicar\s+(?:una\s+)?(?:sanci[oó]n\s+de\s+)?(?:multa\s+de\s+)?([\d.,]+)(?:\.-)?\s*U\.?F\.?",
    r"corresponde\s+aplicar\b.*?U\.?F\.?\s*([\d.,]+)(?:\.-)?",
    r"pena\s+de\s+multa\s+de\s+U\.?F\.?\s*([\d.,]+)(?:\.-)?",
    r"multa\s+equivalente\s+a\s+U\.?F\.?\s*([\d.,]+)(?:\.-)?",
    r"\bde\s+U\.?F\.?\s+([\d.,]+)(?:\.-)?\b",
]

# Padrões para extrair o valor da multa em CLP (pesos chilenos) caso especificado
_CLP_PATTERNS = [
    r"ascendente\s+a\s+\$\s*([\d.,]+)",
    r"multa\s+(?:de\s+|por\s+)?\$\s*([\d.,]+)",
    r"(?:suma|monto)\s+de\s+\$\s*([\d.,]+)",
    r"multa\s+de\s+([\d.,]+)(?:\.-)?\s+pesos",
]


def _parse_uf(text: str) -> Optional[float]:
    """Extrai o valor em UF do texto do PDF.

    Para "Unidades de Fomento" (seção RESUELVE), retorna o último match
    caso haja múltiplos, pois a seção RESUELVE aparece no final do documento.
    """
    if not text:
        return None

    for i, pat in enumerate(_UF_PATTERNS):
        matches = re.findall(pat, text, re.IGNORECASE)
        if not matches:
            continue
        # Para os primeiros padrões, pega o último match
        # (seção RESUELVE fica no final do PDF, após referências históricas)
        candidates = matches[-1:] if i < 5 else matches
        for m in candidates:
            clean = m.replace(".", "").replace(",", ".")
            try:
                val = float(clean)
                if 1 <= val <= 100_000:  # sanidade: 1 UF a 100k UF
                    return val
            except ValueError:
                continue
    return None


def _parse_clp(text: str) -> Optional[int]:
    """Extrai valor em CLP (pesos) caso a multa seja expressa diretamente em pesos."""
    if not text:
        return None

    for pat in _CLP_PATTERNS:
        matches = re.findall(pat, text, re.IGNORECASE)
        if not matches:
            continue
        for m in reversed(matches):
            clean = m.replace(".", "").replace(",", "")
            try:
                val = int(clean)
                if 100_000 <= val <= 50_000_000_000:  # sanidade: a partir de $100k CLP
                    return val
            except ValueError:
                continue
    return None


_OCR_LOCK = threading.Lock()


def _ocr_last_pages(pdf_bytes: bytes, max_pages: int = MAX_PAGES_OCR) -> str:
    """Aplica OCR nas últimas páginas do PDF quando a extração digital falha."""
    if not _OCR_AVAILABLE or pdfium is None:
        return ""
    try:
        with _OCR_LOCK:
            doc = pdfium.PdfDocument(bytes(pdf_bytes))
            total = len(doc)
            start_idx = max(0, total - max_pages)
            images = [doc[i].render(scale=2).to_pil() for i in range(start_idx, total)]
            doc.close()
        parts = []
        for img in images:
            try:
                t = pytesseract.image_to_string(img, lang="spa")
            except Exception:
                t = pytesseract.image_to_string(img, lang="eng")
            if t and t.strip():
                parts.append(t.strip())
        return "\n\n".join(parts)
    except Exception:
        return ""


def extract_sancion_monto_from_bytes(pdf_bytes: bytes) -> Tuple[Optional[float], Optional[int]]:
    """Extrai monto_uf e monto_clp a partir dos bytes do PDF.

    Prioriza a seção RESUELVE nas páginas finais. Aplica OCR caso o texto
    seja ilegível ou contenha fontes CID com mapa ausente.
    """
    text = ""
    total_pages = 0
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            total_pages = len(pdf.pages)
            slice_pages = pdf.pages[-MAX_SLICE_PAGES:] if total_pages > MAX_SLICE_PAGES else pdf.pages
            text = " ".join(p.extract_text() or "" for p in slice_pages)

            # Prioridade 1: Match dentro da seção RESUELVE
            resuelve_matches = list(re.finditer(r"\bRESUELVE\b", text, re.IGNORECASE))
            if resuelve_matches:
                resuelve_text = text[resuelve_matches[-1].start():]
                uf = _parse_uf(resuelve_text)
                if uf is not None:
                    return uf, _parse_clp(resuelve_text)

            # Prioridade 2: Match nas últimas páginas
            uf = _parse_uf(text)
            if uf is not None:
                return uf, _parse_clp(text)

            # Se o documento tinha muitas páginas e nada foi achado no slice, testa texto completo
            if total_pages > MAX_SLICE_PAGES:
                full_text = " ".join(p.extract_text() or "" for p in pdf.pages)
                uf = _parse_uf(full_text)
                if uf is not None:
                    return uf, _parse_clp(full_text)
                text = full_text
    except Exception:
        pass

    # Prioridade 3: Fallback para OCR caso não tenha encontrado ou tenha CID/vazio
    needs_ocr = (
        len(text.strip()) < 100
        or "(cid:" in text
        or "RESUELVE" not in text.upper()
    )
    if needs_ocr and _OCR_AVAILABLE:
        ocr_text = _ocr_last_pages(pdf_bytes, max_pages=MAX_PAGES_OCR)
        if ocr_text:
            resuelve_matches = list(re.finditer(r"\bRESUELVE\b", ocr_text, re.IGNORECASE))
            if resuelve_matches:
                res_text = ocr_text[resuelve_matches[-1].start():]
                uf = _parse_uf(res_text)
                if uf is not None:
                    return uf, _parse_clp(res_text)
            uf = _parse_uf(ocr_text)
            if uf is not None:
                return uf, _parse_clp(ocr_text)

    clp = _parse_clp(text)
    return None, clp


def _fetch_pdf_text(url: str, client: httpx.Client) -> Optional[str]:
    """Compatibilidade reversa: baixa PDF e retorna texto extraído."""
    try:
        resp = client.get(url, timeout=30, follow_redirects=True)
        if resp.status_code != 200 or b"%PDF" not in resp.content[:10]:
            return None
        with pdfplumber.open(io.BytesIO(resp.content)) as pdf:
            return " ".join(p.extract_text() or "" for p in pdf.pages)
    except Exception:
        return None


def scrape_sanciones_with_links(client: httpx.Client) -> list[dict]:
    """Re-scrapa a página de sanções para obter links frescos e deduplica por ID."""
    from datetime import datetime

    resp = client.get(SANCIONES_URL, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.find("table")
    if not table:
        raise RuntimeError("Tabela de sanções não encontrada")

    results = []
    seen_ids = set()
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
        if doc_id not in seen_ids:
            seen_ids.add(doc_id)
            results.append({"id": doc_id, "link_url": link_url, "materia": materia})
    return results


def get_ids_sem_monto(conn) -> set[str]:
    """Retorna IDs de sanções sem monto_uf nem monto_clp preenchido."""
    cur = conn.cursor()
    cur.execute(
        "SELECT id FROM cmf_sanciones WHERE monto_uf IS NULL AND monto_clp IS NULL AND link_download IS NOT NULL"
    )
    ids = {r[0] for r in cur.fetchall()}
    cur.close()
    return ids


def update_monto(conn, doc_id: str, monto_uf: Optional[float], monto_clp: Optional[int] = None) -> None:
    """Atualiza monto_uf e monto_clp na tabela cmf_sanciones."""
    if monto_clp is not None and monto_uf is not None:
        conn.execute(
            "UPDATE cmf_sanciones SET monto_uf = ?, monto_clp = ? WHERE id = ?",
            (monto_uf, monto_clp, doc_id),
        )
    elif monto_uf is not None:
        conn.execute(
            "UPDATE cmf_sanciones SET monto_uf = ? WHERE id = ?",
            (monto_uf, doc_id),
        )
    elif monto_clp is not None:
        conn.execute(
            "UPDATE cmf_sanciones SET monto_clp = ? WHERE id = ?",
            (monto_clp, doc_id),
        )


def _process_one_sancion(
    sancion: dict,
    client: httpx.Client,
    download_lock: threading.Lock,
) -> Tuple[str, str, Optional[float], Optional[int], Optional[str]]:
    """Baixa o PDF de forma sincronizada e extrai monto_uf e monto_clp."""
    doc_id = sancion["id"]
    materia = sancion["materia"]
    url = sancion["link_url"]

    try:
        with download_lock:
            time.sleep(DOWNLOAD_DELAY_S)
            resp = client.get(url, timeout=30, follow_redirects=True)
    except Exception as e:
        return doc_id, materia, None, None, f"Erro HTTP: {e}"

    if resp.status_code != 200 or b"%PDF" not in resp.content[:10]:
        return doc_id, materia, None, None, f"HTTP {resp.status_code}"

    try:
        monto_uf, monto_clp = extract_sancion_monto_from_bytes(resp.content)
        return doc_id, materia, monto_uf, monto_clp, None
    except Exception as e:
        return doc_id, materia, None, None, f"Erro extração: {e}"


def main():
    parser = argparse.ArgumentParser(description="Extrai valores de multas das sanções da CMF.")
    parser.add_argument("--limit", type=int, default=None, help="Limite máximo de sanções a processar")
    parser.add_argument("--workers", type=int, default=4, help="Número de threads simultâneas (default: 4)")
    parser.add_argument("--all", action="store_true", help="Processa todas as sanções pendentes sem limite")
    parser.add_argument("--dry-run", action="store_true", help="Mostra valores sem salvar no banco")
    args = parser.parse_args()

    conn = get_db()
    ids_sem_monto = get_ids_sem_monto(conn)
    print(f"-> {len(ids_sem_monto)} sanções sem monto_uf no banco")

    if not ids_sem_monto:
        print("Nenhuma sanção pendente.")
        conn.close()
        return

    print("-> Re-scraping página de sanções para links frescos...")
    with httpx.Client(headers=HEADERS, timeout=30) as client:
        all_sancoes = scrape_sanciones_with_links(client)
        print(f"  {len(all_sancoes)} sanções únicas encontradas na página")

        # Filtra apenas as que precisam de monto
        pendentes = [s for s in all_sancoes if s["id"] in ids_sem_monto]
        if args.limit and not args.all:
            pendentes = pendentes[: args.limit]

        total = len(pendentes)
        print(f"  {total} com ID no banco e pendentes de extração (workers={args.workers})")

        if total == 0:
            conn.close()
            return

        extraidos = 0
        nao_encontrados = 0
        download_lock = threading.Lock()
        t0 = time.time()

        if args.workers <= 1:
            for i, s in enumerate(pendentes, 1):
                doc_id, mat, uf, clp, err = _process_one_sancion(s, client, download_lock)
                if uf is not None:
                    print(f"  [{i}/{total}] {mat[:55]} ... UF {uf:,.2f}")
                    if not args.dry_run:
                        update_monto(conn, doc_id, uf, clp)
                        conn.commit()
                    extraidos += 1
                elif clp is not None:
                    print(f"  [{i}/{total}] {mat[:55]} ... CLP {clp:,}")
                    if not args.dry_run:
                        update_monto(conn, doc_id, None, clp)
                        conn.commit()
                    extraidos += 1
                else:
                    msg = err or "valor não encontrado no PDF"
                    print(f"  [{i}/{total}] {mat[:55]} ... {msg}")
                    nao_encontrados += 1
        else:
            with ThreadPoolExecutor(max_workers=args.workers) as executor:
                futures = {
                    executor.submit(_process_one_sancion, s, client, download_lock): s
                    for s in pendentes
                }
                for i, future in enumerate(as_completed(futures), 1):
                    doc_id, mat, uf, clp, err = future.result()
                    if uf is not None:
                        print(f"  [{i}/{total}] {mat[:55]} ... UF {uf:,.2f}")
                        if not args.dry_run:
                            update_monto(conn, doc_id, uf, clp)
                            conn.commit()
                        extraidos += 1
                    elif clp is not None:
                        print(f"  [{i}/{total}] {mat[:55]} ... CLP {clp:,}")
                        if not args.dry_run:
                            update_monto(conn, doc_id, None, clp)
                            conn.commit()
                        extraidos += 1
                    else:
                        msg = err or "valor não encontrado no PDF"
                        print(f"  [{i}/{total}] {mat[:55]} ... {msg}")
                        nao_encontrados += 1

    conn.close()
    dt = time.time() - t0
    print(f"\nConcluído em {dt:.1f}s: {extraidos} valores extraídos, {nao_encontrados} não encontrados.")


if __name__ == "__main__":
    main()
