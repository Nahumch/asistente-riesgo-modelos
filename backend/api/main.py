"""API local con aprobación persistente, trazas y feedback.

Qué demuestra: separar el agente y el canal web, con solicitudes idempotentes.
Concepto del sílabo: implementación de un agente como servicio.
Cómo se ejecuta:
    uv run --locked fastapi dev api/main.py
"""

import hmac
import logging
import os
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

from api.esquemas import Decision, Opinion, Perfil, Pregunta, Respuesta
from asistente.configuracion import MODELO
from asistente.local import SesionLocal
from asistente.privacidad import validar_texto
from asistente.observabilidad import habilitada, publicar_opinion


def crear_app(fabrica=SesionLocal, clave=None, entorno=None):
    clave = os.getenv("CLAVE_API", "") if clave is None else clave
    entorno = entorno or os.getenv("LANGSMITH_AGENT_ENVIRONMENT", "local")
    encabezado = APIKeyHeader(name="X-API-Key", auto_error=False)

    @asynccontextmanager
    async def lifespan(app):
        app.state.sesion = None
        app.state.incidencia = None
        try:
            if entorno == "production" and not clave:
                app.state.incidencia = "Falta la clave de acceso al servicio."
                logging.getLogger(__name__).error("Arranque cerrado: falta CLAVE_API.")
            else:
                try:
                    app.state.sesion = fabrica()
                    app.state.sesion.canal = "web"
                except Exception as error:
                    app.state.incidencia = f"Recursos locales no preparados ({type(error).__name__})."
                    origen = " > ".join(f"{Path(m.filename).name}:{m.lineno}:{m.name}"
                                        for m in traceback.extract_tb(error.__traceback__)[-4:])
                    logging.getLogger(__name__).error("Arranque cerrado (%s); origen=%s",
                                                      type(error).__name__, origen)
            yield
        finally:
            if app.state.sesion is not None:
                app.state.sesion.close()

    app = FastAPI(title="Asistente de Riesgo de Modelos", version="0.5.0", lifespan=lifespan,
                  description="Piloto con datos ficticios. Los avisos son registros simulados.")

    @app.exception_handler(RequestValidationError)
    async def validacion_sin_entrada(request, error):
        return JSONResponse(status_code=422, content={"detail": "Revisa el formato y los campos del pedido."})

    def autorizar(valor=Depends(encabezado)):
        if entorno == "production" and not clave:
            raise HTTPException(503, "El servicio no tiene acceso configurado.")
        if clave and not hmac.compare_digest((valor or "").encode(), clave.encode()):
            raise HTTPException(401, "La clave de acceso no es válida.")

    def sesion():
        actual = app.state.sesion
        if actual is None:
            raise HTTPException(503, app.state.incidencia or "Servicio no preparado.")
        return actual

    def resultado_web(resultado, hilo, respuesta_id=None):
        fuentes = {}
        for fuente in resultado.get("fuentes", []):
            llave = (fuente["fuente"], fuente.get("pagina"), fuente.get("seccion"), fuente["texto"])
            fuentes[llave] = fuente
        datos = {**resultado, "fuentes": list(fuentes.values()), "hilo_id": str(hilo),
                 "respuesta_id": str(respuesta_id) if respuesta_id else None,
                 "run_id": resultado.get("run_id")}
        return Respuesta.model_validate(datos).model_dump(mode="json")

    def ejecutar(pedido, funcion):
        actual = sesion()
        hilo, identificador = str(pedido.hilo_id), str(pedido.solicitud_id)
        try:
            with actual.registro.bloqueo(hilo):
                actual.registro.vincular(hilo, pedido.analista, actual.version)
                anterior = actual.registro.iniciar_solicitud(identificador, hilo, pedido.model_dump(mode="json"))
                if anterior is not None:
                    return anterior
                resultado = funcion(actual)
                salida = resultado_web(resultado, hilo, identificador)
                actual.registro.finalizar_solicitud(identificador, salida)
                return salida
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        except Exception:
            raise HTTPException(503, "No se completó el pedido; recupera el estado antes de reenviarlo.") from None

    @app.get("/salud")
    def salud():
        preparado = app.state.sesion is not None
        return JSONResponse(status_code=200 if preparado else 503,
                            content={"estado": "ok" if preparado else "no_preparado", "modelo": MODELO,
                                     "version": os.getenv("VERSION_AGENTE", "v1"),
                                     "ambiente": entorno, "revision": os.getenv("RENDER_GIT_COMMIT", "local"),
                                     "detalle": app.state.incidencia,
                                     "observabilidad": "langsmith" if habilitada() else "desactivada"})

    @app.post("/preguntar", response_model=Respuesta, dependencies=[Depends(autorizar)])
    def preguntar(pedido: Pregunta):
        try:
            validar_texto(pedido.pregunta)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        return ejecutar(pedido, lambda actual: actual.preguntar(pedido.pregunta, str(pedido.hilo_id), pedido.analista))

    @app.post("/decidir_aviso", response_model=Respuesta, dependencies=[Depends(autorizar)])
    def decidir(pedido: Decision):
        return ejecutar(pedido, lambda actual: actual.decidir(str(pedido.hilo_id), pedido.analista,
                                                              pedido.interrupcion_id, pedido.decision))

    @app.get("/conversacion", response_model=Respuesta, dependencies=[Depends(autorizar)])
    def conversacion(hilo_id: UUID, analista: Perfil = Query()):
        try:
            actual = sesion()
            resultado = actual.consultar(str(hilo_id), analista)
            ultima = actual.registro.ultima_respuesta(str(hilo_id))
            identificador = (ultima.get("respuesta_id") if ultima and ultima["estado"] == resultado["estado"]
                             and ultima["respuesta"] == resultado["respuesta"] else None)
            if identificador:
                resultado["run_id"] = ultima.get("run_id")
            return resultado_web(resultado, hilo_id, identificador)
        except KeyError:
            raise HTTPException(404, "La conversación no existe.") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @app.post("/feedback", dependencies=[Depends(autorizar)])
    def feedback(pedido: Opinion):
        try:
            comentario = validar_texto(pedido.comentario, 1000) if pedido.comentario.strip() else ""
            actual = sesion()
            actual.registro.comprobar_hilo(str(pedido.hilo_id), pedido.analista, actual.version)
            actual.registro.guardar_opinion(str(pedido.respuesta_id), str(pedido.hilo_id), pedido.le_sirvio, comentario)
            destino = publicar_opinion(actual.registro, str(pedido.respuesta_id), str(pedido.hilo_id),
                                        pedido.le_sirvio, comentario)
            return {"guardado": True, "destino": destino}
        except (ValueError, KeyError) as error:
            raise HTTPException(400, str(error)) from None

    return app


app = crear_app()
