"""
Classifica transações Art. 20 por perfil do insider.

Categorias:
  compra_diretoria   — compra por Diretor / Gerente / Cônjuge / Entidade vinculada
  venda_diretoria    — venda por Diretor / Gerente / Cônjuge / Entidade vinculada
  compra_majoritario — compra por Acionista Majoritário
  venda_majoritario  — venda por Acionista Majoritário
  outro              — insider não identificado ou tipo de transação diferente (ex: SVPE)

Relações CMF relevantes:
  D=Director, G=Gerente, AM=Accionista Mayoritario, C=Cónyuge, EDI=Entidad de Interés

Uso:
  python scripts/ingest/classify_art20.py             # classifica todos sem categoria
  python scripts/ingest/classify_art20.py --rut <RUT> # apenas uma empresa
  python scripts/ingest/classify_art20.py --dry-run   # mostra distribuição sem salvar
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_db

_DIRETORIA = frozenset(("D", "G", "C", "EDI"))
_MAJORITARIO = frozenset(("AM",))


def classify_transacao(tipo_transacao: str, relacion: str) -> str:
    """Retorna categoria para uma transação Art. 20."""
    t = (tipo_transacao or "").upper()
    r = (relacion or "").upper()
    if r in _MAJORITARIO:
        return "compra_majoritario" if t == "A" else "venda_majoritario" if t == "E" else "outro"
    if r in _DIRETORIA:
        return "compra_diretoria" if t == "A" else "venda_diretoria" if t == "E" else "outro"
    return "outro"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Mostra distribuição sem salvar")
    parser.add_argument("--rut", help="Processar apenas este RUT")
    parser.add_argument("--reclassificar", action="store_true",
                        help="Reclassifica inclusive registros que já têm categoria")
    args = parser.parse_args()

    conn = get_db()

    where_parts = []
    params: list = []
    if not args.reclassificar:
        where_parts.append("categoria IS NULL")
    if args.rut:
        where_parts.append("rut_empresa = ?")
        params.append(args.rut)

    where_clause = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

    rows = conn.execute(
        f"SELECT id, tipo_transacao, relacion FROM cmf_art20 {where_clause}",
        params,
    ).fetchall()

    updates = [(classify_transacao(r[1], r[2]), r[0]) for r in rows]

    from collections import Counter
    dist = Counter(cat for cat, _ in updates)
    print(f"Transações a classificar: {len(updates)}")
    for cat, n in sorted(dist.items(), key=lambda x: -x[1]):
        print(f"  {cat:<25} {n:>6}")

    if not args.dry_run and updates:
        conn.executemany("UPDATE cmf_art20 SET categoria = ? WHERE id = ?", updates)
        conn.commit()
        print("Classificação salva.")

    conn.close()


if __name__ == "__main__":
    main()
