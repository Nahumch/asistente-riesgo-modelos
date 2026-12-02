"""Herramientas de normativa, inventario, plazos, avisos y preferencias."""

import calendar
import csv
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from langchain.tools import ToolRuntime, tool

from asistente.configuracion import Contexto, INVENTARIO
from asistente.privacidad import validar_texto
from asistente.utils.documentos import referencia

FRECUENCIAS = {
    "alto": {"validacion": 12, "seguimiento": 3},
    "medio": {"validacion": 24, "seguimiento": 6},
    "bajo": {"validacion": 36, "seguimiento": 12},
}


def hoy(config=None):
    fija = (config or {}).get("configurable", {}).get("fecha")
    return date.fromisoformat(fija) if fija else datetime.now(ZoneInfo("America/Lima")).date()


def sumar_meses(fecha, meses):
    anio, mes = divmod(fecha.year * 12 + fecha.month - 1 + meses, 12)
    return date(anio, mes + 1, min(fecha.day, calendar.monthrange(anio, mes + 1)[1]))


def inventario():
    with INVENTARIO.open(encoding="utf-8-sig") as archivo:
        return list(csv.DictReader(archivo))


def espacio(runtime):
    return ("analistas", runtime.config["configurable"]["analista"])


def vigentes(runtime):
    recuerdos = runtime.store.search(espacio(runtime), limit=100)
    validos = []
    for recuerdo in recuerdos:
        if date.fromisoformat(recuerdo.value["vence"]) <= hoy(runtime.config):
            runtime.store.delete(espacio(runtime), recuerdo.key)
        else:
            validos.append(recuerdo)
    return validos


