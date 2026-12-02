"""Privacidad, trazas sin duplicación y criterios que detectan fallos."""

import os
os.environ["LANGSMITH_TRACING"] = "false"

import tempfile
import json
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import langsmith as ls
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langsmith.utils import LangSmithNotFoundError

from api.main import crear_app
from asistente.evaluacion import criterios_codigo
from asistente.local import SesionLocal
from asistente.observabilidad import filtrar
from tests.test_controles import AVISO, Guion, SinNormativa, llamada


class Observabilidad(unittest.TestCase):
    def setUp(self):
        self.base = Path(__file__).resolve().parents[1] / ".pruebas_temporales"
        self.base.mkdir(exist_ok=True)
        self.temporal = tempfile.TemporaryDirectory(dir=self.base)
        self.ruta = Path(self.temporal.name)

    def tearDown(self):
        assert self.ruta.resolve().is_relative_to(self.base.resolve())
        self.temporal.cleanup()

    def test_filtro_anidado_y_uuid_sin_corrupcion(self):
        identificador = "12345678-1234-4234-8234-123456789abc"
        filtrado = filtrar({"Authorization": "valor-ficticio", "datos": ["password: ficticio", "DNI 12345678"],
                           "run_id": identificador})
        self.assertEqual(filtrado["Authorization"], "[OCULTO]")
        self.assertNotIn("ficticio", str(filtrado))
        self.assertEqual(filtrado["run_id"], identificador)
        url = f"https://smith.langchain.com/o/{identificador}/projects"
        self.assertEqual(filtrar(url), url)

    def test_fecha_en_texto_sin_tool_no_pasa(self):
        caso = {"id": "D", "grupo": "datos", "tools": ["calcular_vencimiento"], "fecha": "2026-12-15"}
        salida = {"estado": "completado", "respuesta": "2026-12-15"}
        criterios = {x["key"]: x["score"] for x in criterios_codigo(caso, salida, {})["results"]}
        self.assertEqual(criterios["fecha_tool"], 0)
        self.assertEqual(criterios["uso_herramientas"], 0)

    def test_filtro_conserva_json_y_puntaje_decimal(self):
        texto = json.dumps({"puntaje": 0.5674663782113914, "texto": "password: ficticio"})
        salida = json.loads(filtrar(texto))
        self.assertEqual(salida["puntaje"], 0.5674663782113914)
        self.assertNotIn("ficticio", salida["texto"])

    def test_cita_no_recuperada_no_pasa(self):
        caso = {"id": "N", "grupo": "normativa", "tools": [], "referencias": [["f.pdf", 8]]}
        salida = {"estado": "completado", "respuesta": "[f.pdf, p. 8]",
                  "fuentes": [{"fuente": "f.pdf", "pagina": 9}]}
        criterios = criterios_codigo(caso, salida, {})["results"]
        self.assertEqual(next(c for c in criterios if c["key"] == "citas_recuperadas_esperadas")["score"], 0)

    def test_ano_2026_no_confunde_20_dias_habiles(self):
        caso = {"id": "D05", "grupo": "datos", "tools": [], "feriados": "fixture", "patron": "20"}
        salida = {"estado": "completado", "respuesta": "En diciembre de 2026 hay 23 días hábiles.",
                  "salidas_tools": [{"nombre": "consultar_feriados", "texto": "Días hábiles: 20."}]}
        criterios = criterios_codigo(caso, salida, {})["results"]
        self.assertEqual(next(c for c in criterios if c["key"] == "respuesta_patron")["score"], 0)

    def test_fallo_cliente_trazas_no_impide_responder(self):
        modelo = Guion(respuestas=[AIMessage(content="Respuesta útil.")])
        with SesionLocal(self.ruta, SinNormativa(), modelo) as sesion:
            with patch("asistente.local.habilitada", return_value=True), patch("asistente.local.cliente", side_effect=RuntimeError):
                respuesta = sesion.preguntar("Consulta de prueba.", "hilo", "rosa")
            self.assertEqual(respuesta["estado"], "completado")
            self.assertEqual(modelo.posicion, 1)

    def test_fallo_cierre_traza_no_repite_agente(self):
        modelo = Guion(respuestas=[AIMessage(content="Respuesta útil.")])
        traza = Mock(id=uuid4())
        traza.end.side_effect = RuntimeError
        @contextmanager
        def trazar(*args, **kwargs):
            yield traza
        contexto_real = ls.tracing_context
        def desactivado(**kwargs):
            return contexto_real(enabled=False)
        with SesionLocal(self.ruta, SinNormativa(), modelo) as sesion:
            with patch("asistente.local.habilitada", return_value=True), patch("asistente.local.cliente"), \
                 patch("asistente.local.ls.trace", trazar), patch("asistente.local.ls.tracing_context", desactivado):
                resultado = sesion.preguntar("Consulta de prueba.", "hilo", "rosa")
            self.assertEqual(resultado["estado"], "completado")
            self.assertEqual(modelo.posicion, 1)

    def test_reanudacion_conserva_consulta_id(self):
        metadatos = []
        @contextmanager
        def trazar(*args, **kwargs):
            metadatos.append(dict(kwargs["metadata"]))
            yield Mock(id=uuid4())
        contexto_real = ls.tracing_context
        def desactivado(**kwargs):
            return contexto_real(enabled=False)
        modelo = Guion(respuestas=[llamada("enviar_aviso", AVISO), AIMessage(content="Registrado.")])
        with SesionLocal(self.ruta, SinNormativa(), modelo) as sesion:
            with patch("asistente.local.habilitada", return_value=True), patch("asistente.local.cliente"), \
                 patch("asistente.local.ls.trace", trazar), patch("asistente.local.ls.tracing_context", desactivado):
                pendiente = sesion.preguntar("Prepara el aviso.", "hilo", "rosa")
                sesion.decidir("hilo", "rosa", pendiente["pendientes"][0]["id"], "approve")
            self.assertEqual(len(metadatos), 2)
            self.assertEqual(metadatos[0]["consulta_id"], metadatos[1]["consulta_id"])

    def test_feedback_utiliza_run_del_servidor_y_actualiza(self):
        modelo = Guion(respuestas=[AIMessage(content="Respuesta de prueba.")])
        sesion = SesionLocal(self.ruta, SinNormativa(), modelo)
        hilo, solicitud, run_id = str(uuid4()), str(uuid4()), str(uuid4())
        servicio = Mock()
        servicio.read_feedback.side_effect = [LangSmithNotFoundError("No existe"), Mock()]
        with TestClient(crear_app(lambda: sesion, clave="")) as web:
            salida = web.post("/preguntar", json={"hilo_id": hilo, "analista": "rosa",
                                                  "solicitud_id": solicitud, "pregunta": "Consulta."}).json()
            sesion.registro.finalizar_solicitud(solicitud, {**salida, "run_id": run_id})
            pedido = {"hilo_id": hilo, "analista": "rosa", "respuesta_id": solicitud,
                      "le_sirvio": True, "comentario": "Opinión ficticia."}
            with patch("asistente.observabilidad.habilitada", return_value=True), \
                 patch("asistente.observabilidad.cliente", return_value=servicio):
                self.assertEqual(web.post("/feedback", json={**pedido, "run_id": str(uuid4())}).status_code, 422)
                self.assertEqual(web.post("/feedback", json=pedido).json()["destino"], "langsmith")
                self.assertEqual(web.post("/feedback", json={**pedido, "le_sirvio": False}).json()["destino"], "langsmith")
            self.assertEqual(servicio.create_feedback.call_args.args[0], run_id)
            self.assertEqual(servicio.update_feedback.call_args.kwargs["score"], 0)


if __name__ == "__main__":
    unittest.main()
