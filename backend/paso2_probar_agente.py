"""Paso 2: conversar con el asistente local y revisar avisos.

Qué demuestra: RAG, herramientas y memoria con aprobación humana persistente.
Concepto del sílabo: agente preparado para su posterior exposición como servicio.
Cómo se ejecuta:
    uv run paso2_probar_agente.py
"""

import os

from asistente.configuracion import BACKEND
from asistente.local import SesionLocal


def main():
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    analista = input("Perfil ficticio del analista: ").strip().lower()
    hilo = input("Nombre de conversación (por ejemplo revision-diciembre): ").strip()
    with SesionLocal() as sesion:
        print("Escribe salir para terminar. Los avisos son simulados.")
        while True:
            pedido = input("Tú: ").strip()
            if pedido.lower() == "salir":
                break
            if not pedido:
                continue
            try:
                resultado = sesion.preguntar(pedido, hilo, analista)
                while resultado["estado"] == "pendiente_aprobacion":
                    accion = resultado["pendientes"][0]
                    print("Aviso pendiente:")
                    for clave, valor in accion["argumentos"].items():
                        print(f"  {clave}: {valor}")
                    decision = input("¿Apruebas este aviso? (s/n): ").strip().lower()
                    if decision not in ("s", "n"):
                        print("Decisión no válida. La acción sigue pendiente.")
                        continue
                    resultado = sesion.decidir(hilo, analista, accion["id"], "approve" if decision == "s" else "reject")
                print("Herramientas:", ", ".join(resultado["herramientas"]) or "ninguna")
                print("Asistente:", resultado["respuesta"])
                for accion in resultado.get("acciones", []):
                    print(f"Estado verificado del aviso simulado: {accion['estado']} ({accion['id']}).")
            except ValueError as error:
                print(str(error))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nConversación cerrada; las acciones no decididas siguen pendientes.")
    except Exception as error:
        print(f"No se pudo abrir el asistente ({type(error).__name__}). Revisa el paso 0 y el índice.")
        raise SystemExit(1)

