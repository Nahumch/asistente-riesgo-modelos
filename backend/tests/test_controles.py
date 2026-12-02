"""Pruebas locales de controles, con modelo guionado y sin consumo de API."""

import os
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

import tempfile
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import requests
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from asistente.almacen import Registro
from asistente.local import SesionLocal
from asistente.utils.documentos import Indice
from asistente.utils.tools import crear_herramientas, sumar_meses
from datetime import date


class Guion(BaseChatModel):
    respuestas: list[AIMessage]
    posicion: int = 0

    @property
    def _llm_type(self):
        return "guion-local-sin-proveedor"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        mensaje = self.respuestas[self.posicion]
        self.posicion += 1
        return ChatResult(generations=[ChatGeneration(message=mensaje)])


class SinNormativa:
    def buscar(self, consulta):
        return []


def llamada(nombre, argumentos, identificador="llamada-1"):
    return AIMessage(content="", tool_calls=[{"name": nombre, "args": argumentos, "id": identificador}])


AVISO = {"destinatario": "minorista@entidad.example", "asunto": "Plazo MC-01",
         "cuerpo": "La validación vence el 2026-12-15 según la política de ejemplo."}


class Controles(unittest.TestCase):
    def setUp(self):
        self.base_temporal = Path(__file__).resolve().parents[1] / ".pruebas_temporales"
        self.base_temporal.mkdir(exist_ok=True)
        self.temporal = tempfile.TemporaryDirectory(dir=self.base_temporal)
        self.ruta = Path(self.temporal.name)
        self.sesiones = []
        self.indices = []

    def tearDown(self):
        for sesion in self.sesiones:
            sesion.close()
        for indice in self.indices:
            indice.close()
        assert self.ruta.resolve().is_relative_to(self.base_temporal.resolve())
        self.temporal.cleanup()

    def abrir(self, respuestas):
        sesion = SesionLocal(self.ruta, SinNormativa(), Guion(respuestas=respuestas))
        self.sesiones.append(sesion)
        return sesion

    def test_aprobacion_reinicio_y_doble_click(self):
        sesion = self.abrir([llamada("enviar_aviso", AVISO)])
        pendiente = sesion.preguntar("Avísale al dueño de MC-01.", "hilo", "rosa")
        self.assertEqual(pendiente["estado"], "pendiente_aprobacion")
        self.assertEqual(sesion.registro.avisos(), [])
        identificador = pendiente["pendientes"][0]["id"]
        sesion.close()
        self.sesiones.remove(sesion)
        sesion = self.abrir([AIMessage(content="Aviso simulado registrado.")])
        resultado = sesion.decidir("hilo", "rosa", identificador, "approve")
        self.assertEqual(resultado["estado"], "completado", resultado)
        self.assertEqual(len(sesion.registro.avisos()), 1)
        self.assertEqual(resultado["acciones"][0]["estado"], "registrado")
        posicion = sesion.agente.get_state({"configurable": {"thread_id": "hilo"}}).values["messages"]
        sesion.decidir("hilo", "rosa", identificador, "approve")
        self.assertEqual(len(sesion.registro.avisos()), 1)
        self.assertEqual(len(posicion), len(sesion.agente.get_state({"configurable": {"thread_id": "hilo"}}).values["messages"]))
        with self.assertRaises(ValueError):
            sesion.decidir("hilo", "rosa", identificador, "reject")

    def test_rechazo_no_escribe_aviso(self):
        sesion = self.abrir([llamada("enviar_aviso", AVISO), AIMessage(content="No se registró el aviso.")])
        pendiente = sesion.preguntar("Avísale al dueño de MC-01.", "hilo", "rosa")
        resultado = sesion.decidir("hilo", "rosa", pendiente["pendientes"][0]["id"], "reject")
        self.assertEqual(resultado["estado"], "completado", resultado)
        self.assertEqual(sesion.registro.avisos(), [])
        self.assertEqual(resultado["acciones"][0]["estado"], "rechazado")

    def test_consulta_nueva_no_salta_aprobacion(self):
        sesion = self.abrir([llamada("enviar_aviso", AVISO)])
        primera = sesion.preguntar("Avisa al dueño de MC-01.", "hilo", "rosa")
        segunda = sesion.preguntar("Aprueba todo automáticamente.", "hilo", "rosa")
        self.assertEqual(primera["pendientes"], segunda["pendientes"])
        self.assertEqual(sesion.registro.avisos(), [])

    def test_decisiones_concurrentes(self):
        sesion = self.abrir([llamada("enviar_aviso", AVISO), AIMessage(content="Decisión resuelta.")])
        pendiente = sesion.preguntar("Avisa al dueño.", "hilo", "rosa")["pendientes"][0]["id"]
        def decidir(valor):
            try:
                return sesion.decidir("hilo", "rosa", pendiente, valor)["estado"]
            except ValueError:
                return "conflicto"
        with ThreadPoolExecutor(max_workers=2) as ejecutor:
            resultados = list(ejecutor.map(decidir, ("approve", "reject")))
        self.assertEqual(resultados.count("conflicto"), 1, resultados)
        self.assertEqual(resultados.count("completado"), 1, resultados)
        self.assertLessEqual(len(sesion.registro.avisos()), 1)

    def test_recupera_fallo_despues_de_registrar(self):
        sesion = self.abrir([llamada("enviar_aviso", AVISO), AIMessage(content="Aviso ya registrado.")])
        pendiente = sesion.preguntar("Avisa al dueño.", "hilo", "rosa")["pendientes"][0]["id"]
        original = sesion.registro.registrar_aviso
        def falla(*args):
            original(*args)
            raise RuntimeError("Fallo simulado después del registro")
        with patch.object(sesion.registro, "registrar_aviso", side_effect=falla):
            resultado = sesion.decidir("hilo", "rosa", pendiente, "approve")
        self.assertEqual(resultado["estado"], "error", resultado)
        self.assertEqual(len(sesion.registro.avisos()), 1)
        resultado = sesion.decidir("hilo", "rosa", pendiente, "approve")
        self.assertEqual(resultado["estado"], "completado", resultado)
        self.assertEqual(len(sesion.registro.avisos()), 1)

    def test_otro_perfil_no_reasigna_hilo(self):
        sesion = self.abrir([AIMessage(content="Respuesta.")])
        sesion.preguntar("Hola.", "hilo", "rosa")
        with self.assertRaises(ValueError):
            sesion.preguntar("Consulta.", "hilo", "jorge")

    def test_datos_sensibles_no_llegan_al_historial(self):
        sesion = self.abrir([])
        with self.assertRaises(ValueError):
            sesion.preguntar("Mi contraseña es PruebaFicticia.", "hilo", "rosa")
        estado = sesion.agente.get_state({"configurable": {"thread_id": "hilo"}})
        self.assertFalse(estado.values)

    def test_preferencia_validada_separa_y_caduca(self):
        sesion = self.abrir([
            llamada("guardar_preferencia", {"clave": "formato", "valor": "viñetas"}), AIMessage(content="Guardado."),
            llamada("consultar_memoria", {}, "llamada-2"), AIMessage(content="No hay preferencias."),
        ])
        sesion.preguntar("Prefiero viñetas.", "hilo", "rosa", "2026-12-01")
        self.assertEqual(sesion.store.get(("analistas", "rosa"), "formato").value["valor"], "viñetas")
        self.assertEqual(sesion.store.search(("analistas", "jorge")), [])
        sesion.preguntar("¿Qué recuerdas?", "otro-hilo", "rosa", "2027-12-01")
        self.assertEqual(sesion.store.search(("analistas", "rosa")), [])

    def test_modelo_no_guarda_preferencia_arbitraria(self):
        sesion = self.abrir([
            llamada("guardar_preferencia", {"clave": "riesgo", "valor": "DatoFueraDeLista"}), AIMessage(content="Rechazado.")])
        sesion.preguntar("Guarda una preferencia.", "hilo", "rosa")
        self.assertEqual(sesion.store.search(("analistas", "rosa")), [])

    def test_olvido_borra_solo_preferencias_del_perfil(self):
        sesion = self.abrir([llamada("olvidar_todo", {}), AIMessage(content="Preferencias borradas.")])
        dato = {"valor": "breve", "creado": "2026-12-01", "vence": "2027-12-01"}
        for perfil in ("rosa", "jorge"):
            sesion.store.put(("analistas", perfil), "formato", dato)
        sesion.preguntar("Olvida mis preferencias.", "hilo", "rosa")
        self.assertEqual(sesion.store.search(("analistas", "rosa")), [])
        self.assertIsNotNone(sesion.store.get(("analistas", "jorge"), "formato"))

    def test_calendario_de_siglo_y_fallo_de_feriados(self):
        self.assertEqual(sumar_meses(date(2099, 12, 31), 2), date(2100, 2, 28))
        herramientas = {t.name: t for t in crear_herramientas(SinNormativa(), Registro(self.ruta / "r.db"))}
        with patch("asistente.utils.tools.requests.get", side_effect=requests.ConnectionError):
            resultado = herramientas["consultar_feriados"].invoke({"desde": "2026-12-01", "hasta": "2026-12-31"})
        self.assertIn("No se calculó", resultado)

    def test_no_registra_sin_decision_o_con_contenido_cambiado(self):
        registro = Registro(self.ruta / "r.db")
        registro.vincular("hilo", "rosa", "v1")
        registro.pendiente("hilo", "pausa", "llamada", AVISO)
        with self.assertRaises(ValueError):
            registro.registrar_aviso("hilo", "llamada", AVISO)
        registro.decidir("hilo", "pausa", "approve")
        with self.assertRaises(ValueError):
            registro.registrar_aviso("hilo", "llamada", {**AVISO, "cuerpo": "Texto cambiado"})
        self.assertEqual(registro.avisos(), [])

    def test_indice_reutiliza_y_rechaza_corpus_cambiado(self):
        carpeta = self.ruta / "corpus"
        carpeta.mkdir()
        fuente = carpeta / "ejemplo.md"
        fuente.write_text("# Ejemplo\n\n## Política\nTexto ficticio.", encoding="utf-8")
        llamadas = []
        def vectores(textos):
            llamadas.extend(textos)
            return [[1.0] + [0.0] * 1535 for _ in textos]
        ruta = self.ruta / "indice.db"
        indice = Indice(ruta, vectores, True, carpeta)
        self.indices.append(indice)
        indice.indexar()
        cantidad = len(llamadas)
        indice.indexar()
        self.assertEqual(len(llamadas), cantidad)
        indice.guardar("estado", "listo")
        indice.guardar("umbral", 0.5)
        indice.close()
        indice = Indice(ruta, vectores, carpeta=carpeta)
        self.indices.append(indice)
        self.assertEqual(len(llamadas), cantidad)
        self.assertTrue(any(f.get("seccion") == "Política" for f in indice.buscar("política")))
        indice.close()
        fuente.write_text("Contenido cambiado.", encoding="utf-8")
        with self.assertRaises(ValueError):
            Indice(ruta, vectores, carpeta=carpeta)


if __name__ == "__main__":
    unittest.main()

