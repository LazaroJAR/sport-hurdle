"""Esquema hurdles: eventos, categorías, reglamento, tipología de resultado, vallistas, carreras (100/110/400 m vallas), parciales por valla e indicadores."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.db.base import Base

SCHEMA = "hurdles"

# Los tiempos (finales, parciales, reacción, pase de valla) se almacenan en milisegundos enteros.


class SuiteEvent(Base):
    __tablename__ = "suite_events"
    __table_args__ = (
        UniqueConstraint("code", name="uq_hurdles_suite_events_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    country_code: Mapped[str] = mapped_column(String(3), nullable=False, default="CUB")
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    scope: Mapped[str] = mapped_column(String(24), nullable=False, default="national")
    event_kind: Mapped[str] = mapped_column(String(32), nullable=False, default="championship")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Category(Base):
    """Categoría de competencia: sexo y grupo de edad (la distancia se define en cada carrera)."""

    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("code", name="uq_hurdles_categories_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    sex: Mapped[str | None] = mapped_column(String(12), nullable=True)
    age_group: Mapped[str | None] = mapped_column(String(24), nullable=True)  # junior | sub23 | senior | master
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Regulation(Base):
    """Reglamento World Athletics (carriles, tiempo de reacción mínimo para salida válida, etc.)."""

    __tablename__ = "regulations"
    __table_args__ = (
        UniqueConstraint("code", name="uq_hurdles_regulations_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    style: Mapped[str] = mapped_column(String(24), nullable=False, default="wa")
    lanes_count: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    min_reaction_time_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=100)  # < mínimo = salida falsa
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class ResultType(Base):
    """Tipología de resultado especial: DNS (no salió), DNF (no terminó), DQ (descalificado), salida falsa, valla derribada, etc."""

    __tablename__ = "result_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_hurdles_result_types_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(16), nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)


class Hurdler(Base):
    """Vallista. Talla y longitud de pierna son valores base; cada carrera guarda su propia medición."""

    __tablename__ = "hurdlers"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    athlete_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("deportistas.athletes.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    nickname: Mapped[str | None] = mapped_column(String(80), nullable=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    height_m: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    leg_length_m: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    pb_100mh_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pb_110mh_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pb_400mh_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Marcas históricas registradas a mano (previas al sistema). El PB vigente = min(base, mejor carrera finalizada).
    pb_100mh_base_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pb_110mh_base_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pb_400mh_base_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    category: Mapped["Category | None"] = relationship()


class Race(Base):
    """Carrera de vallas: 100 m (femenino), 110 m (masculino) o 400 m. La distancia fija la geometría de las vallas."""

    __tablename__ = "races"
    __table_args__ = (
        CheckConstraint("distance_m IN (100, 110, 400)", name="ck_hurdles_races_distance"),
        Index("ix_hurdles_races_event", "suite_event_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    suite_event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.suite_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    regulation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.regulations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    distance_m: Mapped[int] = mapped_column(Integer, nullable=False)
    stage: Mapped[str] = mapped_column(String(16), nullable=False, default="heat")  # heat | semifinal | final
    heat_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    capture_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    wind_speed_ms: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)  # + a favor, − en contra
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    category: Mapped["Category"] = relationship()


class RaceEntry(Base):
    """Participación de un vallista en una carrera: carril, tiempo final (FT), reacción (RT) y mediciones del día."""

    __tablename__ = "race_entries"
    __table_args__ = (
        UniqueConstraint("race_id", "hurdler_id", name="uq_hurdles_race_entries_race_hurdler"),
        UniqueConstraint("race_id", "lane", name="uq_hurdles_race_entries_race_lane"),
        CheckConstraint("lane BETWEEN 1 AND 10", name="ck_hurdles_race_entries_lane"),
        CheckConstraint("finish_time_ms IS NULL OR finish_time_ms > 0", name="ck_hurdles_race_entries_time"),
        CheckConstraint("reaction_time_ms IS NULL OR reaction_time_ms >= 0", name="ck_hurdles_race_entries_reaction"),
        Index("ix_hurdles_race_entries_hurdler", "hurdler_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    race_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.races.id", ondelete="CASCADE"),
        nullable=False,
    )
    hurdler_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.hurdlers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    lane: Mapped[int] = mapped_column(Integer, nullable=False)
    bib_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="registered")  # registered | finished | dns | dnf | dq
    result_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.result_types.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Mediciones del día de la carrera
    height_m: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    leg_length_m: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    body_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    # Resultado
    reaction_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)  # RT
    finish_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)  # FT
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gap_to_first_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qualified: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    hurdler: Mapped["Hurdler"] = relationship()


class HurdleSplit(Base):
    """Datos medidos en cada punto de la carrera. `point_no` 1–10 = valla H1–H10; 11 = tramo final (H10 → meta).

    Cada campo es independiente y opcional, así se puede cargar lo que haya disponible:
      - elapsed_ms: tiempo acumulado desde el disparo al llegar a la valla (solo 1–10; la meta usa el tiempo final).
      - clearance_ms: tiempo de pase de la valla (Hc1–Hc10).
      - steps: pasos del tramo que termina en este punto (S_H1: salida→H1; S_H2: H1→H2; …; S_Fin: H10→meta).
    """

    __tablename__ = "hurdle_splits"
    __table_args__ = (
        UniqueConstraint("entry_id", "point_no", name="uq_hurdles_hurdle_splits_entry_point"),
        CheckConstraint("point_no BETWEEN 1 AND 11", name="ck_hurdles_hurdle_splits_point"),
        CheckConstraint("elapsed_ms IS NULL OR elapsed_ms > 0", name="ck_hurdles_hurdle_splits_elapsed"),
        CheckConstraint("clearance_ms IS NULL OR clearance_ms > 0", name="ck_hurdles_hurdle_splits_clearance"),
        CheckConstraint("steps IS NULL OR steps > 0", name="ck_hurdles_hurdle_splits_steps"),
        Index("ix_hurdles_hurdle_splits_entry", "entry_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.race_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    point_no: Mapped[int] = mapped_column(Integer, nullable=False)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clearance_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    steps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class RaceInterval(Base):
    """Tramo (`segment` 1–11: salida→H1, H1→H2, …, H10→meta) o sección de 3 tramos (`section` 1–3, solo 400 m vallas).

    Se crea cuando hay al menos el tiempo o los pasos del tramo; tiempo y velocidad quedan nulos si no se puede calcular.
    """

    __tablename__ = "race_intervals"
    __table_args__ = (
        UniqueConstraint("entry_id", "kind", "seq", name="uq_hurdles_race_intervals_entry_kind_seq"),
        Index("ix_hurdles_race_intervals_entry", "entry_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.race_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False)  # segment | section
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    length_m: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)  # T del tramo
    speed_ms: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)  # V = longitud / T
    steps: Mapped[int | None] = mapped_column(Integer, nullable=True)


class RaceMetrics(Base):
    """Indicadores de la carrera. Cada uno se calcula solo si están todos los datos que necesita; si no, queda nulo."""

    __tablename__ = "race_metrics"
    __table_args__ = (
        UniqueConstraint("entry_id", name="uq_hurdles_race_metrics_entry"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{SCHEMA}.race_entries.id", ondelete="CASCADE"),
        nullable=False,
    )
    v_car_ms: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False)  # distancia / FT
    v_max_ms: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), nullable=True)  # mayor velocidad inter-valla
    vmax_segment_no: Mapped[int | None] = mapped_column(Integer, nullable=True)  # tramo de V_max (2 = H1→H2 … 10 = H9→H10)
    vmax_from_m: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    vmax_to_m: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    fatigue_index_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)  # (V_max − V_H10) / V_max × 100
    avg_clearance_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)  # promedio del tiempo de pase de las 10 vallas
    steps_to_h1: Mapped[int | None] = mapped_column(Integer, nullable=True)  # C_PH1
    steps_final_segment: Mapped[int | None] = mapped_column(Integer, nullable=True)  # C_PFin (H10 → meta)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
