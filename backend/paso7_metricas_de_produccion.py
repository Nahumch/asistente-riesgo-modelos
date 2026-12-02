"""Qué demuestra: volumen, latencia, errores, tokens y feedback observados.
Concepto del sílabo: métricas de producción (plantilla de clase 4, paso 1).
Cómo se ejecuta: uv run --locked paso7_metricas_de_produccion.py [--entorno local] [--dias 7]
"""

import argparse
import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from asistente.configuracion import BACKEND
from asistente.metricas import resumir
from asistente.observabilidad import cliente

CAMPOS = ["ID", "NAME", "RUN_TYPE", "START_TIME", "END_TIME", "ERROR", "INPUTS", "OUTPUTS",
          "EXTRA", "METADATA", "TRACE_ID", "PARENT_RUN_IDS", "FEEDBACK_STATS",
          "PROMPT_TOKENS", "COMPLETION_TOKENS", "TOTAL_COST"]


async def medir(entorno, dias):
    servicio = cliente()
    destino = await servicio.sessions.resolve(kind="AGENT", id=os.getenv("LANGSMITH_AGENT_ID", "asistente-riesgo-modelos"),
                                               environment=entorno.upper())
    desde = datetime.now(timezone.utc) - timedelta(days=dias)
    raices = []
    async for run in servicio.runs.query(project_ids=[destino.session_id], is_root=True, min_start_time=desde,
                                         selects=CAMPOS, include_subtree_usage=False):
        if run.name == "consulta-riesgo-modelos":
            raices.append(run)
    nodos = {}
    for raiz in raices:
        traza = await servicio.traces.list_runs(str(raiz.trace_id), project_id=str(destino.session_id), selects=CAMPOS)
        for run in traza.items or []:
            if run.id == raiz.id or raiz.id in (run.parent_run_ids or []):
                nodos[str(run.id)] = run
    resultado = {"fecha_lima": datetime.now(ZoneInfo("America/Lima")).isoformat(), "entorno": entorno,
                 "desde_utc": desde.isoformat(), "proyecto_id": str(destino.session_id),
                 "datos_disponibles": bool(raices), "metricas": resumir(raices, list(nodos.values()))}
    carpeta = BACKEND / "datos" / "metricas"
    carpeta.mkdir(exist_ok=True)
    archivo = carpeta / f"{entorno}_{datetime.now(ZoneInfo('America/Lima')).strftime('%Y%m%d_%H%M%S')}.json"
    archivo.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    if not raices:
        print("Sin consultas trazadas en este ambiente. No es una medición de funcionamiento en producción.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--entorno", choices=["local", "production"], default="production")
    parser.add_argument("--dias", type=int, choices=range(1, 31), default=7)
    args = parser.parse_args()
    asyncio.run(medir(args.entorno, args.dias))
