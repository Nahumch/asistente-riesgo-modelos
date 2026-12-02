"""Filtros previos a modelos, memoria y trazas. No detectan todo dato sensible."""

import re

PATRONES = (
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|lsv2_[A-Za-z0-9_-]{16,})\b",
    r"(?i)\b(?:contraseña|password|token|api[_ -]?key|clave secreta)\s*(?:es\s+|[:=]\s*)\S+",
    r"\b\d{8}\b",
    r"\b(?:\d[ -]?){13,19}\b",
)


def validar_texto(texto: str, limite: int = 4000) -> str:
    if not isinstance(texto, str) or not texto.strip() or len(texto) > limite:
        raise ValueError("Texto vacío o demasiado extenso.")
    if any(re.search(patron, texto) for patron in PATRONES):
        raise ValueError("Retira las credenciales o datos personales antes de continuar.")
    return texto.strip()

