"""Recorrido funcional de Streamlit a FastAPI y OpenAI con datos ficticios.

Qué demuestra: chat, fuentes, feedback local y aprobación desde los widgets.
Concepto del sílabo: comprobar la aplicación web antes de desplegarla.
Cómo se ejecuta, con los servicios locales iniciados:
    uv run --locked python -m tests.smoke_web_real --remoto
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from streamlit.testing.v1 import AppTest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--remoto", action="store_true")
    args = parser.parse_args()
    if not args.remoto:
        parser.error("Añade --remoto para las llamadas del backend a OpenAI con datos públicos y ficticios.")
    print("Fecha y hora (Lima):", datetime.now(ZoneInfo("America/Lima")).isoformat(), flush=True)
    print("Entrada: fuentes públicas, modelos ficticios y aprobación de prueba por el programa.", flush=True)
    for url in ("http://127.0.0.1:8000/salud", "http://127.0.0.1:8000/docs", "http://127.0.0.1:8501"):
        respuesta = requests.get(url, timeout=15)
        print("HTTP:", url, respuesta.status_code, flush=True)
        assert respuesta.status_code == 200
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=180)
    app.run()
    assert len(app.exception) == 0
    consulta = "¿Con qué frecuencia mínima se deben elaborar los informes de seguimiento según la SBS?"
    print("CONSULTA:", consulta, flush=True)
    app.chat_input[0].set_value(consulta).run(timeout=180)
    assert len(app.exception) == 0
    resultado = app.session_state["resultado"]
    print("RESULTADO:", resultado["estado"], resultado["respuesta"], flush=True)
    assert resultado["estado"] == "completado"
    assert resultado["fuentes"]
    assert any(e.label == "Revisar fuentes" for e in app.expander)
    app.radio[0].set_value("Sí")
    next(b for b in app.button if b.label == "Guardar opinión").click().run(timeout=180)
    assert len(app.exception) == 0
    assert app.session_state["historial"][-1].get("opinion_guardada")
    print("FEEDBACK: guardado localmente desde el formulario.", flush=True)
    consulta = "Prepara un aviso al dueño de MC-01 sobre el vencimiento de su validación. Revisa el inventario y calcula la fecha."
    print("CONSULTA:", consulta, flush=True)
    app.chat_input[0].set_value(consulta).run(timeout=180)
    assert len(app.exception) == 0
    resultado = app.session_state["resultado"]
    assert resultado["estado"] == "pendiente_aprobacion", resultado["respuesta"]
    assert app.chat_input[0].disabled
    print("AVISO PARA REVISAR:", resultado["pendientes"][0]["argumentos"], flush=True)
    print("DECISIÓN: aprobación de prueba desde el botón; no es una autorización laboral real.", flush=True)
    next(b for b in app.button if b.label == "Aprobar aviso").click().run(timeout=180)
    assert len(app.exception) == 0
    resultado = app.session_state["resultado"]
    assert resultado["estado"] == "completado", resultado["respuesta"]
    assert any(a["estado"] == "registrado" for a in resultado["acciones"])
    assert any("Aviso simulado registrado" in e.value for e in app.success)
    print("ESTADO VERIFICADO: registrado con aprobación; sin correo real.", flush=True)
    print("Comprobación funcional completada con AppTest. No es una revisión visual en navegador.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("No se completó la comprobación:", type(error).__name__, flush=True)
        sys.exit(1)
