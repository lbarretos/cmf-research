"""
Pre-flight: testa o acesso ao portal CMF Chile e tenta identificar o endpoint de Hechos Esenciales.

Uso:
    python scripts/preflight/check_cmf_portal.py

O que este script faz:
    1. Testa se o portal CMF está acessível via httpx (sem browser)
    2. Testa se a página de Hechos Esenciales retorna HTML utilizável
    3. Tenta uma busca por RUT via httpx e reporta o resultado

Se o portal exigir JavaScript para carregar os dados:
    - Instale playwright: pip install playwright && playwright install chromium
    - Edite este script para usar playwright e reexecute

Após identificar o endpoint, preencha download_hechos_por_rut() em ingest_hechos.py.
"""
import sys
import httpx

CMF_PORTAL_URL = "https://www.cmfchile.cl/portal/principal/613/w3-propertyname-815.html"
TEST_RUT = "93007000"  # SQM sem pontos nem dígito verificador

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9,pt-BR;q=0.8",
}


def test_portal_access():
    print(f"1. Testando acesso ao portal CMF: {CMF_PORTAL_URL}")
    try:
        r = httpx.get(CMF_PORTAL_URL, headers=HEADERS, timeout=15, follow_redirects=True)
        print(f"   Status: {r.status_code}")
        if r.status_code == 200:
            print(f"   HTML recebido: {len(r.text)} chars")
            if "hecho" in r.text.lower() or "esencial" in r.text.lower():
                print("   ✓ Conteúdo de Hechos Esenciales detectado no HTML")
            else:
                print("   ⚠ Hechos Esenciales não encontrado no HTML — provavelmente carregado via AJAX")
                print("     → Próximo passo: inspecionar Network tab no Chrome com DevTools")
        elif r.status_code == 403:
            print("   ✗ 403 Forbidden — portal bloqueou o acesso automatizado")
        else:
            print(f"   ✗ Resposta inesperada: {r.status_code}")
        return r.status_code == 200
    except httpx.ConnectError as e:
        print(f"   ✗ Conexão recusada: {e}")
        return False
    except Exception as e:
        print(f"   ✗ Erro: {e}")
        return False


def test_sanciones_access():
    url = "https://www.cmfchile.cl/institucional/sanciones/sanciones_mercados_entidad.php"
    print(f"\n2. Testando acesso à tabela de sanções: {url}")
    try:
        r = httpx.get(url, headers=HEADERS, timeout=15, follow_redirects=True)
        print(f"   Status: {r.status_code}")
        if r.status_code == 200:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(r.text, "html.parser")
            tables = soup.find_all("table")
            print(f"   Tabelas HTML encontradas: {len(tables)}")
            if tables:
                rows = tables[0].find_all("tr")
                print(f"   Linhas na primeira tabela: {len(rows)}")
                if rows:
                    cols = [td.get_text(strip=True) for td in rows[0].find_all(["th", "td"])]
                    print(f"   Colunas: {cols}")
                    print("   ✓ Tabela de sanções acessível via HTML estático — httpx funciona!")
            else:
                print("   ⚠ Sem tabela HTML detectada — pode ser AJAX")
        return r.status_code == 200
    except Exception as e:
        print(f"   ✗ Erro: {e}")
        return False


def instructions():
    print("\n" + "=" * 60)
    print("PRÓXIMOS PASSOS (pre-flight manual):")
    print("=" * 60)
    print()
    print("A) Se o portal principal carrega via AJAX:")
    print("   1. Abra no Chrome: " + CMF_PORTAL_URL)
    print("   2. DevTools → Network tab (F12 → Network)")
    print("   3. No campo de busca do portal, pesquise: " + TEST_RUT)
    print("   4. Observe as chamadas XHR/Fetch no Network tab")
    print("   5. Copie o endpoint (URL + headers + payload)")
    print("   6. Cole no ingest_hechos.py → download_hechos_por_rut()")
    print()
    print("B) Se precisar de playwright (JS obrigatório):")
    print("   pip install playwright && playwright install chromium")
    print()
    print("C) Verificar datos.cmfchile.cl (pode ter bulk download):")
    print("   Abra: https://datos.cmfchile.cl")
    print("   Procure datasets de 'Hechos Esenciales' ou 'emisores'")
    print()


if __name__ == "__main__":
    print("=" * 60)
    print("CMF Chile — Pre-flight Check")
    print("=" * 60)
    portal_ok = test_portal_access()
    sanciones_ok = test_sanciones_access()
    instructions()

    if sanciones_ok:
        print("✓ Sanções: acessíveis. Implemente ingest_sanciones.py.")
    if not portal_ok:
        print("✗ Portal principal: inacessível via httpx. Necessário playwright ou manual.")
    print()
