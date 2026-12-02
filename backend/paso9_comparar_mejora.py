"""Qué demuestra: comparación focal de avisos v1/v2 y tres regresiones.
Concepto del sílabo: optimización basada en fallos con escenarios aislados.
Cómo se ejecuta: uv run --locked paso9_comparar_mejora.py
No reemplaza la línea base de 20 casos ni estima generalización.
"""

import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import langsmith as ls

from asistente.configuracion import BACKEND, MODELO
from asistente.evaluacion import FECHA, ejecutar_caso, criterios_codigo
from asistente.observabilidad import cliente, filtrar


def main():
    os.environ["VERSION_AGENTE"] = "v2"
    os.environ["LANGSMITH_AGENT_ENVIRONMENT"] = "local"
    servicio = cliente()
    ids = {"A01", "A02", "A03", "N01", "D01", "L01"}
    ejemplos = [e for e in servicio.list_examples(dataset_id="554d717c-405d-4422-8b4c-29fbd251ce06")
                if e.inputs["id"] in ids]
    assert len(ejemplos) == 6
    carpeta = BACKEND / "datos/evaluaciones"
    ruta = carpeta / "comparacion_v2_focal.json"
    salida = {"fecha_lima": datetime.now(ZoneInfo("America/Lima")).isoformat(), "version": "v2",
              "fecha_fija": FECHA, "modelo": MODELO, "casos": [],
              "alcance": "Tres fallos de avisos y tres regresiones, una repetición; selección según errores conocidos."}
    with ls.tracing_context(enabled=True, client=servicio):
        resultados = servicio.evaluate(ejecutar_caso, data=ejemplos, evaluators=[criterios_codigo],
                                      experiment_prefix="m3-v2-focal", max_concurrency=1, num_repetitions=1,
                                      metadata={"version": "v2", "fecha_fija": FECHA, "modelo": MODELO,
                                                "seleccion": "A01-A03,N01,D01,L01; focal, no banco completo"})
        for fila in resultados:
            dato = {"caso_id": fila["example"].inputs["id"], "run_id": str(fila["run"].id),
                    "salida": fila["run"].outputs,
                    "criterios": [c.model_dump(mode="json") for c in fila["evaluation_results"]["results"]]}
            salida["casos"].append(dato)
            ruta.write_text(json.dumps(filtrar(salida), ensure_ascii=False, indent=2), encoding="utf-8")
            print(dato["caso_id"], {c["key"]: c["score"] for c in dato["criterios"]}, flush=True)
    servicio.flush()
    experimento = servicio.read_project(project_name=resultados.experiment_name)
    salida.update(experimento_id=str(experimento.id), experimento=resultados.experiment_name)
    ruta.write_text(json.dumps(filtrar(salida), ensure_ascii=False, indent=2), encoding="utf-8")
    print("Comparación conservada:", ruta.name, flush=True)


if __name__ == "__main__":
    main()
