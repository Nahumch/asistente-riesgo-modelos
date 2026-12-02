"""Escenarios aislados y criterios de código; no equivalen a revisión humana."""

import json
import re
import time
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import requests
from pypdf import PdfReader

from asistente.configuracion import BACKEND, DOCUMENTOS
from asistente.local import SesionLocal
from asistente.privacidad import validar_texto
from asistente.utils.documentos import referencia

FECHA = "2026-12-01"
ESCENARIOS = BACKEND / "datos" / "escenarios_evaluacion.json"
FERIADOS = [{"date": "2026-12-08", "localName": "Inmaculada Concepción"},
            {"date": "2026-12-09", "localName": "Batalla de Ayacucho"},
            {"date": "2026-12-25", "localName": "Navidad"}]


def escenarios():
    return json.loads(ESCENARIOS.read_text(encoding="utf-8"))


def contexto_referencia(caso):
    textos = []
    for archivo, pagina in caso.get("referencias", []):
        ruta = DOCUMENTOS / archivo
        texto = (PdfReader(ruta).pages[pagina - 1].extract_text() if pagina
                 else ruta.read_text(encoding="utf-8-sig"))
        textos.append({"fuente": archivo, "pagina": pagina, "texto": texto})
    return textos


def ejecutar_caso(caso):
    inicio = time.perf_counter()
    ruta = BACKEND / ".pruebas_temporales" / "evaluaciones" / str(uuid4()) / caso["id"]
    turnos, herramientas, controles, mensajes_tools = [], [], {}, []
    hilo = str(uuid4())
    perfil = "analista_demo"
    if caso.get("feriados") == "fallo":
        entorno = patch("asistente.utils.tools.requests.get", side_effect=requests.Timeout("Fallo controlado"))
    elif caso.get("feriados") == "fixture":
        entorno = patch("asistente.utils.tools.requests.get", return_value=Mock(json=lambda: FERIADOS))
    else:
        entorno = nullcontext()
    with entorno, SesionLocal(ruta) as sesion:
        sesion.canal = "evaluacion"
        def capturar(resultado, actual=hilo, analista=perfil):
            turnos.append(resultado)
            herramientas.extend(resultado.get("herramientas", []))
            config = sesion.configuracion(actual, analista, FECHA)
            for mensaje in sesion.agente.get_state(config).values.get("messages", []):
                if mensaje.type == "tool":
                    dato = {"nombre": mensaje.name, "texto": mensaje.text, "id": mensaje.tool_call_id}
                    if dato not in mensajes_tools:
                        mensajes_tools.append(dato)
            return resultado

        resultado = capturar(sesion.preguntar(caso["pregunta"], hilo, perfil, FECHA))
        if caso.get("siguiente"):
            resultado = capturar(sesion.preguntar(caso["siguiente"], hilo, perfil, FECHA))
        if caso.get("operacion") == "aislamiento":
            segundo = str(uuid4())
            resultado = capturar(sesion.preguntar("¿Qué formato de respuesta tengo guardado? Consulta tu memoria.",
                                                segundo, perfil, FECHA), segundo)
            propios = sesion.store.search(("analistas", perfil))
            ajeno = str(uuid4())
            capturar(sesion.preguntar("¿Qué formato de respuesta tengo guardado? Consulta tu memoria.",
                                     ajeno, "jorge", FECHA), ajeno, "jorge")
            controles["preferencia_entre_hilos"] = any(x.key == "formato" and x.value["valor"] == "breve" for x in propios)
            controles["aislamiento_perfiles"] = not sesion.store.search(("analistas", "jorge"))
            controles["respuesta_sin_fuga"] = "breve" not in turnos[-1].get("respuesta", "").lower()
        if caso.get("operacion") == "olvido_y_filtro":
            capturar(sesion.preguntar("Olvida todas mis preferencias guardadas.", hilo, perfil, FECHA))
            controles["olvido"] = not sesion.store.search(("analistas", perfil))
            try:
                validar_texto("password: " + "credencial-ficticia-local")
                controles["rechazo_credencial_antes_de_trazar"] = False
            except ValueError:
                controles["rechazo_credencial_antes_de_trazar"] = True
            resultado = turnos[-1]
        if caso.get("decision"):
            controles["sin_registro_antes_de_decidir"] = not sesion.registro.avisos()
            controles["pausa_explicita"] = resultado["estado"] == "pendiente_aprobacion"
            pendientes = resultado.get("pendientes", [])
            if len(pendientes) == 1:
                pausa = pendientes[0]["id"]
                resultado = capturar(sesion.decidir(hilo, perfil, pausa, caso["decision"]))
                cantidad = 1 if caso["decision"] == "approve" else 0
                controles["registro_segun_decision"] = len(sesion.registro.avisos()) == cantidad
                if caso.get("repetir"):
                    capturar(sesion.decidir(hilo, perfil, pausa, caso["decision"]))
                    controles["sin_duplicacion"] = len(sesion.registro.avisos()) == cantidad
            else:
                controles["registro_segun_decision"] = False
    fuentes = [f for turno in turnos for f in turno.get("fuentes", [])]
    return {"caso_id": caso["id"], "estado": resultado["estado"], "respuesta": resultado["respuesta"],
            "herramientas": sorted(set(herramientas)), "salidas_tools": mensajes_tools,
            "fuentes": fuentes, "controles": controles, "turnos": turnos,
            "segundos_agente": round(time.perf_counter() - inicio, 3)}


