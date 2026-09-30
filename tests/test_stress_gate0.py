"""
Stress Test Portão 0 — Validação de Infraestrutura Base.
Testa:
  0.1 Concorrência SQLite (20 readers + 3 writers sob WAL mode)
  0.2 Resiliência de rede e retry com backoff exponencial contra HTTP 429/503
"""
import concurrent.futures
import sqlite3
import time
from unittest.mock import MagicMock, patch

import httpx
import pytest

from scripts.ingest.utils import get_db, http_get, http_post


def test_concurrent_sqlite_wal_access():
    """Stress Test 0.1: 20 leituras simultâneas + 3 escritas concorrentes sem lock error."""
    num_readers = 20
    num_writers = 3
    errors = []

    def reader_task(idx):
        try:
            conn = get_db()
            for _ in range(5):
                cur = conn.execute("SELECT COUNT(*) FROM companies_cl")
                cur.fetchone()
                cur2 = conn.execute("SELECT id, tipo FROM cmf_docs LIMIT 10")
                cur2.fetchall()
                time.sleep(0.01)
            conn.close()
        except Exception as e:
            errors.append(f"Reader {idx} falhou: {e}")

    def writer_task(idx):
        try:
            conn = get_db()
            # Escrita em tabela de teste temporária
            conn.execute("CREATE TABLE IF NOT EXISTS _stress_test (id INT PRIMARY KEY, val TEXT)")
            for i in range(5):
                val = f"writer_{idx}_{i}_{time.time()}"
                conn.execute(
                    "INSERT INTO _stress_test (id, val) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET val = excluded.val",
                    [idx * 100 + i, val],
                )
                conn.commit()
                time.sleep(0.01)
            conn.close()
        except Exception as e:
            errors.append(f"Writer {idx} falhou: {e}")

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_readers + num_writers) as executor:
        futures = []
        for i in range(num_writers):
            futures.append(executor.submit(writer_task, i))
        for i in range(num_readers):
            futures.append(executor.submit(reader_task, i))
        concurrent.futures.wait(futures)

    # Limpeza da tabela temporária
    conn = get_db()
    conn.execute("DROP TABLE IF EXISTS _stress_test")
    conn.commit()
    conn.close()

    assert not errors, f"Erros durante teste de concorrência SQLite: {errors}"


def test_http_retry_backoff_on_429():
    """Stress Test 0.2: Valida retry exponencial quando servidor retorna HTTP 429."""
    mock_resp_429 = MagicMock(status_code=429)
    mock_resp_200 = MagicMock(status_code=200, text="OK")

    with patch("scripts.ingest.utils.httpx.get", side_effect=[mock_resp_429, mock_resp_429, mock_resp_200]) as mock_get:
        with patch("scripts.ingest.utils.time.sleep") as mock_sleep:
            resp = http_get("https://fake.url/test")
            assert resp.status_code == 200
            assert resp.text == "OK"
            assert mock_get.call_count == 3
            assert mock_sleep.call_count == 2
