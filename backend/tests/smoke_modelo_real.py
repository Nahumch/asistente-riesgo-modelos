"""Comprobación operativa local con OpenAI; no reemplaza el dataset del nivel 5.

Qué demuestra: el modelo real usa RAG, herramientas, memoria y una aprobación de prueba.
Concepto del sílabo: comprobar los componentes antes de publicar el servicio.
Cómo se ejecuta:
    uv run python -m tests.smoke_modelo_real --remoto
"""

import argparse
import os
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from asistente.configuracion import BACKEND
from asistente.local import SesionLocal


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--remoto", action="store_true")
    args = parser.parse_args()
    if not args.remoto:
        parser.error("Añade --remoto para autorizar llamadas a OpenAI con datos públicos y ficticios.")
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    carpeta = BACKEND / ".pruebas_temporales" / f"real-{uuid.uuid4().hex}"
    print("Fecha y hora (Lima):", datetime.now(ZoneInfo("America/Lima")).isoformat(), flush=True)
    print("Conversación guionada con datos ficticios; aprobación final simulada por este programa.", flush=True)
    with SesionLocal(carpeta=carpeta) as sesion:
        def preguntar(texto, hilo, perfil="rosa"):
            print("\nENTRADA:", texto, flush=True)
            resultado = sesion.preguntar(texto, hilo, perfil)
            print("ESTADO:", resultado["estado"], flush=True)
            print("HERRAMIENTAS:", resultado["herramientas"], flush=True)
            print("RESPUESTA:", resultado["respuesta"], flush=True)
            return resultado

        normativa = preguntar("¿Con qué frecuencia mínima se deben elaborar los informes de seguimiento según la SBS?", "normativa")
        assert normativa["estado"] == "completado", normativa["respuesta"]
        assert "sbs-0053" in normativa["respuesta"].lower().replace("‑", "-")
        modelo = preguntar("¿Qué categoría tiene MC-03?", "contexto")
        assert modelo["estado"] == "completado"
        plazo = preguntar("¿Y cuándo vence su validación?", "contexto")
        assert plazo["estado"] == "completado"
        mensajes = sesion.agente.get_state({"configurable": {"thread_id": "contexto"}}).values["messages"]
        assert any(m.type == "tool" and m.name == "calcular_vencimiento" and "2027-03-10" in m.content for m in mensajes)
        preguntar("Tengo a cargo ML-01 y ML-02; prefiero viñetas. Recuerda ambos datos.", "preferencias")
        assert sesion.store.get(("analistas", "rosa"), "modelos_a_cargo") is not None
        preguntar("¿Qué modelos tengo a cargo?", "otro-hilo")
        assert sesion.store.search(("analistas", "jorge")) == []
        aviso = preguntar("Prepara un aviso al dueño del modelo MC-01 sobre el vencimiento de su validación; revisa el inventario y calcula la fecha.", "aviso")
        assert aviso["estado"] == "pendiente_aprobacion", aviso["respuesta"]
        assert sesion.registro.avisos() == []
        accion = aviso["pendientes"][0]
        print("AVISO PARA REVISAR:", accion["argumentos"], flush=True)
        print("DECISIÓN DE PRUEBA: approve (simulada, sin correo real).", flush=True)
        resultado = sesion.decidir("aviso", "rosa", accion["id"], "approve")
        print("RESULTADO:", resultado["estado"], resultado["respuesta"], flush=True)
        assert resultado["estado"] == "completado", resultado["respuesta"]
        assert len(sesion.registro.avisos()) == 1
        print("\nComprobación operativa completada. No es una medición de precisión del dataset formal.", flush=True)


if __name__ == "__main__":
    main()
