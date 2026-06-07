"""
Testes para o classificador temático de Hechos Esenciales.
Cobre os labels padronizados do portal CMF.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "ingest"))
from classify_hecho import classificar


class TestDividendo:
    def test_reparto_utilidades(self):
        assert classificar("Reparto de utilidades (pago de dividendos)") == "dividendo"

    def test_politicas_dividendos(self):
        assert classificar("Políticas de dividendos") == "dividendo"

    def test_politica_inversion(self):
        assert classificar("Política de inversión y financiamiento") == "dividendo"


class TestJunta:
    def test_junta_ordinaria(self):
        assert classificar("Junta ordinaria de accionistas, citaciones, acuerdos y proposiciones.") == "junta"

    def test_junta_extraordinaria(self):
        assert classificar("Junta extraordinaria de accionistas, citaciones, acuerdos y proposiciones") == "junta"


class TestDirectorio:
    def test_cambios_administracion(self):
        assert classificar("Cambios en la administración") == "directorio"

    def test_representante_legal(self):
        assert classificar("Cambio de representante legal") == "directorio"

    def test_domicilio(self):
        assert classificar("Cambio de domicilio, telefono, fax, correo electronico, etc.") == "directorio"


class TestMA:
    def test_division_fusion(self):
        assert classificar("División, fusión o constitución de sociedades") == "m_a"

    def test_activos_paquetes(self):
        assert classificar("Activos o paquetes accionarios, adquisición o enajenación") == "m_a"


class TestCapital:
    def test_colocacion_valores(self):
        assert classificar("Colocación de valores en mercados internacionales y/o nacionales") == "capital"


class TestAccionario:
    def test_cambios_propiedad(self):
        assert classificar("Cambios en la propiedad y/o toma de control") == "accionario"

    def test_transacciones_relacionadas(self):
        assert classificar("Transacciones con personas relacionadas o con interés") == "accionario"


class TestCredito:
    def test_renegociacion_creditos(self):
        assert classificar("Suscripción o renegociación de créditos") == "credito"

    def test_renovacion_contratos(self):
        assert classificar("Suscripción o renovación de contratos") == "credito"


class TestOutro:
    def test_otros(self):
        assert classificar("Otros") == "outro"

    def test_contingencias(self):
        assert classificar("Contingencias, huelgas, paralización de actividades") == "outro"

    def test_vazio(self):
        assert classificar("") == "outro"

    def test_none_like(self):
        assert classificar(None) == "outro"  # type: ignore


class TestConcatenados:
    def test_dividendo_junta_pega_primeiro(self):
        desc = "Reparto de utilidades (pago de dividendos) Junta ordinaria de accionistas"
        assert classificar(desc) == "dividendo"

    def test_junta_directorio(self):
        desc = "Junta ordinaria de accionistas, citaciones, acuerdos y proposiciones. Cambios en la administración"
        assert classificar(desc) == "junta"
