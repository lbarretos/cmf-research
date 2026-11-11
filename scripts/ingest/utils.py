"""
Helpers compartilhados: conexão SQLite, carregamento da watchlist e HTTP com retry.
"""
import csv
import hashlib
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).parents[2] / ".env")

WATCHLIST_PATH = Path(__file__).parents[2] / "watchlist_cl.csv"
DATA_DIR = Path(__file__).parents[2] / "data"

MAX_PAGES = 50

_ALLOWED_TABLES = {
    "companies_cl", "cmf_docs", "cmf_ingest_state",
    "cmf_sanciones", "cmf_art20", "company_aliases", "cmf_financials",
    "cmf_demonstrativos", "cmf_constitucion_legal", "cmf_accionistas",
    "cmf_directores_ejecutivos", "cmf_doc_chunks", "cmf_filiales_eeff",
    "cmf_art12_eventos", "cmf_bonos_emisiones", "cmf_ratings_credito",
}
_VALID_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")
_RUT_PATTERN = re.compile(r"^\d{1,2}\.\d{3}\.\d{3}-[\dkK]$")


def load_watchlist(skip_pending: bool = True) -> Dict:
    """
    Retorna dict rut -> {ticker, nome_cmf, setor, status_cmf}.
    Por padrão ignora empresas com status_cmf=PENDENTE.
    """
    if not WATCHLIST_PATH.exists():
        print(
            f"ERRO: watchlist não encontrada em {WATCHLIST_PATH}. "
            "Verifique se está rodando a partir do diretório raiz do repositório.",
            file=sys.stderr,
        )
        sys.exit(1)
    watchlist = {}
    with open(WATCHLIST_PATH, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rut = row["rut"].strip()
            if not _RUT_PATTERN.match(rut):
                print(f"AVISO: RUT com formato inválido ignorado: {rut!r}", file=sys.stderr)
                continue
            status = (row.get("status") or row.get("status_cmf") or "ATIVO").strip().upper()
            if skip_pending and status == "PENDENTE":
                continue
            watchlist[rut] = {
                "ticker":   row["ticker"],
                "nome_cmf": row["nome_cmf"],
                "setor":    row["setor"],
                "status":   status,
                "country":  (row.get("country") or "CL").strip() or "CL",
            }
    return watchlist


def watchlist_ruts() -> List:
    return list(load_watchlist().keys())


def _check_volume_mounted(path: Path) -> None:
    """Verifica se o volume externo (/Volumes/...) está montado antes de operações de I/O."""
    try:
        path_resolved = path.expanduser().resolve()
    except Exception:
        path_resolved = path
    parts = path_resolved.parts
    if len(parts) >= 3 and parts[1] == "Volumes":
        vol_path = Path("/Volumes") / parts[2]
        if not vol_path.exists() or not os.path.ismount(str(vol_path)):
            raise RuntimeError(
                f"O disco removível '{vol_path}' não está montado. "
                "Conecte o disco externo para acessar a base de dados."
            )


def get_sqlite_path() -> Path:
    """Retorna o caminho do banco SQLite via SQLITE_PATH env ou default ./data/cmf_research.db."""
    path_str = os.environ.get("SQLITE_PATH")
    if path_str:
        return Path(path_str).expanduser()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return DATA_DIR / "cmf_research.db"


def get_db() -> sqlite3.Connection:
    """Abre e retorna conexão sqlite3. Ativa WAL mode e busy_timeout."""
    db_path = get_sqlite_path()
    _check_volume_mounted(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def upsert(conn: sqlite3.Connection, table: str, rows: List, conflict_col: str, batch: int = 500) -> int:
    """
    Faz INSERT ... ON CONFLICT DO UPDATE para uma lista de dicts.
    Requer SQLite 3.24+ (suporte a upsert).
    O caller é responsável pelo conn.commit() após o upsert.
    """
    if not rows:
        return 0
    if table not in _ALLOWED_TABLES:
        raise ValueError(f"Tabela não permitida: {table!r}")
    cols = list(rows[0].keys())
    for col in [*cols, conflict_col]:
        if not _VALID_IDENTIFIER.match(col):
            raise ValueError(f"Nome de coluna inválido: {col!r}")
    placeholders = ", ".join(["?"] * len(cols))
    updates = ", ".join(
        f"{c} = excluded.{c}" for c in cols if c != conflict_col
    )
    sql = (
        f"INSERT INTO {table} ({', '.join(cols)}) "
        f"VALUES ({placeholders}) "
        f"ON CONFLICT ({conflict_col}) DO UPDATE SET {updates}"
    )
    total = 0
    cur = conn.cursor()
    for i in range(0, len(rows), batch):
        chunk = rows[i : i + batch]
        cur.executemany(sql, [tuple(r[c] for c in cols) for r in chunk])
        total += len(chunk)
    cur.close()
    return total


def make_id(*parts) -> str:
    """Gera ID determinístico (MD5[:16]) a partir de campos do registro."""
    raw = "||".join(str(p) for p in parts)
    return hashlib.md5(raw.encode()).hexdigest()[:16]


# ── HTTP com retry exponencial ────────────────────────────────────────────────

_RETRY_STATUSES = {429, 503, 502}
_RETRY_DELAYS   = (1.0, 2.0, 4.0)   # 3 tentativas após falha inicial


def http_get(
    url: str,
    params=None,
    headers=None,
    timeout: int = 30,
) -> httpx.Response:
    """GET com retry exponencial em 429/503/502 ou erro de conexão."""
    last_exc: Optional[Exception] = None
    for attempt, delay in enumerate([0.0, *_RETRY_DELAYS]):
        if delay:
            print(
                f"  CMF rate-limit/indisponível (tentativa {attempt}/3) "
                f"— aguardando {delay:.0f}s...",
                file=sys.stderr,
            )
            time.sleep(delay)
        try:
            r = httpx.get(
                url, params=params, headers=headers,
                timeout=timeout, follow_redirects=True,
            )
            if r.status_code not in _RETRY_STATUSES:
                return r
            last_exc = None  # vai tentar novamente
        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as e:
            last_exc = e
    if last_exc:
        raise last_exc
    if r.status_code in _RETRY_STATUSES:
        r.raise_for_status()
    return r


def http_post(
    url: str,
    data=None,
    headers=None,
    timeout: int = 30,
) -> httpx.Response:
    """POST com retry exponencial em 429/503/502 ou erro de conexão."""
    last_exc: Optional[Exception] = None
    for attempt, delay in enumerate([0.0, *_RETRY_DELAYS]):
        if delay:
            print(
                f"  CMF rate-limit/indisponível (tentativa {attempt}/3) "
                f"— aguardando {delay:.0f}s...",
                file=sys.stderr,
            )
            time.sleep(delay)
        try:
            r = httpx.post(
                url, data=data, headers=headers,
                timeout=timeout, follow_redirects=True,
            )
            if r.status_code not in _RETRY_STATUSES:
                return r
            last_exc = None
        except (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError) as e:
            last_exc = e
    if last_exc:
        raise last_exc
    if r.status_code in _RETRY_STATUSES:
        r.raise_for_status()
    return r
