import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

RaceStage = Literal["heat", "semifinal", "final"]
EntryStatus = Literal["registered", "finished", "dns", "dnf", "dq"]
Distance = Literal[100, 110, 400]


class SuiteEventBase(BaseModel):
    name: str = Field(max_length=200)
    code: str = Field(max_length=64)
    country_code: str = Field(default="CUB", max_length=3)
    city: str | None = Field(default=None, max_length=120)
    starts_on: date
    ends_on: date | None = None
    scope: Literal["national", "international", "regional", "club", "training"] = "national"
    event_kind: str = Field(default="championship", max_length=32)
    notes: str | None = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.ends_on is not None and self.ends_on < self.starts_on:
            raise ValueError("ends_on no puede ser anterior a starts_on")
        return self


class SuiteEventCreate(SuiteEventBase):
    pass


class SuiteEventRead(SuiteEventBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CategoryBase(BaseModel):
    code: str = Field(max_length=32)
    label: str = Field(max_length=120)
    sex: str | None = Field(default=None, max_length=12)
    age_group: str | None = Field(default=None, max_length=24)
    sort_order: int = 0


class CategoryCreate(CategoryBase):
    pass


class CategoryRead(CategoryBase):
    id: uuid.UUID

    model_config = {"from_attributes": True}


class RegulationBase(BaseModel):
    code: str = Field(max_length=32)
    name: str = Field(max_length=120)
    style: Literal["wa", "national", "training"] = "wa"
    lanes_count: int = Field(default=8, ge=1, le=10)
    min_reaction_time_ms: int = Field(default=100, ge=0, le=500)
    notes: str | None = None


class RegulationCreate(RegulationBase):
    pass


class RegulationRead(RegulationBase):
    id: uuid.UUID

    model_config = {"from_attributes": True}


class ResultTypeBase(BaseModel):
    code: str = Field(max_length=16)
    label: str = Field(max_length=160)
    category: str = Field(max_length=24)


class ResultTypeCreate(ResultTypeBase):
    pass


class ResultTypeRead(ResultTypeBase):
    id: uuid.UUID

    model_config = {"from_attributes": True}


class HurdlerDeportistaCreate(BaseModel):
    primer_nombre: str = Field(max_length=100)
    segundo_nombre: str | None = None
    primer_apellido: str = Field(max_length=100)
    segundo_apellido: str | None = None
    fecha_nacimiento: date
    sexo: str
    lateralidad: str | None = None
    documento_identidad: str | None = Field(default=None, max_length=32)
    notas: str | None = None
    nickname: str | None = Field(default=None, max_length=80)
    category_id: uuid.UUID | None = None
    height_m: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=Decimal("2.5"), max_digits=3, decimal_places=2)
    leg_length_m: Decimal | None = Field(default=None, ge=Decimal("0.3"), le=Decimal("1.5"), max_digits=3, decimal_places=2)
    pb_100mh_ms: int | None = Field(default=None, ge=1, le=120000)
    pb_110mh_ms: int | None = Field(default=None, ge=1, le=120000)
    pb_400mh_ms: int | None = Field(default=None, ge=1, le=300000)

    @field_validator("sexo", mode="before")
    @classmethod
    def norm_sexo(cls, v):
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("lateralidad")
    @classmethod
    def lat(cls, v: str | None):
        if v is None or v == "":
            return None
        x = v.strip().lower()
        if x not in {"zurdo", "diestro", "ambidiestro"}:
            raise ValueError("Lateralidad: zurdo, diestro o ambidiestro")
        return x


class HurdlerRead(BaseModel):
    id: uuid.UUID
    athlete_id: uuid.UUID
    nickname: str | None
    category_id: uuid.UUID | None
    height_m: Decimal | None
    leg_length_m: Decimal | None
    pb_100mh_ms: int | None
    pb_110mh_ms: int | None
    pb_400mh_ms: int | None
    active: bool
    primer_nombre: str
    primer_apellido: str
    segundo_nombre: str | None
    segundo_apellido: str | None
    nombre_completo: str
    documento_identidad: str | None

    model_config = {"from_attributes": True}


class RaceCreate(BaseModel):
    suite_event_id: uuid.UUID | None = None
    regulation_id: uuid.UUID
    category_id: uuid.UUID
    distance_m: Distance
    stage: RaceStage = "heat"
    heat_number: int | None = Field(default=None, ge=1, le=99)
    scheduled_at: datetime | None = None
    capture_mode: Literal["live", "video"]
    wind_speed_ms: Decimal | None = Field(default=None, ge=-20, le=20, max_digits=4, decimal_places=1)
    temperature_c: Decimal | None = Field(default=None, ge=-5, le=55, max_digits=4, decimal_places=1)
    video_url: str | None = None
    notes: str | None = None


