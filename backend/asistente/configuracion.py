"""Configuración compartida, sin llamadas a proveedores al importar."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
PROYECTO = BACKEND.parent
load_dotenv(BACKEND / ".env", override=False, encoding="utf-8-sig")
load_dotenv(PROYECTO / ".env", override=False, encoding="utf-8-sig")
MODELO = os.getenv("OPENAI_MODEL", "gpt-6.1-terra")
MODELO_EMBEDDINGS = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
MODELO_JUEZ = os.getenv("OPENAI_JUDGE_MODEL", "gpt-6.2-sol")
RAZONAMIENTO = os.getenv("OPENAI_REASONING_EFFORT", "medium")
DOCUMENTOS = BACKEND / "documentos"
INVENTARIO = BACKEND / "datos" / "inventario_modelos.csv"


@dataclass
class Contexto:
    fecha: str