def crear_herramientas(indice, registro):
    @tool(response_format="content_and_artifact")
    def buscar_en_normativa(consulta: str) -> tuple:
        """Busca requisitos y definiciones en la normativa de riesgo de modelos.

        Recibe términos técnicos, sin nombres de archivo ni datos privados.
        Devuelve hasta cuatro pasajes con archivo y página o sección; úsala antes de responder normativa.
        """
        try:
            fuentes = indice.buscar(validar_texto(consulta, 600))
        except ValueError:
            return "La consulta no es válida.", []
        if not fuentes:
            return "No encontré información pertinente en las fuentes. Deriva al jefe de la unidad.", []
        return "\n\n".join(f"{referencia(f)}\n{f['texto']}" for f in fuentes), fuentes

    @tool
    def consultar_inventario(busqueda: str) -> str:
        """Consulta el inventario ficticio en modo lectura.

        Recibe un código, nombre, riesgo, categoría o 'todos'.
        Devuelve datos y fechas del modelo; úsala antes de calcular plazos o redactar un aviso.
        """
        try:
            palabras = validar_texto(busqueda, 200).lower().split()
        except ValueError:
            return "Búsqueda no válida."
        filas = [f for f in inventario() if palabras == ["todos"] or
                 all(p in " ".join(f.values()).lower() for p in palabras)]
        return json.dumps(filas, ensure_ascii=False) if filas else "No encontré el modelo en el inventario."

    @tool
    def calcular_vencimiento(fecha: str, categoria: str, tipo: str, runtime: ToolRuntime[Contexto]) -> str:
        """Calcula el plazo de validación o seguimiento según la política ficticia.

        Recibe fecha ISO, categoría alto/medio/bajo y tipo validacion/seguimiento.
        Devuelve fecha y días respecto de hoy; usa los datos obtenidos del inventario.
        """
        categoria = categoria.strip().lower()
        tipo = tipo.strip().lower().replace("ó", "o")
        try:
            inicio = date.fromisoformat(fecha)
            meses = FRECUENCIAS[categoria][tipo]
        except (ValueError, KeyError):
            return "Fecha, categoría o tipo no válido. Usa fecha AAAA-MM-DD, alto/medio/bajo y validacion/seguimiento."
        vence = sumar_meses(inicio, meses)
        dias = (vence - hoy(runtime.config)).days
        return (f"Vence el {vence}; " + (f"faltan {dias} días." if dias >= 0 else f"venció hace {-dias} días.") +
                " Fuente: inventario de ejemplo y política interna de ejemplo.")

    @tool
    def consultar_feriados(desde: str, hasta: str) -> str:
        """Consulta feriados nacionales de Perú y días hábiles inclusivos.

        Recibe dos fechas ISO con un intervalo de hasta 732 días.
        Devuelve feriados y días de lunes a viernes excluyéndolos; úsala para consultas de días hábiles.
        """
        try:
            inicio, fin = date.fromisoformat(desde), date.fromisoformat(hasta)
        except ValueError:
            return "Las fechas deben tener formato AAAA-MM-DD."
        if not 0 <= (fin - inicio).days <= 732:
            return "El intervalo debe ser ordenado y no superar 732 días."
        festivos = {}
        try:
            for anio in range(inicio.year, fin.year + 1):
                respuesta = requests.get(f"https://date.nager.at/api/v3/PublicHolidays/{anio}/PE", timeout=20)
                respuesta.raise_for_status()
                for item in respuesta.json():
                    fecha = date.fromisoformat(item["date"])
                    if inicio <= fecha <= fin:
                        festivos[fecha] = item["localName"]
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return "No pude consultar los feriados. No se calculó una cifra de días hábiles."
        dias = [inicio + timedelta(days=i) for i in range((fin - inicio).days + 1)]
        habiles = sum(d.weekday() < 5 and d not in festivos for d in dias)
        return f"Feriados: {[(d.isoformat(), n) for d, n in sorted(festivos.items())]}. Días hábiles: {habiles}."

    @tool
    def enviar_aviso(destinatario: str, asunto: str, cuerpo: str, runtime: ToolRuntime[Contexto]) -> str:
        """Registra un aviso simulado después de aprobación humana; no envía correo.

        Recibe destinatario del inventario, asunto y cuerpo revisables.
        Devuelve un identificador de registro; úsala solo cuando pidan avisar al dueño de un modelo.
        """
        try:
            for texto in (destinatario, asunto, cuerpo):
                validar_texto(texto)
            if destinatario not in {f["correo_dueno"] for f in inventario()}:
                return "El destinatario no figura en el inventario de ejemplo."
            return registro.registrar_aviso(runtime.config["configurable"]["thread_id"], runtime.tool_call_id,
                                            {"destinatario": destinatario, "asunto": asunto, "cuerpo": cuerpo})
        except ValueError:
            return "No se registró el aviso: falta una aprobación válida o los datos no son admisibles."

    @tool
    def consultar_memoria(runtime: ToolRuntime[Contexto]) -> str:
        """Lee preferencias vigentes del analista de esta ejecución.

        No recibe identificadores del modelo; el perfil viene de la configuración.
        Devuelve preferencias o indica que no existen; úsala al empezar la conversación.
        """
        return json.dumps({r.key: r.value["valor"] for r in vigentes(runtime)}, ensure_ascii=False)

    @tool
    def guardar_preferencia(clave: str, valor: str, runtime: ToolRuntime[Contexto]) -> str:
        """Guarda una preferencia laboral válida durante doce meses.

        Recibe modelos_a_cargo (códigos separados por comas), riesgo o formato (viñetas/párrafos/breve/detallado).
        Rechaza claves y valores ajenos a las listas permitidas; úsala solo para una preferencia explícita del analista.
        """
        try:
            valor = validar_texto(valor, 250)
        except ValueError:
            return "Preferencia rechazada: valor no permitido."
        filas = inventario()
        if clave == "modelos_a_cargo":
            codigos = [c.strip().upper() for c in valor.split(",")]
            permitido = set(codigos) <= {f["codigo"] for f in filas} and all(codigos)
            valor = ", ".join(sorted(set(codigos)))
        elif clave == "riesgo":
            valores = {f["riesgo"].lower(): f["riesgo"] for f in filas}
            permitido = valor.lower() in valores
            valor = valores.get(valor.lower(), valor)
        elif clave == "formato":
            valor = valor.lower()
            permitido = valor in ("viñetas", "párrafos", "breve", "detallado")
        else:
            permitido = False
        if not permitido:
            return "Preferencia rechazada: clave o valor fuera de la lista permitida."
        fecha = hoy(runtime.config)
        runtime.store.put(espacio(runtime), clave, {"valor": valor, "creado": fecha.isoformat(),
                                                  "vence": sumar_meses(fecha, 12).isoformat()})
        return "Preferencia guardada."

    @tool
    def olvidar_todo(runtime: ToolRuntime[Contexto]) -> str:
        """Borra las preferencias del analista actual.

        No recibe argumentos del usuario ni cambia otros perfiles.
        Devuelve la cantidad borrada; no elimina conversaciones ni trazas.
        """
        recuerdos = runtime.store.search(espacio(runtime), limit=100)
        for recuerdo in recuerdos:
            runtime.store.delete(espacio(runtime), recuerdo.key)
        return f"Borré {len(recuerdos)} preferencias. El historial de conversación no se borró."

    return [buscar_en_normativa, consultar_inventario, calcular_vencimiento, consultar_feriados,
            enviar_aviso, consultar_memoria, guardar_preferencia, olvidar_todo]

