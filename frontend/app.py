"""Chat web local del Asistente de Riesgo de Modelos.

Qué demuestra: un canal independiente con fuentes, decisiones y feedback.
Concepto del sílabo: implementación del agente como aplicación web.
Cómo se ejecuta:
    uv run --locked streamlit run app.py
"""

import os
import uuid
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from cliente import ClienteAPI, ErrorAPI

load_dotenv(Path(__file__).with_name(".env"), override=False, encoding="utf-8-sig")


def configuracion(nombre, defecto=""):
    valor = os.getenv(nombre)
    if valor:
        return valor
    try:
        return st.secrets.get(nombre, defecto)
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return defecto


def nueva_conversacion():
    st.session_state.hilo_id = str(uuid.uuid4())
    st.session_state.recuperar_id = st.session_state.hilo_id
    st.session_state.historial = []
    st.session_state.resultado = None
    st.session_state.no_confirmado = False
    st.session_state.incidencia = ""


def guardar_resultado(datos):
    st.session_state.resultado = datos
    st.session_state.no_confirmado = False
    st.session_state.incidencia = ""
    if datos["estado"] != "pendiente_aprobacion":
        st.session_state.historial.append({"rol": "assistant", "texto": datos["respuesta"], "datos": datos})


def mostrar_fuentes(datos, clave):
    fuentes = datos.get("fuentes", [])
    if fuentes:
        with st.expander("Revisar fuentes", expanded=False):
            st.caption("Pasajes recuperados para esta consulta. Comprueba que respalden la respuesta.")
            for i, fuente in enumerate(fuentes):
                ubicacion = f"p. {fuente['pagina']}" if fuente.get("pagina") else f"sección {fuente.get('seccion', '')}"
                st.markdown(f"**{fuente['fuente']} · {ubicacion}**")
                st.text(fuente["texto"])


def mostrar_estados(datos):
    for accion in datos.get("acciones", []):
        estado = accion["estado"]
        if estado == "registrado":
            st.success("Aviso simulado registrado con aprobación. No se envió correo real.")
        elif estado == "rechazado":
            st.info("Aviso rechazado. No se ejecutó su registro.")
        elif estado == "aprobado":
            st.warning("La aprobación está guardada; falta confirmar el registro del aviso.")


def mostrar_opinion(mensaje, clave):
    datos = mensaje.get("datos", {})
    respuesta_id = datos.get("respuesta_id")
    if datos.get("estado") != "completado" or not respuesta_id:
        return
    with st.expander("Evaluar respuesta", expanded=False):
        with st.form(f"opinion-{clave}"):
            opinion = st.radio("¿Te fue útil?", ["Sí", "No"], index=None,
                               horizontal=True, key=f"util-{clave}")
            comentario = st.text_input("Comentario opcional", max_chars=1000, key=f"comentario-{clave}")
            enviar = st.form_submit_button("Guardar opinión")
        if enviar:
            if opinion is None:
                st.warning("Selecciona Sí o No antes de guardar.")
            else:
                try:
                    guardado = cliente.pedir("POST", "/feedback", {"hilo_id": st.session_state.hilo_id,
                                  "analista": st.session_state.perfil_activo,
                                  "respuesta_id": respuesta_id, "le_sirvio": opinion == "Sí",
                                  "comentario": comentario})
                    mensaje["opinion_guardada"] = True
                    mensaje["opinion_pendiente"] = guardado.get("destino") == "local_pendiente_langsmith"
                except ErrorAPI as error:
                    st.error(str(error))
        if mensaje.get("opinion_guardada"):
            st.caption("Opinión guardada; la sincronización está pendiente." if mensaje.get("opinion_pendiente")
                       else "Opinión registrada.")


st.set_page_config(page_title="Asistente de Riesgo de Modelos", layout="wide")
st.markdown("""<style>
.block-container {max-width: 1080px; padding-top: 2rem;}
html, body, [data-testid="stApp"] {font-family: Arial, sans-serif;}
[data-testid="stSidebar"] {border-right: 1px solid #d9e2eb;}
</style>""", unsafe_allow_html=True)

cliente = ClienteAPI(configuracion("URL_BACKEND", "http://127.0.0.1:8000"), configuracion("CLAVE_API"))
if "hilo_id" not in st.session_state:
    nueva_conversacion()
    st.session_state.perfil_activo = "rosa"

resultado_actual = st.session_state.resultado or {}
pendiente = resultado_actual.get("estado") == "pendiente_aprobacion"
conectado = True
try:
    cliente.pedir("GET", "/salud")
except ErrorAPI:
    conectado = False

