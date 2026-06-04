"""
Pre-flight: testa o acesso ao portal CMF Chile.

Uso:
    python scripts/preflight/check_cmf_portal.py

O que este script faz:
    1. Testa o endpoint real de busca de entidades (consulta_busqueda.php)
       com o RUT da SQM — o mesmo endpoint usado pelo ingest_hechos.py.
    2. Testa se a tabela de sanções retorna HTML utilizável.

Retorna exit code 0 se tudo acessível, 1 se algum endpoint falhar.
No GitHub Actions, use continue-on-error: true para não bloquear o ingest.
"""
import sys
import httpx
from bs4 import BeautifulSoup

SEARCH_URL = "https://www.cmfchile.cl/institucional/mercados/consulta_busqueda.php"
SANCIONES_URL = "https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php"
TEST_RUT_SIN_DV = "93007000"  # SQM — empresa ativa e estável, sem DV

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9,pt-BR;q=0.8",
}


def test_ingest_endpoint():
    """Testa o endpoint real usado pelo ingest_hechos.py (consulta_busqueda.php)."""
    print(f"1. Testando endpoint de ingest: {SEARCH_URL}?entidad_web=G&valor={TEST_RUT_SIN_DV}")
    try:
        r = httpx.get(
            SEARCH_URL,
            params={"entidad_web": "G", "valor": TEST_RUT_SIN_DV},
            headers=HEADERS,
            timeout=15,
            follow_redirects=True,
        )
        print(f"   Status: {r.status_code}")
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            link = soup.find("a", href=lambda h: h and "entidad.php" in h)
            if link:
                print(f"   ✓ Entidade encontrada: {link.get_text(strip=True)[:80]}")
                return True
            else:
                print("   ✗ Endpoint respondeu mas entidade SQM não encontrada no HTML")
                return False
        elif r.status_code == 403:
            print("   ✗ 403 Forbidden — portal bloqueou o acesso automatizado")
        else:
            print(f"   ✗ Resposta inesperada: {r.status_code}")
        return False
    except httpx.ConnectError as e:
        print(f"   ✗ Conexão recusada: {e}")
        return False
    except httpx.TimeoutException:
        print("   ✗ Timeout (15s) — portal inacessível ou muito lento")
        return False
    except Exception as e:
        print(f"   ✗ Erro: {e}")
        return False


def test_sanciones_access():
    print(f"\n2. Testando acesso à tabela de sanções: {SANCIONES_URL}")
    try:
        r = httpx.get(SANCIONES_URL, headers=HEADERS, timeout=15, follow_redirects=True)
        print(f"   Status: {r.status_code}")
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            tables = soup.find_all("table")
            print(f"   Tabelas HTML encontradas: {len(tables)}")
            if tables:
                rows = tables[0].find_all("tr")
                print(f"   Linhas na primeira tabela: {len(rows)}")
                if rows:
                    cols = [td.get_text(strip=True) for td in rows[0].find_all(["th", "td"])]
                    print(f"   Colunas: {cols}")
                    print("   ✓ Tabela de sanções acessível")
            else:
                print("   ⚠ Sem tabela HTML detectada — pode ser AJAX")
        return r.status_code == 200
    except Exception as e:
        print(f"   ✗ Erro: {e}")
        return False


if __name__ == "__main__":
    print("=" * 60)
    print("CMF Chile — Pre-flight Check")
    print("=" * 60)
    ingest_ok = test_ingest_endpoint()
    sanciones_ok = test_sanciones_access()

    print()
    if ingest_ok:
        print("✓ Endpoint de ingest (consulta_busqueda.php): acessível.")
    else:
        print("✗ Endpoint de ingest inacessível — ingest_hechos.py provavelmente falhará.")
    if sanciones_ok:
        print("✓ Sanções: acessíveis.")
    else:
        print("✗ Sanções inacessíveis.")
    print()

    if not ingest_ok:
        sys.exit(1)