class RaceRead(BaseModel):
    id: uuid.UUID
    suite_event_id: uuid.UUID | None
    regulation_id: uuid.UUID
    category_id: uuid.UUID
    distance_m: int
    stage: str
    heat_number: int | None
    scheduled_at: datetime | None
    capture_mode: str
    status: str
    wind_speed_ms: Decimal | None
    temperature_c: Decimal | None
    video_url: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RaceStatusUpdate(BaseModel):
    status: Literal["draft", "in_progress", "finished"]


class RaceConditionsUpdate(BaseModel):
    wind_speed_ms: Decimal | None = Field(default=None, ge=-20, le=20, max_digits=4, decimal_places=1)
    temperature_c: Decimal | None = Field(default=None, ge=-5, le=55, max_digits=4, decimal_places=1)


class RaceEntryCreate(BaseModel):
    hurdler_id: uuid.UUID
    lane: int = Field(ge=1, le=10)
    bib_number: int | None = Field(default=None, ge=1, le=9999)
    height_m: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=Decimal("2.5"), max_digits=3, decimal_places=2)
    leg_length_m: Decimal | None = Field(default=None, ge=Decimal("0.3"), le=Decimal("1.5"), max_digits=3, decimal_places=2)
    body_weight_kg: Decimal | None = Field(default=None, gt=0, le=250, max_digits=5, decimal_places=2)


class RaceEntryAnthropometryUpdate(BaseModel):
    """Talla, longitud de pierna y peso medidos para esta carrera."""

    height_m: Decimal | None = Field(default=None, ge=Decimal("0.5"), le=Decimal("2.5"), max_digits=3, decimal_places=2)
    leg_length_m: Decimal | None = Field(default=None, ge=Decimal("0.3"), le=Decimal("1.5"), max_digits=3, decimal_places=2)
    body_weight_kg: Decimal | None = Field(default=None, gt=0, le=250, max_digits=5, decimal_places=2)


class RaceEntryRead(BaseModel):
    id: uuid.UUID
    race_id: uuid.UUID
    hurdler_id: uuid.UUID
    hurdler_name: str | None = None
    lane: int
    bib_number: int | None
    status: EntryStatus
    result_type_id: uuid.UUID | None
    height_m: Decimal | None
    leg_length_m: Decimal | None
    body_weight_kg: Decimal | None
    reaction_time_ms: int | None
    finish_time_ms: int | None
    position: int | None
    gap_to_first_ms: int | None
    qualified: bool | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RaceEntryResultUpdate(BaseModel):
    """Resultado: tiempo final (FT) y reacción (RT) si terminó; sin tiempo si fue DNS, DNF o DQ."""

    status: Literal["finished", "dns", "dnf", "dq"]
    finish_time_ms: int | None = Field(default=None, ge=1000, le=300000)
    reaction_time_ms: int | None = Field(default=None, ge=0, le=2000)
    result_type_id: uuid.UUID | None = None
    qualified: bool | None = None

    @model_validator(mode="after")
    def check_time(self):
        if self.status == "finished" and self.finish_time_ms is None:
            raise ValueError("finish_time_ms es obligatorio cuando el estado es finished")
        if self.status != "finished" and self.finish_time_ms is not None:
            raise ValueError("Solo un vallista que terminó (finished) tiene tiempo final")
        return self


class HurdleSplitUpsert(BaseModel):
    """Datos de un punto (valla 1–10, o 11 = tramo final). Solo se modifican los campos enviados; enviar null borra el dato."""

    elapsed_ms: int | None = Field(default=None, ge=1, le=300000)
    clearance_ms: int | None = Field(default=None, ge=1, le=5000)
    steps: int | None = Field(default=None, ge=1, le=60)

    def forbid_meta_fields(self) -> None:
        """El punto 11 (meta) solo admite pasos: el tiempo en meta es el tiempo final de la participación."""
        if self.elapsed_ms is not None or self.clearance_ms is not None:
            raise ValueError(
                "El punto 11 (meta) solo admite pasos: el tiempo en meta es el tiempo final de la participación"
            )


class HurdleSplitRead(BaseModel):
    id: uuid.UUID
    entry_id: uuid.UUID
    point_no: int
    elapsed_ms: int | None
    clearance_ms: int | None
    steps: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RaceIntervalRead(BaseModel):
    kind: Literal["segment", "section"]
    seq: int
    length_m: Decimal
    time_ms: int | None
    speed_ms: Decimal | None
    steps: int | None

    model_config = {"from_attributes": True}


class RaceMetricsRead(BaseModel):
    id: uuid.UUID
    entry_id: uuid.UUID
    v_car_ms: Decimal
    v_max_ms: Decimal | None
    vmax_segment_no: int | None
    vmax_from_m: Decimal | None
    vmax_to_m: Decimal | None
    fatigue_index_pct: Decimal | None
    avg_clearance_ms: int | None
    steps_to_h1: int | None
    steps_final_segment: int | None
    computed_at: datetime
    intervals: list[RaceIntervalRead]
