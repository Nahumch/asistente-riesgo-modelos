"""Paso 1: indexar y calibrar la recuperación normativa.

Qué demuestra: PDF por página, embeddings OpenAI y persistencia SQLite.
Concepto del sílabo: preparación y confiabilidad del agente en producción.
Cómo se ejecuta:
    uv run paso1_indexar_normativa.py
"""

import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from asistente.configuracion import BACKEND
from asistente.utils.documentos import Indice, referencia

CONSULTAS = [
    ("¿Cuál es la frecuencia del seguimiento de modelos de categoría baja en la política interna?", True,
     "politica-interna-riesgo-modelos.md"),
    ("¿Cuál es el plazo para subsanar debilidades de prioridad media?", True,
     "politica-interna-riesgo-modelos.md"),
    ("Board of directors and senior management model risk management responsibilities", True,
     "occ-2011-12-model-risk-management.pdf"),
    ("¿Cuál es la receta del arroz con pollo?", False, None),
    ("¿Quién ganó el campeonato mundial de fútbol de 1998?", False, None),
    ("¿Cuáles son las dosis para tratar la gripe con antibióticos?", False, None),
]


def main():
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    print("Fecha y hora (Lima):", datetime.now(ZoneInfo("America/Lima")).isoformat(), flush=True)
    indice = Indice(crear=True)
    try:
        cantidad = indice.indexar()
        resultados = []
        positivos, negativos = [], []
        for consulta, pertinente, fuente in CONSULTAS:
            hallazgos = indice.buscar(consulta, filtrar=False)
            puntaje = max((h["puntaje"] for h in hallazgos), default=-1)
            if pertinente:
                correctos = [h["puntaje"] for h in hallazgos if h["fuente"] == fuente]
                if not correctos:
                    raise ValueError("La calibración no recuperó una fuente esperada; revisa los resultados.")
                positivos.append(max(correctos))
            else:
                negativos.append(puntaje)
            resultados.append({"consulta": consulta, "pertinente": pertinente,
                               "fragmentos": [{"referencia": referencia(h), "puntaje": h["puntaje"]} for h in hallazgos]})
            print(f"Calibración: {consulta} -> mejor puntaje {puntaje:.3f}", flush=True)
        reporte = {"fecha": datetime.now(ZoneInfo("America/Lima")).isoformat(),
                   "metrica": "similitud coseno", "fragmentos": cantidad,
                   "consultas": resultados, "huella": indice.leer("huella")}
        margen = min(positivos) - max(negativos)
        if margen <= 0:
            reporte["estado"] = "revisar: puntajes solapados"
        else:
            umbral = (min(positivos) + max(negativos)) / 2
            reporte.update(estado="listo", umbral=umbral)
            indice.guardar("umbral", umbral)
            indice.guardar("estado", "listo")
        (BACKEND / "datos" / "calibracion_rag.json").write_text(
            json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
        if margen <= 0:
            raise ValueError("No se separan positivos y negativos. Índice sin habilitar para consultas.")
        print(f"Índice listo: {cantidad} fragmentos; umbral inicial {umbral:.4f}.")
        print("Calibración de seis consultas; no es el resultado de los 20 escenarios de evaluación.")
    finally:
        indice.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"No se completó la indexación: {type(error).__name__}.")
        raise SystemExit(1)
