"""Trazas filtradas y feedback vinculado por el servidor."""

import os
import re
import json
from functools import lru_cache
from uuid import uuid5, NAMESPACE_URL

import langsmith as ls
from langsmith.utils import LangSmithNotFoundError

from asistente.privacidad import PATRONES

AGENTE = "asistente-riesgo-modelos"


def filtrar(valor):
    if isinstance(valor, dict):
        return {str(k): ("[OCULTO]" if re.search(r"(?i)(api.?key|authorization|password|contraseñ|secret)", str(k))
                         else filtrar(v)) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [filtrar(v) for v in valor]
    if isinstance(valor, str):
        if valor.lstrip().startswith(("{", "[")):
            try:
                objeto = json.loads(valor)
            except (ValueError, TypeError):
                pass
            else:
                if isinstance(objeto, (dict, list)):
                    return json.dumps(filtrar(objeto), ensure_ascii=False)
        identificadores = []
        def proteger(coincidencia):
            identificadores.append(coincidencia.group())
            return f"__IDENTIFICADOR_{len(identificadores) - 1}__"
        valor = re.sub(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b", proteger, valor)
        for patron in PATRONES:
            valor = re.sub(patron, "[OCULTO]", valor)
        for numero, identificador in enumerate(identificadores):
            valor = valor.replace(f"__IDENTIFICADOR_{numero}__", identificador)
    return valor


def habilitada():
    return os.getenv("LANGSMITH_TRACING", "false").lower() == "true"


def direccion():
    return ls.agent_address(id=os.getenv("LANGSMITH_AGENT_ID", AGENTE),
                            environment=os.getenv("LANGSMITH_AGENT_ENVIRONMENT", "local"))


@lru_cache(maxsize=1)
def cliente():
    return ls.Client(hide_inputs=filtrar, hide_outputs=filtrar, hide_metadata=filtrar,
                     timeout_ms=15000)


def publicar_opinion(registro, respuesta_id, hilo, le_sirvio, comentario):
    with registro.conexion() as db:
        fila = db.execute("SELECT respuesta FROM solicitudes WHERE id=? AND hilo=?",
                          (respuesta_id, hilo)).fetchone()
    respuesta = json.loads(fila[0]) if fila and fila[0] else {}
    run_id = respuesta.get("run_id")
    if not habilitada() or not run_id:
        return "local"
    try:
        identificador = uuid5(NAMESPACE_URL, f"opinion:{respuesta_id}")
        try:
            cliente().read_feedback(identificador)
        except LangSmithNotFoundError:
            cliente().create_feedback(run_id, "utilidad_usuario", score=int(le_sirvio),
                                      comment=filtrar(comentario), feedback_id=identificador,
                                      address=direccion())
        else:
            cliente().update_feedback(identificador, score=int(le_sirvio), comment=filtrar(comentario))
        return "langsmith"
    except Exception:
        return "local_pendiente_langsmith"
