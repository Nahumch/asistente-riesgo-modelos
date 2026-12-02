"""Contrato HTTP y persistencia con el grafo real y un modelo guionado."""

import os
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from api.main import crear_app
from asistente.local import SesionLocal
from tests.test_controles import AVISO, Guion, SinNormativa, llamada

CLAVE_PRUEBA = "acceso-ficticio-solo-para-pruebas"


class API(unittest.TestCase):
    def setUp(self):
        self.base = Path(__file__).resolve().parents[1] / ".pruebas_temporales"
        self.base.mkdir(exist_ok=True)
        self.temporal = tempfile.TemporaryDirectory(dir=self.base)
        self.ruta = Path(self.temporal.name)
        self.hilo = str(uuid4())
        self.modelo = Guion(respuestas=[AIMessage(content="Respuesta de prueba.")])
        self.sesion = None

    def tearDown(self):
        assert self.ruta.resolve().is_relative_to(self.base.resolve())
        self.temporal.cleanup()

    def cliente(self, entorno="local", clave=CLAVE_PRUEBA):
        def fabrica():
            self.sesion = SesionLocal(self.ruta, SinNormativa(), self.modelo)
            return self.sesion
        cliente = TestClient(crear_app(fabrica, clave=clave, entorno=entorno))
        cliente.headers["X-API-Key"] = CLAVE_PRUEBA
        return cliente

    def pregunta(self, **cambios):
        return {"pregunta": "Consulta de prueba.", "hilo_id": self.hilo, "analista": "rosa",
                "solicitud_id": str(uuid4()), **cambios}

    def test_acceso_y_salud_sin_inferencia(self):
        with self.cliente() as cliente:
            self.assertEqual(cliente.get("/salud").status_code, 200)
            cliente.headers["X-API-Key"] = "incorrecta"
            self.assertEqual(cliente.post("/preguntar", json=self.pregunta()).status_code, 401)
            self.assertEqual(self.modelo.posicion, 0)
            self.assertEqual(cliente.get("/docs").status_code, 200)

    def test_reenvio_no_duplica_y_reutilizacion_conflictiva_falla(self):
        with self.cliente() as cliente:
            pedido = self.pregunta()
            primera = cliente.post("/preguntar", json=pedido)
            repetida = cliente.post("/preguntar", json=pedido)
            self.assertEqual(primera.status_code, 200, primera.text)
            self.assertEqual(primera.json(), repetida.json())
            self.assertEqual(self.modelo.posicion, 1)
            self.assertIsNone(primera.json()["run_id"])
            conflicto = cliente.post("/preguntar", json={**pedido, "pregunta": "Otro contenido."})
            self.assertEqual(conflicto.status_code, 409)

    def test_uuid_con_prefijo_numerico_no_es_dato_personal(self):
        with self.cliente() as cliente:
            respuesta = cliente.post("/preguntar", json=self.pregunta(hilo_id="12345678-1234-4234-8234-123456789abc"))
            self.assertEqual(respuesta.status_code, 200, respuesta.text)
            self.assertEqual(respuesta.json()["estado"], "completado")

    def test_aprobacion_reinicio_y_duplicado_http(self):
        self.modelo = Guion(respuestas=[llamada("enviar_aviso", AVISO)])
        with self.cliente() as cliente:
            resultado = cliente.post("/preguntar", json=self.pregunta()).json()
            self.assertEqual(resultado["estado"], "pendiente_aprobacion")
            self.assertEqual(self.sesion.registro.avisos(), [])
            pausa = resultado["pendientes"][0]["id"]
        self.modelo = Guion(respuestas=[AIMessage(content="Aviso registrado.")])
        with self.cliente() as cliente:
            recuperada = cliente.get("/conversacion", params={"hilo_id": self.hilo, "analista": "rosa"})
            self.assertEqual(recuperada.json()["pendientes"][0]["id"], pausa)
            pedido = {"hilo_id": self.hilo, "analista": "rosa", "interrupcion_id": pausa,
                      "decision": "approve", "solicitud_id": str(uuid4())}
            primera = cliente.post("/decidir_aviso", json=pedido)
            repetida = cliente.post("/decidir_aviso", json=pedido)
            self.assertEqual(primera.status_code, 200, primera.text)
            self.assertEqual(primera.json(), repetida.json())
            self.assertEqual(primera.json()["acciones"][0]["estado"], "registrado")
            self.assertEqual(len(self.sesion.registro.avisos()), 1)
            self.assertEqual(self.modelo.posicion, 1)

    def test_rechazo_no_admite_cambiar_contenido(self):
        self.modelo = Guion(respuestas=[llamada("enviar_aviso", AVISO), AIMessage(content="Aviso rechazado.")])
        with self.cliente() as cliente:
            pausa = cliente.post("/preguntar", json=self.pregunta()).json()["pendientes"][0]["id"]
            pedido = {"hilo_id": self.hilo, "analista": "rosa", "interrupcion_id": pausa,
                      "decision": "reject", "solicitud_id": str(uuid4())}
            cambio = cliente.post("/decidir_aviso", json={**pedido, "argumentos": {"cuerpo": "Otro texto"}})
            self.assertEqual(cambio.status_code, 422)
            respuesta = cliente.post("/decidir_aviso", json=pedido)
            self.assertEqual(respuesta.json()["acciones"][0]["estado"], "rechazado")
            self.assertEqual(self.sesion.registro.avisos(), [])

    def test_cada_aviso_requiere_su_propia_decision(self):
        propuestas = [llamada("enviar_aviso", AVISO, "aviso-1").tool_calls[0],
                      llamada("enviar_aviso", {**AVISO, "asunto": "Segundo aviso"}, "aviso-2").tool_calls[0]]
        self.modelo = Guion(respuestas=[AIMessage(content="", tool_calls=propuestas),
                                       AIMessage(content="Decisiones resueltas.")])
        with self.cliente() as cliente:
            pendientes = cliente.post("/preguntar", json=self.pregunta()).json()["pendientes"]
            self.assertEqual(len(pendientes), 2)
            def decidir(pausa, decision):
                return cliente.post("/decidir_aviso", json={"hilo_id": self.hilo, "analista": "rosa",
                    "interrupcion_id": pausa, "decision": decision, "solicitud_id": str(uuid4())})
            primera = decidir(pendientes[0]["id"], "approve").json()
            self.assertEqual(primera["estado"], "pendiente_aprobacion")
            self.assertEqual(len(primera["pendientes"]), 1)
            self.assertEqual(len(self.sesion.registro.avisos()), 1)
            segunda = decidir(primera["pendientes"][0]["id"], "reject").json()
            self.assertEqual(segunda["estado"], "completado")
            self.assertEqual(len(self.sesion.registro.avisos()), 1)
            self.assertEqual({a["estado"] for a in segunda["acciones"]}, {"registrado", "rechazado"})

    def test_recuperacion_separa_perfiles_y_no_expone_tools(self):
        with self.cliente() as cliente:
            respuesta = cliente.post("/preguntar", json=self.pregunta()).json()
            params = {"hilo_id": self.hilo, "analista": "rosa"}
            recuperada = cliente.get("/conversacion", params=params).json()
            historial = recuperada["historial"]
            self.assertEqual(recuperada["respuesta_id"], respuesta["respuesta_id"])
            self.assertEqual([m["rol"] for m in historial], ["user", "assistant"])
            self.assertEqual(cliente.get("/conversacion", params={**params, "analista": "jorge"}).status_code, 409)
            self.assertEqual(cliente.get("/conversacion", params={**params, "hilo_id": str(uuid4())}).status_code, 404)

    def test_opinion_local_vinculada_a_respuesta(self):
        with self.cliente() as cliente:
            respuesta = cliente.post("/preguntar", json=self.pregunta()).json()
            opinion = {"hilo_id": self.hilo, "analista": "rosa", "respuesta_id": respuesta["respuesta_id"],
                       "le_sirvio": True, "comentario": "Prueba de utilidad."}
            guardada = cliente.post("/feedback", json=opinion)
            self.assertEqual(guardada.json(), {"guardado": True, "destino": "local"})
            self.assertEqual(cliente.post("/feedback", json={**opinion, "le_sirvio": False}).status_code, 200)
            with self.sesion.registro.conexion() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM opiniones").fetchone()[0], 1)
            self.assertEqual(cliente.post("/feedback", json={**opinion, "respuesta_id": str(uuid4())}).status_code, 400)
            self.assertEqual(cliente.post("/feedback", json={**opinion, "comentario": "password: PruebaFicticia"}).status_code, 400)

    def test_produccion_sin_clave_no_habilita_servicio(self):
        with self.cliente(entorno="production", clave="") as cliente:
            self.assertEqual(cliente.get("/salud").status_code, 503)
            self.assertEqual(cliente.post("/preguntar", json=self.pregunta()).status_code, 503)
            self.assertIsNone(self.sesion)

    def test_entrada_rechazada_no_se_refleja_ni_llega_al_modelo(self):
        with self.cliente() as cliente:
            secreto_ficticio = "password: SoloParaPrueba"
            respuesta = cliente.post("/preguntar", json=self.pregunta(pregunta=secreto_ficticio))
            self.assertEqual(respuesta.status_code, 400)
            self.assertNotIn(secreto_ficticio, respuesta.text)
            invalida = cliente.post("/preguntar", json={**self.pregunta(), "campo_extra": secreto_ficticio})
            self.assertEqual(invalida.status_code, 422)
            self.assertNotIn(secreto_ficticio, invalida.text)
            self.assertEqual(self.modelo.posicion, 0)


class ArranqueAPI(unittest.TestCase):
    def test_fallo_registra_origen_sin_mensaje_privado(self):
        def fabrica():
            raise RuntimeError("contenido-privado-ficticio")

        with self.assertLogs("api.main", level="ERROR") as registro:
            with TestClient(crear_app(fabrica, clave=CLAVE_PRUEBA, entorno="production")) as cliente:
                respuesta = cliente.get("/salud")
        self.assertEqual(respuesta.status_code, 503)
        salida = " ".join(registro.output)
        self.assertIn("RuntimeError", salida)
        self.assertIn("test_api.py", salida)
        self.assertNotIn("contenido-privado-ficticio", salida + respuesta.text)


if __name__ == "__main__":
    unittest.main()

