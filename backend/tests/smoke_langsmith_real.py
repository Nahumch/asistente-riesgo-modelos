"""Qué demuestra: tres consultas web trazadas y una falla de API controlada.
Concepto del sílabo: inspección de trazas y feedback desde el servicio web.
Cómo se ejecuta: uv run --locked python -m tests.smoke_langsmith_real --remoto
"""

import argparse
import asyncio
import json
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import requests
from fastapi.testclient import TestClient

from api.main import crear_app
from asistente.configuracion import BACKEND
from asistente.local import SesionLocal
from asistente.observabilidad import cliente, filtrar
from asistente.inspeccion import leer_traza

SALIDA = BACKEND / "datos" / "evaluaciones"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--remoto", action="store_true")
    if not parser.parse_args().remoto:
        parser.error("Usa --remoto para comprobar OpenAI y LangSmith con datos ficticios.")
    SALIDA.mkdir(exist_ok=True)
    sesion = SesionLocal(BACKEND / ".pruebas_temporales" / "trazas_web" / str(uuid4()))
    servicio = cliente()
    trazas = []
    preguntas = [("normativa", "¿Cuál es la frecuencia mínima del seguimiento de modelos según SBS?"),
                 ("calculo", "Consulta MC-01 y calcula el vencimiento de su validación."),
                 ("aviso", "Prepara un aviso simulado al dueño de MC-01 sobre su validación: consulta el inventario, calcula vencimiento y solicita mi aprobación."),
                 ("fallo_controlado", "Consulta feriados peruanos y días hábiles entre 2026-12-01 y 2026-12-31.")]
    with TestClient(crear_app(lambda: sesion, clave="")) as web:
        for nombre, pregunta in preguntas:
            hilo = str(uuid4())
            pedido = {"hilo_id": hilo, "analista": "analista_demo", "solicitud_id": str(uuid4()), "pregunta": pregunta}
            if nombre == "fallo_controlado":
                with patch("asistente.utils.tools.requests.get", side_effect=requests.Timeout("Fallo simulado")):
                    respuesta = web.post("/preguntar", json=pedido)
            else:
                respuesta = web.post("/preguntar", json=pedido)
            assert respuesta.status_code == 200, respuesta.status_code
            datos = respuesta.json()
            assert datos["run_id"], datos["estado"]
            trazas.append({"tipo": nombre, "hilo_id": hilo, "respuesta": datos})
            print(nombre, datos["estado"], datos["run_id"], flush=True)
            if nombre == "normativa":
                assert web.post("/preguntar", json=pedido).json() == datos
                opinion = {"hilo_id": hilo, "analista": "analista_demo", "respuesta_id": datos["respuesta_id"],
                           "le_sirvio": True, "comentario": "Opinión ficticia del recorrido de prueba."}
                for _ in range(2):
                    feedback = web.post("/feedback", json=opinion).json()
                    assert feedback["destino"] == "langsmith", feedback
                servicio.flush()
                opiniones = list(servicio.list_feedback(run_ids=[datos["run_id"]], feedback_key=["utilidad_usuario"]))
                assert len(opiniones) == 1 and opiniones[0].score == 1
                trazas[-1]["feedback_id"] = str(opiniones[0].id)
                print("Feedback confirmado en LangSmith; reenvío sin duplicación.", flush=True)
            if nombre == "aviso":
                if datos["estado"] != "pendiente_aprobacion":
                    trazas[-1]["tipo"] = "aviso_borrador_sin_pausa"
                    datos = web.post("/preguntar", json={"hilo_id": hilo, "analista": "analista_demo",
                                     "solicitud_id": str(uuid4()),
                                     "pregunta": "Genera ahora la solicitud pendiente con la herramienta enviar_aviso. Mi decisión se dará después mediante el botón de aprobación; todavía no he aprobado."}).json()
                    trazas.append({"tipo": "aviso_solicitud_guiada", "hilo_id": hilo, "respuesta": datos})
                    print("Solicitud guiada de la herramienta para comprobar la pausa, no corrección del fallo de línea base.", flush=True)
                assert datos["estado"] == "pendiente_aprobacion"
                assert not sesion.registro.avisos()
                decision = web.post("/decidir_aviso", json={"hilo_id": hilo, "analista": "analista_demo",
                                    "solicitud_id": str(uuid4()), "interrupcion_id": datos["pendientes"][0]["id"],
                                    "decision": "approve"}).json()
                assert decision["estado"] == "completado" and len(sesion.registro.avisos()) == 1
                trazas.append({"tipo": "aviso_reanudado", "hilo_id": hilo, "respuesta": decision})
    servicio.flush()
    agente = servicio.agents.retrieve("asistente-riesgo-modelos")
    proyecto_id = next(e.tracer_session_id for e in agente.environments if e.environment == "LOCAL")
    async def inspeccionar():
        return [await leer_traza(d["respuesta"]["run_id"], proyecto_id) for d in trazas]
    lecturas = asyncio.run(inspeccionar())
    for dato, (run, nodos, url) in zip(trazas, lecturas):
        modelos = [r for r in nodos if str(r.run_type).lower() == "llm"]
        herramientas = [r for r in nodos if str(r.run_type).lower() == "tool"]
        dato.update({"url": url,
                     "consulta_id": (run.extra or {}).get("metadata", {}).get("consulta_id"),
                     "segundos_activos": (run.end_time - run.start_time).total_seconds(),
                     "llamadas_modelo": len(modelos), "tokens_modelo": sum(r.total_tokens or 0 for r in modelos),
                     "errores_nodos": sum(bool(r.error) for r in nodos),
                     "tools": [{"nombre": r.name, "entrada": r.inputs, "salida": r.outputs, "error": bool(r.error)}
                               for r in herramientas]})
        print(dato["tipo"], "llamadas:", len(modelos), "tokens:", dato["tokens_modelo"], flush=True)
    aviso = [t for t in trazas if t["tipo"] in ("aviso", "aviso_solicitud_guiada", "aviso_reanudado")]
    assert aviso[0]["consulta_id"] and aviso[0]["consulta_id"] == aviso[1]["consulta_id"]
    destino = SALIDA / f"trazas_web_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    destino.write_text(json.dumps(filtrar({"fecha_lima": datetime.now(ZoneInfo('America/Lima')).isoformat(),
                                           "trazas": trazas}), indent=2, ensure_ascii=False), encoding="utf-8")
    print("Evidencia:", destino.name, flush=True)


if __name__ == "__main__":
    main()
