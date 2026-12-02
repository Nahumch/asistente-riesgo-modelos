"""Paso 0: verificar el entorno del asistente.

Qué demuestra: dependencias, datos y conexiones sin mostrar credenciales.
Concepto del sílabo: preparación para desplegar un agente (Módulo 3).
Cómo se ejecuta:
    uv run paso0_verificar_entorno.py
    uv run paso0_verificar_entorno.py --remoto
"""

import argparse
import csv
import importlib
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from asistente.configuracion import (
    DOCUMENTOS, INVENTARIO, MODELO, MODELO_EMBEDDINGS, MODELO_JUEZ, RAZONAMIENTO,
)

# Las comprobaciones de credenciales no envían trazas.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"


def comprobar(nombre, funcion):
    try:
        detalle = funcion()
        print(f"[OK] {nombre}: {detalle}")
        return True
    except Exception as error:
        estado = getattr(error, "status_code", None)
        print(f"[FALTA] {nombre}: {type(error).__name__}" + (f" (HTTP {estado})" if estado else ""))
        return False


def bibliotecas():
    for modulo in ("fastapi", "langchain", "langchain_openai", "langgraph",
                   "langgraph.checkpoint.sqlite", "langgraph.store.sqlite",
                   "langsmith", "pypdf", "requests"):
        importlib.import_module(modulo)
    return "importaciones disponibles"


def datos():
    pdf = list(DOCUMENTOS.glob("*.pdf"))
    md = list(DOCUMENTOS.glob("*.md"))
    with INVENTARIO.open(encoding="utf-8-sig") as archivo:
        filas = list(csv.DictReader(archivo))
    if len(pdf) != 5 or len(md) != 1 or len(filas) != 15:
        raise ValueError("Corpus o inventario incompleto")
    return "5 PDF, 1 política y 15 modelos"


def clave(nombre):
    if not os.getenv(nombre, "").strip():
        raise ValueError("Clave no configurada")
    return "configurada; valor oculto"


def chat():
    from langchain_openai import ChatOpenAI
    from langchain.tools import tool

    @tool
    def comprobar_entorno(texto: str) -> str:
        """Devuelve el texto de prueba.

        Recibe una cadena sin datos privados.
        Se utiliza únicamente para comprobar llamadas a herramientas.
        """
        return texto

    modelo = ChatOpenAI(model=MODELO, use_responses_api=True,
                        reasoning_effort=RAZONAMIENTO, timeout=45, max_retries=0)
    salida = modelo.bind_tools([comprobar_entorno], tool_choice="comprobar_entorno").invoke(
        "Llama comprobar_entorno con texto igual a prueba."
    )
    if not any(t["name"] == "comprobar_entorno" and t["args"].get("texto") == "prueba"
               for t in salida.tool_calls):
        raise ValueError("No devolvió la llamada esperada")
    return f"{MODELO}: llamada a herramienta reconocida"


def vectores():
    from langchain_openai import OpenAIEmbeddings
    vector = OpenAIEmbeddings(model=MODELO_EMBEDDINGS, request_timeout=30,
                              max_retries=0).embed_query("validación de modelos")
    if not vector:
        raise ValueError("Vector vacío")
    return f"{MODELO_EMBEDDINGS}: {len(vector)} dimensiones"


def juez():
    from openai import OpenAI
    OpenAI(timeout=20, max_retries=0).models.retrieve(MODELO_JUEZ)
    return f"{MODELO_JUEZ}: visible en la API; inferencia pendiente del nivel 5"


def langsmith():
    from langsmith import Client
    cliente = Client(timeout_ms=20000)
    list(cliente.list_datasets(limit=1))
    return "lectura de datasets autorizada; escritura pendiente del nivel 5"


def feriados():
    import requests
    anio = datetime.now(ZoneInfo("America/Lima")).year
    respuesta = requests.get(f"https://date.nager.at/api/v3/PublicHolidays/{anio}/PE", timeout=20)
    respuesta.raise_for_status()
    if not isinstance(respuesta.json(), list):
        raise ValueError("Respuesta no válida")
    return f"Perú {anio}: conexión disponible"


def main():
    parser = argparse.ArgumentParser(description="Diagnóstico local y remoto del nivel 2.")
    parser.add_argument("--remoto", action="store_true")
    args = parser.parse_args()
    print("Fecha y hora (Lima):", datetime.now(ZoneInfo("America/Lima")).isoformat())
    resultados = [comprobar("Bibliotecas", bibliotecas), comprobar("Documentos e inventario", datos)]
    claves = {}
    for nombre in ("OPENAI_API_KEY", "LANGSMITH_API_KEY"):
        claves[nombre] = bool(os.getenv(nombre, "").strip())
        if not claves[nombre]:
            print(f"[FALTA] {nombre}: ausente o vacía en la configuración privada")
            resultados.append(False)
        else:
            resultados.append(comprobar(nombre, lambda n=nombre: clave(n)))
    if args.remoto:
        if claves["OPENAI_API_KEY"]:
            for nombre, funcion in (("Chat y tools", chat), ("Embeddings", vectores), ("Modelo juez", juez)):
                resultados.append(comprobar(nombre, funcion))
        else:
            print("[OMITIDO] Chat, embeddings y juez: falta OPENAI_API_KEY")
        if claves["LANGSMITH_API_KEY"]:
            resultados.append(comprobar("LangSmith", langsmith))
        else:
            print("[OMITIDO] LangSmith: falta LANGSMITH_API_KEY")
        resultados.append(comprobar("Feriados", feriados))
    print("Resultado:", "completo" if all(resultados) else "con pendientes")
    return 0 if all(resultados) else 1


if __name__ == "__main__":
    sys.exit(main())

