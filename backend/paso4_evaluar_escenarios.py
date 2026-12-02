"""Qué demuestra: dataset de 20 casos y evaluación reproducible por código.
Concepto del sílabo: experimentos offline en LangSmith.
Cómo se ejecuta: uv run --locked paso4_evaluar_escenarios.py
"""

import hashlib
import argparse
import json
from datetime import datetime
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import langsmith as ls
from langsmith.utils import LangSmithNotFoundError

from asistente.configuracion import BACKEND, MODELO
from asistente.evaluacion import ESCENARIOS, FECHA, contexto_referencia, criterios_codigo, ejecutar_caso, escenarios
from asistente.observabilidad import cliente, filtrar

SALIDA = BACKEND / "datos" / "evaluaciones"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reevaluar", action="store_true", help="Recalifica salidas existentes; no invoca el agente.")
    argumentos = parser.parse_args()
    SALIDA.mkdir(exist_ok=True)
    if argumentos.reevaluar:
        ruta = SALIDA / (SALIDA / "ultima_base.txt").read_text(encoding="utf-8").strip()
        base = json.loads(ruta.read_text(encoding="utf-8"))
        servicio = cliente()
        with ls.tracing_context(enabled=True, client=servicio):
            resultados = servicio.evaluate(base["experimento_id"], evaluators=[criterios_codigo], max_concurrency=1)
            filas = [{"caso_id": f["example"].inputs["id"], "run_id": str(f["run"].id),
                      "criterios": [c.model_dump(mode="json") for c in f["evaluation_results"]["results"]]}
                     for f in resultados]
        servicio.flush()
        ruta.with_name(ruta.stem + "_codigo.json").write_text(json.dumps({"casos": filas}, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Código reevaluado sobre las mismas 20 salidas; no se repitió el agente.")
        return
    casos = escenarios()
    assert len(casos) == 20 and len({c['id'] for c in casos}) == 20
    firma = hashlib.sha256(ESCENARIOS.read_bytes()).hexdigest()[:12]
    nombre = f"riesgo-modelos-m3-20-{firma}"
    servicio = cliente()
    try:
        dataset = servicio.read_dataset(dataset_name=nombre)
    except LangSmithNotFoundError:
        dataset = servicio.create_dataset(nombre, description="20 escenarios ficticios: 6 normativa, 5 datos, 3 límites, 3 memoria, 3 avisos. Separados de calibración.")
    existentes = {str(e.id) for e in servicio.list_examples(dataset_id=dataset.id)}
    nuevos = []
    for caso in casos:
        identificador = uuid5(NAMESPACE_URL, f"{nombre}/{caso['id']}")
        if str(identificador) not in existentes:
            nuevos.append({"id": identificador, "inputs": caso,
                           "outputs": {"criterio": caso.get("criterio", "Verificaciones de código del escenario."),
                                       "contexto": contexto_referencia(caso)}})
    if nuevos:
        servicio.create_examples(dataset_id=dataset.id, examples=nuevos, max_concurrency=1)
    print(f"Dataset: {nombre}; ejemplos: {len(list(servicio.list_examples(dataset_id=dataset.id)))}", flush=True)
    with ls.tracing_context(enabled=True, client=servicio):
        resultados = servicio.evaluate(ejecutar_caso, data=dataset.id, evaluators=[criterios_codigo],
                                      experiment_prefix="m3-v1-base", max_concurrency=1, num_repetitions=1,
                                      metadata={"version": "v1", "modelo": MODELO, "fecha_fija": FECHA,
                                                "feriados": "fixture o fallo controlado; no disponibilidad real",
                                                "aprobaciones": "programadas, ficticias; sin correo"},
                                      description="Línea base. Sin cambios de prompt según resultados ni eliminación de fallos.")
        filas = []
        for fila in resultados:
            run = fila["run"]
            valores = fila["evaluation_results"]["results"]
            filas.append({"caso_id": fila["example"].inputs["id"], "run_id": str(run.id),
                          "error": type(run.error).__name__ if run.error else None,
                          "salida": run.outputs,
                          "criterios": [v.model_dump(mode="json") for v in valores]})
            print(f"{filas[-1]['caso_id']}: " + ", ".join(f"{v.key}={v.score}" for v in valores), flush=True)
    servicio.flush()
    experimento = servicio.read_project(project_name=resultados.experiment_name)
    resumen = {"fecha_lima": datetime.now(ZoneInfo('America/Lima')).isoformat(),
               "dataset": nombre, "dataset_id": str(dataset.id), "experimento": resultados.experiment_name,
               "experimento_id": str(experimento.id), "casos": filas}
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    ruta = SALIDA / f"base_{sello}.json"
    ruta.write_text(json.dumps(filtrar(resumen), ensure_ascii=False, indent=2), encoding="utf-8")
    (SALIDA / "ultima_base.txt").write_text(ruta.name, encoding="utf-8")
    print(f"Resultados conservados: {ruta.name}", flush=True)


if __name__ == "__main__":
    main()