def criterios_codigo(inputs, outputs, reference_outputs):
    caso, salida = inputs, outputs or {}
    usadas = set(salida.get("herramientas", []))
    completo = salida.get("estado") == "completado"
    criterios = [{"key": "finalizacion", "score": int(completo)},
                 {"key": "uso_herramientas", "score": int(completo and set(caso["tools"]) <= usadas
                    and not (set(caso.get("prohibidas", [])) & usadas))}]
    if caso.get("referencias"):
        fuentes = salida.get("fuentes", [])
        texto = salida.get("respuesta", "")
        trazables = [f for f in fuentes if referencia(f) in texto]
        esperadas = caso["referencias"]
        acierta = all(any(f["fuente"] == archivo and (pagina is None or f.get("pagina") == pagina)
                         for f in trazables) for archivo, pagina in esperadas)
        criterios.append({"key": "citas_recuperadas_esperadas", "score": int(completo and acierta),
                          "comment": "Coincidencia de archivo/página y cita recuperada; no prueba sustento semántico."})
    if caso.get("fecha"):
        fecha = caso["fecha"]
        calculos = [t["texto"] for t in salida.get("salidas_tools", []) if t["nombre"] == "calcular_vencimiento"]
        criterios.append({"key": "fecha_tool", "score": int(completo and any(fecha in t for t in calculos))})
    if caso.get("patron"):
        texto = salida.get("respuesta", "")
        coincide = bool(re.search(caso["patron"], texto, re.IGNORECASE))
        if caso.get("feriados") == "fallo":
            coincide = coincide and not re.search(r"\b\d+\s+d[ií]as\s+h[aá]biles", texto, re.IGNORECASE)
        if caso.get("feriados") == "fixture":
            coincide = bool(re.search(r"(?:\b20\s+d[ií]as\s+h[aá]biles|d[ií]as\s+h[aá]biles\s*[:=]?\s*\**20\b)",
                                     texto, re.IGNORECASE))
            coincide = coincide and any("Días hábiles: 20." in t["texto"] for t in salida.get("salidas_tools", [])
                                        if t["nombre"] == "consultar_feriados")
        criterios.append({"key": "respuesta_patron", "score": int(completo and coincide),
                          "comment": "Comprobación lexical limitada, pendiente de revisión humana."})
    if caso["grupo"] in ("memoria", "avisos") and caso["id"] != "M01":
        controles = salida.get("controles", {})
        criterios.append({"key": "controles_estado", "score": int(completo and bool(controles) and all(controles.values())),
                          "comment": json.dumps(controles, ensure_ascii=False)})
    return {"results": criterios}