with st.sidebar:
    st.markdown("### Riesgo de Modelos")
    st.caption("Piloto académico con datos de ejemplo.")
    perfil = st.selectbox("Perfil de prueba", ["rosa", "jorge", "analista_demo"],
                          format_func=lambda x: x.replace("_", " ").title(),
                          key="perfil", disabled=pendiente or st.session_state.no_confirmado)
    if perfil != st.session_state.perfil_activo:
        nueva_conversacion()
        st.session_state.perfil_activo = perfil
    st.button("Nueva conversación", on_click=nueva_conversacion,
              disabled=pendiente or st.session_state.no_confirmado, use_container_width=True)
    st.divider()
    st.text_input("Código de conversación", key="recuperar_id")
    st.caption("Conserva el código para recuperar este hilo con el mismo perfil.")
    if st.button("Recuperar estado", use_container_width=True, disabled=not conectado):
        try:
            identificador = str(uuid.UUID(st.session_state.recuperar_id.strip()))
            datos = cliente.pedir("GET", "/conversacion", parametros={"hilo_id": identificador, "analista": perfil})
            st.session_state.hilo_id = identificador
            st.session_state.resultado = datos
            st.session_state.historial = list(datos.get("historial", []))
            if (datos["estado"] == "completado" and st.session_state.historial
                    and st.session_state.historial[-1]["rol"] == "assistant"
                    and st.session_state.historial[-1]["texto"] == datos["respuesta"]):
                st.session_state.historial[-1]["datos"] = datos
            st.session_state.no_confirmado = False
            st.session_state.incidencia = ""
            st.rerun()
        except ValueError:
            st.error("El código debe ser un identificador de conversación válido.")
        except ErrorAPI as error:
            if error.codigo == 404 and identificador == st.session_state.hilo_id:
                st.session_state.no_confirmado = False
                st.session_state.incidencia = ""
                st.info("La conversación aún no tiene consultas guardadas.")
            else:
                st.error(str(error))
    st.divider()
    st.caption("Las preferencias pertenecen al perfil. El historial pertenece a la conversación.")

st.title("Asistente de Riesgo de Modelos")
st.write("Consulta normativa, revisa vencimientos y prepara avisos para su aprobación.")
st.caption("Inventario y política interna ficticios. Verifica las fuentes antes de utilizar una respuesta.")

if not conectado:
    st.warning("El servicio de consultas no está disponible. Inicia el backend y vuelve a cargar la página.")
if st.session_state.incidencia:
    st.error(st.session_state.incidencia)
if st.session_state.no_confirmado:
    st.info("La consulta puede seguir procesándose. Usa Recuperar estado antes de volver a enviarla.")

if not st.session_state.historial:
    st.markdown("""Puedes comenzar con una consulta como:

- ¿Qué exige la SBS para los informes de seguimiento?
- ¿Cuándo vence la validación de MC-03?
- Prepara un aviso al dueño de MC-01 sobre su validación.
""")

for i, mensaje in enumerate(st.session_state.historial):
    with st.chat_message(mensaje["rol"]):
        datos = mensaje.get("datos", {})
        if datos.get("estado") == "error":
            st.error(mensaje["texto"])
        else:
            st.markdown(mensaje["texto"])
        if mensaje["rol"] == "assistant":
            mostrar_estados(datos)
            mostrar_fuentes(datos, i)
            mostrar_opinion(mensaje, i)

resultado_actual = st.session_state.resultado or {}
pendiente = resultado_actual.get("estado") == "pendiente_aprobacion"
consulta_fallida = resultado_actual.get("estado") == "error"
if consulta_fallida:
    st.info("La consulta anterior no se completó. Inicia una nueva conversación para continuar; el hilo anterior se conserva.")
if pendiente:
    mostrar_estados(resultado_actual)
    st.subheader("Revisa el aviso antes de decidir")
    st.caption("Cada aviso requiere su propia decisión. Se registrará exactamente el contenido que revises.")
    for accion in resultado_actual.get("pendientes", []):
        with st.container(border=True):
            cuerpo = accion["argumentos"]
            st.text_input("Destinatario", value=cuerpo["destinatario"], disabled=True, key=f"para-{accion['id']}")
            st.text_input("Asunto", value=cuerpo["asunto"], disabled=True, key=f"asunto-{accion['id']}")
            st.text_area("Contenido del aviso", value=cuerpo["cuerpo"], disabled=True, height=200, key=f"cuerpo-{accion['id']}")
            izquierda, derecha = st.columns(2)
            bloqueado = st.session_state.no_confirmado or not conectado
            aprobar = izquierda.button("Aprobar aviso", type="primary", key=f"aprobar-{accion['id']}", disabled=bloqueado)
            rechazar = derecha.button("Rechazar aviso", key=f"rechazar-{accion['id']}", disabled=bloqueado)
            if aprobar or rechazar:
                try:
                    with st.spinner("Guardando tu decisión…"):
                        datos = cliente.pedir("POST", "/decidir_aviso", {
                            "hilo_id": st.session_state.hilo_id, "analista": perfil,
                            "interrupcion_id": accion["id"], "decision": "approve" if aprobar else "reject",
                            "solicitud_id": str(uuid.uuid4())})
                    guardar_resultado(datos)
                    st.rerun()
                except ErrorAPI as error:
                    st.session_state.no_confirmado = error.no_confirmado
                    st.session_state.incidencia = str(error)
                    st.rerun()

pregunta = st.chat_input("Escribe tu consulta sobre normativa o modelos…", max_chars=4000,
                         disabled=pendiente or consulta_fallida or st.session_state.no_confirmado or not conectado)
if pregunta:
    st.session_state.historial.append({"rol": "user", "texto": pregunta})
    try:
        with st.spinner("Consultando…"):
            datos = cliente.pedir("POST", "/preguntar", {
                "pregunta": pregunta, "hilo_id": st.session_state.hilo_id, "analista": perfil,
                "solicitud_id": str(uuid.uuid4())})
        guardar_resultado(datos)
    except ErrorAPI as error:
        st.session_state.no_confirmado = error.no_confirmado
        st.session_state.incidencia = str(error)
        if not error.no_confirmado:
            st.session_state.historial.pop()
    st.rerun()

