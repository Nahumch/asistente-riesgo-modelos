"""Métricas por consulta lógica, separadas de invocaciones y espera humana."""

from collections import Counter, defaultdict
from math import ceil


def percentil(valores, porcentaje):
    if not valores:
        return None
    ordenados = sorted(valores)
    return ordenados[max(0, ceil(len(ordenados) * porcentaje) - 1)]


def resumir(raices, nodos):
    consultas = defaultdict(list)
    for run in raices:
        metadatos = getattr(run, "metadata", None) or (run.extra or {}).get("metadata", {})
        consultas[metadatos.get("consulta_id") or str(run.id)].append(run)
    tiempos, errores, pendientes, completadas, incompletas = [], 0, 0, 0, 0
    opiniones, aprobaciones, rechazos = [], 0, 0
    for grupo in consultas.values():
        orden = sorted(grupo, key=lambda r: r.start_time)
        ultimo = orden[-1]
        estado = (ultimo.outputs or {}).get("estado")
        fallo = bool(ultimo.error) or estado == "error"
        if fallo:
            errores += 1
        elif estado == "pendiente_aprobacion":
            pendientes += 1
        elif estado == "completado":
            completadas += 1
            if all(r.start_time and r.end_time for r in orden):
                tiempos.append(sum((r.end_time - r.start_time).total_seconds() for r in orden))
        else:
            incompletas += 1
        for r in orden:
            feedback = (getattr(r, "feedback_stats", None) or {}).get("utilidad_usuario")
            if feedback is not None and feedback.avg is not None:
                opiniones.append(float(feedback.avg))
        acciones = (ultimo.outputs or {}).get("acciones", [])
        aprobaciones += sum(a.get("estado") == "registrado" for a in acciones)
        rechazos += sum(a.get("estado") == "rechazado" for a in acciones)
    unicos = {str(r.id): r for r in nodos}
    modelos = [r for r in unicos.values() if str(r.run_type).lower() == "llm"]
    tools = [r for r in unicos.values() if str(r.run_type).lower() == "tool"]
    entrada = [r.prompt_tokens for r in modelos if r.prompt_tokens is not None]
    salida = [r.completion_tokens for r in modelos if r.completion_tokens is not None]
    costos = [float(r.total_cost) for r in modelos if r.total_cost is not None]
    incidentes = []
    for t in tools:
        texto = str(t.outputs or {}).lower()
        if t.error or "no pude consultar los feriados" in texto or "no se registró el aviso" in texto:
            incidentes.append({"run_id": str(t.id), "herramienta": t.name,
                               "tipo": "error" if t.error else "error_devuelto_como_texto"})
    total = len(consultas)
    return {"consultas_logicas_en_ventana": total, "invocaciones": len(raices),
            "completadas": completadas, "con_error_final": errores, "pendientes_aprobacion": pendientes,
            "sin_cierre_conocido": incompletas,
            "tasa_error_final": errores / total if total else None,
            "latencia_activa_p50_s": percentil(tiempos, .50), "latencia_activa_p95_s": percentil(tiempos, .95),
            "consultas_con_latencia_completa": len(tiempos),
            "llamadas_modelo": len(modelos), "tokens_entrada_reportados": sum(entrada),
            "tokens_salida_reportados": sum(salida),
            "llamadas_con_uso_completo": sum(r.prompt_tokens is not None and r.completion_tokens is not None for r in modelos),
            "tokens_por_consulta_en_ventana": (sum(entrada) + sum(salida)) / total if total else None,
            "costo_reportado_usd": sum(costos) if costos and len(costos) == len(modelos) else None,
            "subtotal_costos_conocidos_usd": sum(costos) if costos else None,
            "llamadas_con_costo_reportado": len(costos),
            "opiniones": len(opiniones), "utilidad_media": sum(opiniones) / len(opiniones) if opiniones else None,
            "avisos_registrados": aprobaciones, "avisos_rechazados": rechazos,
            "uso_herramientas": dict(Counter(r.name for r in tools)), "incidencias_tools": incidentes,
            "nota": "Ventana por inicio de invocación; una consulta puede haber empezado antes. Latencia activa excluye espera humana. Tokens/costos solo de nodos de chat, no de embeddings. Sin datos no equivale a cero desempeño o costo."}
