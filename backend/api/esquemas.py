"""Entradas y salidas de la API del piloto."""

from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

Perfil = Literal["rosa", "jorge", "analista_demo"]


class Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hilo_id: UUID
    analista: Perfil


class Pregunta(Entrada):
    pregunta: str = Field(min_length=1, max_length=4000)
    solicitud_id: UUID = Field(default_factory=uuid4)


class Decision(Entrada):
    interrupcion_id: str = Field(min_length=1, max_length=128)
    decision: Literal["approve", "reject"]
    solicitud_id: UUID = Field(default_factory=uuid4)


class Opinion(Entrada):
    respuesta_id: UUID
    le_sirvio: bool
    comentario: str = Field(default="", max_length=1000)


class Fuente(BaseModel):
    fuente: str
    pagina: int | None = None
    seccion: str | None = None
    texto: str
    puntaje: float | None = None


class ContenidoAviso(BaseModel):
    destinatario: str
    asunto: str
    cuerpo: str


class Pendiente(BaseModel):
    id: str
    herramienta: str
    argumentos: ContenidoAviso


class EstadoAviso(BaseModel):
    id: str
    llamada: str
    decision: str | None = None
    estado: str


class Mensaje(BaseModel):
    rol: Literal["user", "assistant"]
    texto: str


class Respuesta(BaseModel):
    estado: Literal["completado", "pendiente_aprobacion", "error"]
    respuesta: str
    hilo_id: UUID
    respuesta_id: UUID | None = None
    run_id: str | None = None
    pendientes: list[Pendiente] = Field(default_factory=list)
    acciones: list[EstadoAviso] = Field(default_factory=list)
    herramientas: list[str] = Field(default_factory=list)
    fuentes: list[Fuente] = Field(default_factory=list)
    historial: list[Mensaje] = Field(default_factory=list)
