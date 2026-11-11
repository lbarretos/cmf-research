"""
Testes unitários e de integração para as otimizações da Prioridade 1:
1. Cache e resiliência de get_entity_params() contra falhas transitórias de rede/DNS.
2. Modo incremental e deduplicação de chunks em ingest_actas.py.
3. Configuração de logs unbuffered em update_weekly.sh e run_heavy_extraction.sh.
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "ingest"))

import ingest_actas
import ingest_hechos


class TestEntityParamsCacheAndRetry:
    def test_cache_hit_returns_immediately(self, monkeypatch):
        mock_cache = {
            "93.007.000-9": {
                "_": "1",
                "mercado": "V",
                "rut": "93007000",
                "tipoentidad": "RVEMI",
                "row": "AAAwy2ACTAAAAWdAAg",
            }
        }
        monkeypatch.setattr(ingest_hechos, "load_entity_cache", lambda: dict(mock_cache))
        mock_http = MagicMock()
        monkeypatch.setattr(ingest_hechos, "http_get", mock_http)

        params = ingest_hechos.get_entity_params("93.007.000-9")
        assert params == mock_cache["93.007.000-9"]
        assert mock_http.call_count == 0

    def test_cache_miss_calls_http_and_updates_cache(self, monkeypatch):
        mock_cache = {}
        saved_cache = {}

        monkeypatch.setattr(ingest_hechos, "load_entity_cache", lambda: mock_cache)
        monkeypatch.setattr(ingest_hechos, "save_entity_cache", lambda c: saved_cache.update(c))

        html = '<a href="entidad.php?mercado=V&rut=90749000&row=TEST1234">Falabella</a>'
        mock_resp = MagicMock()
        mock_resp.text = html
        mock_http = MagicMock(return_value=mock_resp)
        monkeypatch.setattr(ingest_hechos, "http_get", mock_http)

        params = ingest_hechos.get_entity_params("90.749.000-9")
        assert params is not None
        assert params["mercado"] == "V"
        assert params["rut"] == "90749000"
        assert params["row"] == "TEST1234"
        assert "90.749.000-9" in saved_cache
        assert mock_http.call_count == 1

    def test_retry_on_network_error_then_succeeds(self, monkeypatch):
        mock_cache = {}
        monkeypatch.setattr(ingest_hechos, "load_entity_cache", lambda: mock_cache)
        monkeypatch.setattr(ingest_hechos, "save_entity_cache", lambda c: None)

        html = '<a href="entidad.php?mercado=V&rut=89862200&row=LATAM123">LATAM</a>'
        mock_resp = MagicMock()
        mock_resp.text = html

        # Falha na 1ª tentativa, sucede na 2ª
        mock_http = MagicMock(side_effect=[Exception("DNS error [Errno 8]"), mock_resp])
        monkeypatch.setattr(ingest_hechos, "http_get", mock_http)

        params = ingest_hechos.get_entity_params("89.862.200-2", max_retries=3, retry_delay=0.01)
        assert params is not None
        assert params["row"] == "LATAM123"
        assert mock_http.call_count == 2

    def test_fallback_to_cache_on_complete_network_failure(self, monkeypatch):
        stale_params = {"mercado": "V", "rut": "93007000", "row": "CACHED_ROW"}
        mock_cache = {"93.007.000-9": stale_params}
        monkeypatch.setattr(ingest_hechos, "load_entity_cache", lambda: mock_cache)

        # Força consulta mas rede está fora
        mock_http = MagicMock(side_effect=Exception("Connection reset by peer"))
        monkeypatch.setattr(ingest_hechos, "http_get", mock_http)

        params = ingest_hechos.get_entity_params(
            "93.007.000-9",
            force_refresh=True,
            max_retries=2,
            retry_delay=0.01,
        )
        assert params == stale_params

    def test_atomic_save_entity_cache(self, tmp_path, monkeypatch):
        cache_file = tmp_path / "test_cache.json"
        monkeypatch.setattr(ingest_hechos, "_ENTITY_CACHE_FILE", cache_file)

        data = {"TEST-RUT": {"mercado": "V", "row": "ABC"}}
        ingest_hechos.save_entity_cache(data)

        assert cache_file.exists()
        with open(cache_file, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        assert loaded == data


class TestActasIncrementalAndSkip:
    def test_dias_computes_fecha_desde_correctly(self):
        dias = 120
        desde_esperada = (date.today() - timedelta(days=dias)).strftime("%d/%m/%Y")

        captured_dates = {}

        def mock_fetch(rut, params, ticker="", tipo_junta="O", fecha_desde=""):
            captured_dates["fecha_desde"] = fecha_desde
            return []

        with patch("ingest_actas.load_watchlist", return_value={"93.007.000-9": {"ticker": "SQM-B"}}), \
             patch("ingest_actas.get_entity_params", return_value={"row": "123"}), \
             patch("ingest_actas.fetch_actas_tipo", side_effect=mock_fetch), \
             patch("ingest_actas.get_db"):

            ingest_actas.ingest_actas(rut_filter="93.007.000-9", dias=120)

        assert captured_dates["fecha_desde"] == desde_esperada

    def test_skip_download_if_chunks_already_exist(self):
        doc = {
            "id": "doc_existing_123",
            "rut_empresa": "93.007.000-9",
            "ticker": "SQM-B",
            "fecha": "2026-04-15",
            "tipo": "Acta Junta Ordinaria",
            "descripcion": "Acta Ordinaria 2026",
            "link_download": "http://cmf.cl/test.pdf",
        }

        mock_db = MagicMock()
        mock_cursor = MagicMock()
        # Simula que o doc já tem chunks indexados
        mock_cursor.fetchone.return_value = (1,)
        mock_db.cursor.return_value = mock_cursor

        mock_process_pdf = MagicMock()

        with patch("ingest_actas.load_watchlist", return_value={"93.007.000-9": {"ticker": "SQM-B"}}), \
             patch("ingest_actas.get_entity_params", return_value={"row": "123"}), \
             patch("ingest_actas.fetch_actas_tipo", return_value=[doc]), \
             patch("ingest_actas.get_db", return_value=mock_db), \
             patch("ingest_actas.upsert", return_value=1), \
             patch("ingest_actas.process_acta_pdf", mock_process_pdf):

            ingest_actas.ingest_actas(
                rut_filter="93.007.000-9",
                download_chunks=True,
                force=False,
            )

        # Não deve processar o PDF pois o chunk já existe
        assert mock_process_pdf.call_count == 0

    def test_force_reprocesses_even_if_chunks_exist(self):
        doc = {
            "id": "doc_existing_456",
            "rut_empresa": "93.007.000-9",
            "ticker": "SQM-B",
            "fecha": "2026-04-15",
            "tipo": "Acta Junta Ordinaria",
            "descripcion": "Acta Ordinaria 2026",
            "link_download": "http://cmf.cl/test.pdf",
        }

        mock_db = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = (1,)
        mock_db.cursor.return_value = mock_cursor

        mock_process_pdf = MagicMock(return_value=[{"id": "chunk_1", "doc_id": "doc_existing_456"}])

        with patch("ingest_actas.load_watchlist", return_value={"93.007.000-9": {"ticker": "SQM-B"}}), \
             patch("ingest_actas.get_entity_params", return_value={"row": "123"}), \
             patch("ingest_actas.fetch_actas_tipo", return_value=[doc]), \
             patch("ingest_actas.get_db", return_value=mock_db), \
             patch("ingest_actas.upsert", return_value=1), \
             patch("ingest_actas.process_acta_pdf", mock_process_pdf):

            ingest_actas.ingest_actas(
                rut_filter="93.007.000-9",
                download_chunks=True,
                force=True,  # força re-processamento
            )

        assert mock_process_pdf.call_count == 2  # top 2 mais recentes


class TestOrchestratorsConfiguration:
    def test_update_weekly_contains_unbuffered_and_dias(self):
        script_path = Path(__file__).parents[1] / "scripts" / "update_weekly.sh"
        content = script_path.read_text(encoding="utf-8")

        assert "export PYTHONUNBUFFERED=1" in content
        assert '--download-chunks --dias 120' in content

    def test_heavy_extraction_contains_unbuffered(self):
        script_path = Path(__file__).parents[1] / "scripts" / "run_heavy_extraction.sh"
        content = script_path.read_text(encoding="utf-8")

        assert "export PYTHONUNBUFFERED=1" in content
