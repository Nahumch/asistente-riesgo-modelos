"""Qué demuestra: registrar el agente externo sin desplegarlo.
Concepto del sílabo: observabilidad y separación de ambientes.
Cómo se ejecuta: uv run --locked paso3_configurar_langsmith.py
"""

import json
from dotenv import set_key

from asistente.configuracion import BACKEND
from asistente.observabilidad import AGENTE, cliente


def main():
    servicio = cliente()
    try:
        agente = servicio.agents.retrieve(AGENTE)
    except Exception as error:
        if getattr(error, "status_code", None) != 404:
            raise RuntimeError(f"No se pudo consultar el agente ({type(error).__name__}).") from None
        agente = servicio.agents.create(id=AGENTE, name="Asistente de Riesgo de Modelos", source_type="EXTERNAL")
    for llave, valor in {"LANGSMITH_AGENT_ID": AGENTE, "LANGSMITH_AGENT_ENVIRONMENT": "local",
                         "LANGSMITH_TRACING": "true"}.items():
        set_key(str(BACKEND / ".env"), llave, valor)
    resumen = {"agente": agente.id, "tipo": agente.source_type,
               "ambientes": [{"nombre": a.environment, "proyecto_id": a.tracer_session_id}
                             for a in agente.environments]}
    (BACKEND / "datos" / "langsmith_agente.json").write_text(json.dumps(resumen, indent=2), encoding="utf-8")
    print(json.dumps(resumen, ensure_ascii=False))
    print("Configuración local guardada. No se publicó ningún servicio.")


if __name__ == "__main__":
    main()
