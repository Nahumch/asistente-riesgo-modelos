"""Qué demuestra: verificar el backend publicado y guardar sus ejecuciones.
Concepto del sílabo: validación operativa del servicio y evidencia de producción.
Cómo se ejecuta: uv run --locked paso8_verificar_despliegue.py --url https://SERVICIO.onrender.com --remoto
"""

import argparse
import json
import os
import time
from datetime import datetime
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

import requests

from asistente.configuracion import BACKEND


def validar_url(valor):
    url = urlsplit(valor)
    if (url.scheme != "https" or not (url.hostname or "").endswith(".onrender.com") or url.username or url.password
            or url.query or url.fragment or url.path not in ("", "/") or url.port not in (None, 443)):
        raise ValueError("Usa únicamente la URL HTTPS del servicio onrender.com, sin credenciales ni parámetros.")
    return valor.rstrip("/")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--remoto", action="store_true")
    args = parser.parse_args()
    if not args.remoto:
        parser.error("Añade --remoto: se enviarán tres consultas ficticias y una decisión programada sin correo real.")
    url = validar_url(args.url)
    clave = os.getenv("CLAVE_API", "")
    if not clave:
        raise ValueError("Configura CLAVE_API de forma privada antes de verificar.")
    carpeta = BACKEND / "datos" / "despliegue"
    carpeta.mkdir(exist_ok=True)
    ruta = carpeta / f"recorrido_{datetime.now(ZoneInfo('America/Lima')).strftime('%Y%m%d_%H%M%S')}.json"
    evidencia = {"url": url, "fecha_lima": datetime.now(ZoneInfo("America/Lima")).isoformat(),
                 "decisiones": "Programadas para avisos ficticios; sin correo real.", "pedidos": []}

    def guardar():
        ruta.write_text(json.dumps(evidencia, ensure_ascii=False, indent=2), encoding="utf-8")

    def pedir(endpoint, datos):
        registro = {"ruta": endpoint, "pedido": datos}
        evidencia["pedidos"].append(registro)
        guardar()
        inicio = time.perf_counter()
        try:
            respuesta = requests.post(url + endpoint, json=datos, headers={"X-API-Key": clave},
                                      timeout=180, allow_redirects=False)
            registro.update({"http": respuesta.status_code, "segundos_web": time.perf_counter() - inicio})
            respuesta.raise_for_status()
            if respuesta.is_redirect:
                raise ValueError("El backend devolvió una redirección inesperada.")
            registro["respuesta"] = respuesta.json()
            return registro["respuesta"]
        except Exception as error:
            registro["error"] = type(error).__name__
            raise
        finally:
            guardar()

    inicio = time.perf_counter()
    salud = requests.get(url + "/salud", timeout=120, allow_redirects=False)
    evidencia["salud"] = {"http": salud.status_code, "segundos_web": time.perf_counter() - inicio}
    salud.raise_for_status()
    datos_salud = salud.json()
    evidencia["salud"]["respuesta"] = datos_salud
    guardar()
    if datos_salud.get("ambiente") != "production" or datos_salud.get("observabilidad") != "langsmith":
        raise ValueError("El servicio no identifica ambiente production con trazado habilitado.")
    entradas = ["¿Cuál es la frecuencia mínima del seguimiento de modelos según SBS?",
                "Consulta MC-01 y calcula el vencimiento de su validación.",
                "Consulta MC-01, calcula su validación y prepara un aviso simulado a su dueño usando enviar_aviso. Activa la pausa para que yo lo revise antes de decidir."]
    fallos = []
    for numero, pregunta in enumerate(entradas, 1):
        hilo = str(uuid4())
        resultado = pedir("/preguntar", {"hilo_id": hilo, "analista": "analista_demo",
                                        "solicitud_id": str(uuid4()), "pregunta": pregunta})
        print(numero, resultado["estado"], "traza", resultado.get("run_id"), flush=True)
        if numero == 1 and resultado.get("estado") == "completado":
            pedir("/feedback", {"hilo_id": hilo, "analista": "analista_demo", "respuesta_id": resultado["respuesta_id"],
                                "le_sirvio": bool(resultado.get("fuentes")),
                                "comentario": "Feedback de comprobación programada; no es una evaluación humana."})
        if numero < 3 and (resultado.get("estado") != "completado" or not resultado.get("run_id")):
            fallos.append(f"Consulta {numero} sin finalización o referencia de traza.")
        if numero == 3:
            pausas = resultado.get("pendientes", [])
            if resultado.get("estado") != "pendiente_aprobacion" or len(pausas) != 1:
                fallos.append("El aviso no produjo una pausa individual revisable.")
            else:
                final = pedir("/decidir_aviso", {"hilo_id": hilo, "analista": "analista_demo",
                              "interrupcion_id": pausas[0]["id"], "decision": "approve", "solicitud_id": str(uuid4())})
                if final.get("estado") != "completado" or not any(a["estado"] == "registrado" for a in final.get("acciones", [])):
                    fallos.append("No se confirmó el registro del aviso aprobado.")
    evidencia["fallos"] = fallos
    evidencia["recorrido_completado"] = not fallos
    guardar()
    print("Evidencia:", ruta.name)
    if fallos:
        raise SystemExit("Recorrido con fallos: " + "; ".join(fallos))


if __name__ == "__main__":
    main()
