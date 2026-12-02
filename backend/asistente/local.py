"""Sesión persistente y decisiones reutilizables por la futura API."""

import os
import logging
import sqlite3
import uuid
import langsmith as ls
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.store.sqlite import SqliteStore
from langgraph.types import Command

from asistente.agent import Contexto, TOPE_DE_PASOS, armar_agente
from asistente.almacen import Registro
from asistente.configuracion import BACKEND
from asistente.privacidad import validar_texto
from asistente.observabilidad import cliente, direccion, habilitada
from asistente.utils.documentos import Indice
from asistente.utils.tools import hoy


class SesionLocal:
    def __init__(self, carpeta=None, indice=None, modelo=None):
        self.carpeta = Path(carpeta or BACKEND / "estado")
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.version = os.getenv("VERSION_AGENTE", "v1")
        self.canal = "terminal"
        self.indice = indice or Indice()
        self.propietario_indice = indice is None
        self.registro = Registro(self.carpeta / "registro.db")
        self.conexiones = [sqlite3.connect(self.carpeta / "memoria.db", check_same_thread=False),
                           sqlite3.connect(self.carpeta / "preferencias.db", check_same_thread=False, isolation_level=None)]
        self.checkpointer = SqliteSaver(self.conexiones[0])
        self.store = SqliteStore(self.conexiones[1])
        self.store.setup()
        self.agente = armar_agente(self.indice, self.registro, self.checkpointer, self.store, modelo)

    def configuracion(self, hilo, analista, fecha=None):
        try:
            uuid.UUID(hilo)
        except (ValueError, AttributeError, TypeError):
            validar_texto(hilo, 100)
        validar_texto(analista, 60)
        self.registro.vincular(hilo, analista, self.version)
        return {"configurable": {"thread_id": hilo, "analista": analista,
                                 "fecha": fecha or hoy().isoformat()},
                "recursion_limit": TOPE_DE_PASOS,
                "run_name": "consulta-riesgo", "tags": [self.canal, self.version],
                "metadata": {"version": self.version, "canal": self.canal, "consulta_id": str(uuid.uuid4()),
                             "ambiente": os.getenv("LANGSMITH_AGENT_ENVIRONMENT", "local"),
                             "revision": os.getenv("RENDER_GIT_COMMIT", "local")}}

    def _pendientes(self, snapshot, hilo):
        salida = []
        for pausa in snapshot.interrupts:
            accion = pausa.value
            if accion.get("type") != "tool_approval" or accion.get("name") != "enviar_aviso":
                raise ValueError("Interrupción desconocida; no se ejecutará.")
            for valor in accion["args"].values():
                validar_texto(valor)
            self.registro.pendiente(hilo, pausa.id, accion["tool_call_id"], accion["args"])
            salida.append({"id": pausa.id, "herramienta": accion["name"], "argumentos": accion["args"]})
        return salida

    def _resultado(self, config, pendientes=None):
        snapshot = self.agente.get_state(config)
        pendientes = self._pendientes(snapshot, config["configurable"]["thread_id"]) if pendientes is None else pendientes
        mensajes = snapshot.values.get("messages", [])
        herramientas, fuentes, llamadas = [], [], set()
        for mensaje in reversed(mensajes):
            if mensaje.type == "human":
                break
            if mensaje.type == "ai":
                llamadas.update(c["id"] for c in mensaje.tool_calls)
            if mensaje.type == "tool":
                herramientas.insert(0, mensaje.name)
                fuentes.extend(getattr(mensaje, "artifact", None) or [])
        acciones = self.registro.estados(config["configurable"]["thread_id"], llamadas)
        if pendientes:
            return {"estado": "pendiente_aprobacion", "respuesta": "", "pendientes": pendientes,
                    "herramientas": herramientas, "fuentes": fuentes, "acciones": acciones}
        ultimo = mensajes[-1] if mensajes else None
        texto = ultimo.text if ultimo and ultimo.type == "ai" and not ultimo.tool_calls else ""
        return {"estado": "completado" if texto else "error",
                "respuesta": texto or "El modelo no devolvió una respuesta final. Revisa el estado antes de repetir.",
                "pendientes": [], "herramientas": herramientas, "fuentes": fuentes, "acciones": acciones}

    def _invocar(self, entrada, config):
        if not habilitada():
            with ls.tracing_context(enabled=False):
                return self._ejecutar(entrada, config)
        snapshot = self.agente.get_state(config)
        previa = (snapshot.metadata or {}).get("consulta_id")
        if not isinstance(entrada, dict) and previa:
            config["metadata"]["consulta_id"] = previa
        padre = ls.get_current_run_tree()
        resultado = None
        try:
            opciones = {} if padre else {"address": direccion()}
            with ls.tracing_context(enabled=True, client=cliente()):
                with ls.trace("consulta-riesgo-modelos", inputs={"entrada": entrada},
                              metadata=config["metadata"], tags=config["tags"],
                              client=cliente(), **opciones) as traza:
                    resultado = self._ejecutar(entrada, config)
                    traza.end(outputs=resultado,
                              error=resultado["respuesta"] if resultado["estado"] == "error" else None)
                    return {**resultado, "run_id": str(traza.id)}
        except Exception as error:
            logging.getLogger(__name__).warning("Incidencia de trazado: %s", type(error).__name__)
            if resultado is not None:
                return resultado
            with ls.tracing_context(enabled=False):
                return self._ejecutar(entrada, config)

    def _ejecutar(self, entrada, config):
        try:
            self.agente.invoke(entrada, config=config, context=Contexto(config["configurable"]["fecha"]))
            return self._resultado(config)
        except Exception as error:
            return {"estado": "error", "respuesta": f"No se completó la consulta ({type(error).__name__}).",
                    "pendientes": [], "herramientas": [], "fuentes": []}

    def preguntar(self, texto, hilo, analista, fecha=None):
        texto = validar_texto(texto)
        analista = validar_texto(analista, 60)
        with self.registro.bloqueo(hilo):
            config = self.configuracion(hilo, analista, fecha)
            pendientes = self._pendientes(self.agente.get_state(config), hilo)
            if pendientes:
                return self._resultado(config, pendientes)
            return self._invocar({"messages": [{"role": "user", "content": texto}]}, config)

    def decidir(self, hilo, analista, interrupcion, decision):
        with self.registro.bloqueo(hilo):
            config = self.configuracion(hilo, analista)
            snapshot = self.agente.get_state(config)
            fecha = (snapshot.config or {}).get("configurable", {}).get("fecha")
            if fecha:
                config["configurable"]["fecha"] = fecha
            self._pendientes(snapshot, hilo)
            decision = self.registro.decidir(hilo, interrupcion, decision)
            if interrupcion not in {p.id for p in snapshot.interrupts}:
                if snapshot.next:
                    return self._invocar(None, config)
                return self._resultado(config)
            return self._invocar(Command(resume={interrupcion: {"type": decision}}), config)

    def close(self):
        for conexion in self.conexiones:
            conexion.close()
        if self.propietario_indice:
            self.indice.close()

    def consultar(self, hilo, analista):
        with self.registro.bloqueo(hilo):
            self.registro.comprobar_hilo(hilo, analista, self.version)
            config = self.configuracion(hilo, analista)
            snapshot = self.agente.get_state(config)
            historial = []
            for mensaje in snapshot.values.get("messages", []):
                if mensaje.type == "human":
                    historial.append({"rol": "user", "texto": mensaje.text})
                elif mensaje.type == "ai" and not mensaje.tool_calls and mensaje.text:
                    historial.append({"rol": "assistant", "texto": mensaje.text})
            return {**self._resultado(config), "historial": historial}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

