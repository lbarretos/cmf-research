"""
Classificação temática de Hechos Esenciales.

As descrições no portal CMF são labels padronizados (campo "Materia"),
frequentemente concatenados quando múltiplos temas se aplicam.
Este classificador usa correspondência direta de substring nesses labels.

Categorias (prioridade da ordem — a primeira correspondência vence):
  dividendo   — reparto de utilidades, políticas de dividendos
  junta       — citação/acordo de junta ordinária ou extraordinária de acionistas
  directorio  — mudanças na administração, representante legal
  m_a         — divisão, fusão, aquisição/alienação de pacotes acionários
  capital     — colocação de valores (emissão de ações/bônus)
  accionario  — mudanças na propriedade, toma de controle, transações com relacionados
  credito     — suscripção/renegociação de créditos, contratos
  outro       — Otros, contingências, domicílio, etc.
"""

_REGRAS: list[tuple[str, list[str]]] = [
    ("dividendo", [
        "reparto de utilidades",
        "pago de dividendos",
        "políticas de dividendos",
        "política de inversión y financiamiento",
    ]),
    ("junta", [
        "junta ordinaria de accionistas",
        "junta extraordinaria de accionistas",
    ]),
    ("directorio", [
        "cambios en la administración",
        "cambio de representante legal",
        "cambio de domicilio",
    ]),
    ("m_a", [
        "división, fusión o constitución",
        "activos o paquetes accionarios",
        "aceptacion o retiro de socio",
    ]),
    ("capital", [
        "colocación de valores",
    ]),
    ("accionario", [
        "cambios en la propiedad",
        "toma de control",
        "transacciones con personas relacionadas",
        "cesacion de pagos",
        "perdida de independencia",
    ]),
    ("credito", [
        "suscripción o renegociación de créditos",
        "suscripción o renovación de contratos",
    ]),
]


def classificar(descripcion: str) -> str:
    """Retorna a categoria do hecho. Nunca lança exceção."""
    if not descripcion:
        return "outro"
    texto = descripcion.lower()
    for categoria, substrings in _REGRAS:
        for s in substrings:
            if s in texto:
                return categoria
    return "outro"
