"""Lectura de trazas mediante SmithDB, sin repetir consultas al modelo."""

from asistente.observabilidad import cliente

CAMPOS = ["ID", "NAME", "RUN_TYPE", "START_TIME", "END_TIME", "ERROR", "INPUTS", "OUTPUTS",
          "EXTRA", "METADATA", "TRACE_ID", "PROJECT_ID", "PARENT_RUN_IDS", "TOTAL_TOKENS"]


async def leer_traza(run_id, proyecto_id):
    servicio = cliente()
    run = await servicio.runs.retrieve(run_id, project_id=proyecto_id, selects=CAMPOS)
    respuesta = await servicio.traces.list_runs(run.trace_id, project_id=proyecto_id, selects=CAMPOS)
    nodos = [r for r in respuesta.items or [] if r.id == run.id or run.id in (r.parent_run_ids or [])]
    enlace = await servicio.runs.get_url(run_id, project_id=proyecto_id, trace_id=run.trace_id)
    return run, nodos, enlace.url
