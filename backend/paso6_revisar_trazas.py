"""Qué demuestra: inspección de trazas existentes y auditoría del juez.
Concepto del sílabo: distinguir fallos del agente, del evaluador y de una API.
Cómo se ejecuta: uv run --locked paso6_revisar_trazas.py
Este número identifica el script, no autoriza el nivel de despliegue.
"""

import asyncio
import json
import re

from asistente.configuracion import BACKEND
from asistente.inspeccion import leer_traza
from asistente.observabilidad import cliente, filtrar

SALIDA = BACKEND / "datos" / "evaluaciones"


def cargas(valor):
    if isinstance(valor, dict):
        if {"pregunta", "referencia", "respuesta"} <= valor.keys():
            yield valor
        for v in valor.values():
            yield from cargas(v)
    elif isinstance(valor, list):
        for v in valor:
            yield from cargas(v)
    elif isinstance(valor, str):
        try:
            objeto = json.loads(valor)
        except (ValueError, TypeError):
            for coincidencia in re.finditer(r'"respuesta"\s*:\s*', valor):
                try:
                    respuesta, _ = json.JSONDecoder().raw_decode(valor[coincidencia.end():])
                except ValueError:
                    continue
                if isinstance(respuesta, str):
                    yield {"respuesta": respuesta}
            return
        if isinstance(objeto, (dict, list)):
            yield from cargas(objeto)


async def inspeccionar():
    servicio = cliente()
    agente = servicio.agents.retrieve("asistente-riesgo-modelos")
    proyecto_id = next(e.tracer_session_id for e in agente.environments if e.environment == "LOCAL")
    ruta = sorted(SALIDA.glob("trazas_web_[0-9]*.json"))[-1]
    evidencia = json.loads(ruta.read_text(encoding="utf-8"))
    for dato in evidencia["trazas"]:
        run, nodos, url = await leer_traza(dato["respuesta"]["run_id"], proyecto_id)
        dato["url"] = url
        dato["errores_detalle"] = [{"nombre": n.name, "tipo": n.run_type, "error": filtrar(n.error)}
                                  for n in nodos if n.error]
        print(dato["tipo"], "nodos", len(nodos), "errores", len(dato["errores_detalle"]))
    (SALIDA / "trazas_web_verificadas.json").write_text(json.dumps(filtrar(evidencia), indent=2, ensure_ascii=False), encoding="utf-8")
    ruta_base = SALIDA / (SALIDA / "ultima_base.txt").read_text(encoding="utf-8").strip()
    base = json.loads(ruta_base.read_text(encoding="utf-8"))
    juicios = json.loads(ruta_base.with_name(ruta_base.stem + "_juez.json").read_text(encoding="utf-8"))
    proyecto_juez = servicio.read_project(project_name="evaluators")
    auditoria = []
    for caso in juicios["casos"]:
        if not caso["caso_id"].startswith("N"):
            continue
        run_id = caso["criterios"][0]["source_run_id"]
        run, nodos, url = await leer_traza(run_id, str(proyecto_juez.id))
        payloads = [p for n in nodos if str(n.run_type).lower() == "llm" for p in cargas(n.inputs)]
        salida = next(c["salida"]["respuesta"] for c in base["casos"] if c["caso_id"] == caso["caso_id"])
        coincide = any(p.get("respuesta") == salida for p in payloads) if payloads else None
        auditoria.append({"caso_id": caso["caso_id"], "respuesta_entregada_al_juez": coincide,
                          "run_id_juez": run_id, "url": url,
                          "caracteres_respuesta": len(salida), "payloads_encontrados": len(payloads)})
        print(caso["caso_id"], "respuesta entregada al juez:", coincide)
    (SALIDA / "auditoria_juez.json").write_text(json.dumps(auditoria, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(inspeccionar())
