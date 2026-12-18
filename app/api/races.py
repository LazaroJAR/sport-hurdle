from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, get_args
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import hurdles_read, hurdles_write
from app.db.session import get_db
from app.models import AthleteMirror
from app.models.hurdles import (
    Category,
    HurdleSplit,
    Hurdler,
    Race,
    RaceEntry,
    RaceInterval,
    RaceMetrics,
    Regulation,
    ResultType,
    SuiteEvent,
)
from app.schemas.hurdles import (
    Distance,
    HurdleSplitRead,
    HurdleSplitUpsert,
    RaceConditionsUpdate,
    RaceCreate,
    RaceEntryAnthropometryUpdate,
    RaceEntryCreate,
    RaceEntryRead,
    RaceEntryResultUpdate,
    RaceIntervalRead,
    RaceMetricsRead,
    RaceRead,
    RaceStatusUpdate,
)
from app.services.hurdles_metrics import POINTS, compute_metrics

router = APIRouter(prefix="/races", tags=["hurdles-carreras"])

PB_ATTR = {100: "pb_100mh_ms", 110: "pb_110mh_ms", 400: "pb_400mh_ms"}
PB_BASE_ATTR = {100: "pb_100mh_base_ms", 110: "pb_110mh_base_ms", 400: "pb_400mh_base_ms"}


# ---------------------------------------------------------------- helpers


def _q(value, places: int) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-places))


async def _get_race(db: AsyncSession, race_id: UUID) -> Race:
    race = await db.get(Race, race_id)
    if not race:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Carrera no encontrada")
    return race


async def _get_entry(db: AsyncSession, race_id: UUID, entry_id: UUID) -> RaceEntry:
    e = await db.get(RaceEntry, entry_id)
    if not e or e.race_id != race_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Participación no encontrada")
    return e


async def _store_metrics(db: AsyncSession, race: Race, entry: RaceEntry, now: datetime) -> None:
    """Calcula y guarda tramos e indicadores. Cada indicador queda nulo si faltan datos; no lanza errores."""
    r = await db.execute(select(HurdleSplit).where(HurdleSplit.entry_id == entry.id))
    res = compute_metrics(
        distance_m=race.distance_m,
        finish_time_ms=entry.finish_time_ms,
        splits=list(r.scalars().all()),
    )

    await db.execute(delete(RaceInterval).where(RaceInterval.entry_id == entry.id))
    for i in res["intervals"]:
        db.add(
            RaceInterval(
                entry_id=entry.id,
                kind=i["kind"],
                seq=i["seq"],
                length_m=_q(i["length_m"], 2),
                time_ms=i["time_ms"],
                speed_ms=_q(i["speed_ms"], 3),
                steps=i["steps"],
            )
        )

    values = {
        "v_car_ms": _q(res["v_car_ms"], 3),
        "v_max_ms": _q(res["v_max_ms"], 3),
        "vmax_segment_no": res["vmax_segment_no"],
        "vmax_from_m": _q(res["vmax_from_m"], 2),
        "vmax_to_m": _q(res["vmax_to_m"], 2),
        "fatigue_index_pct": _q(res["fatigue_index_pct"], 2),
        "avg_clearance_ms": res["avg_clearance_ms"],
        "steps_to_h1": res["steps_to_h1"],
        "steps_final_segment": res["steps_final_segment"],
    }
    m = await db.scalar(select(RaceMetrics).where(RaceMetrics.entry_id == entry.id))
    if m:
        for k, v in values.items():
            setattr(m, k, v)
        m.computed_at = now
    else:
        db.add(RaceMetrics(entry_id=entry.id, **values))


async def _clear_metrics(db: AsyncSession, entry_id: UUID) -> None:
    await db.execute(delete(RaceInterval).where(RaceInterval.entry_id == entry_id))
    await db.execute(delete(RaceMetrics).where(RaceMetrics.entry_id == entry_id))


async def _refresh_metrics(db: AsyncSession, race: Race, entry: RaceEntry, now: datetime) -> None:
    """Recalcula las métricas de una participación con los datos disponibles.

    Sin resultado terminado y tiempo final no hay métricas: se descartan las que hubiera, porque ya no
    corresponden a los datos actuales. Nunca falla.
    """
    if entry.status == "finished" and entry.finish_time_ms is not None:
        await _store_metrics(db, race, entry, now)
    else:
        await _clear_metrics(db, entry.id)


async def _metrics_read(db: AsyncSession, entry_id: UUID) -> RaceMetricsRead | None:
    m = await db.scalar(select(RaceMetrics).where(RaceMetrics.entry_id == entry_id))
    if not m:
        return None
    r = await db.execute(
        select(RaceInterval)
        .where(RaceInterval.entry_id == entry_id)
        .order_by(RaceInterval.kind.desc(), RaceInterval.seq)  # tramos antes que secciones
    )
    return RaceMetricsRead(
        id=m.id,
        entry_id=m.entry_id,
        v_car_ms=m.v_car_ms,
        v_max_ms=m.v_max_ms,
        vmax_segment_no=m.vmax_segment_no,
        vmax_from_m=m.vmax_from_m,
        vmax_to_m=m.vmax_to_m,
        fatigue_index_pct=m.fatigue_index_pct,
        avg_clearance_ms=m.avg_clearance_ms,
        steps_to_h1=m.steps_to_h1,
        steps_final_segment=m.steps_final_segment,
        computed_at=m.computed_at,
        intervals=[RaceIntervalRead.model_validate(i) for i in r.scalars().all()],
    )


async def _entries_read(db: AsyncSession, entries: list[RaceEntry]) -> list[RaceEntryRead]:
    """Convierte participaciones a su schema de lectura incluyendo el nombre del vallista (una sola consulta)."""
    ids = {e.hurdler_id for e in entries}
    names: dict = {}
    if ids:
        rows = await db.execute(
            select(Hurdler.id, AthleteMirror)
            .join(AthleteMirror, AthleteMirror.id == Hurdler.athlete_id)
            .where(Hurdler.id.in_(ids))
        )
        for hid, a in rows.all():
            names[hid] = " ".join(
                p for p in (a.primer_nombre, a.segundo_nombre, a.primer_apellido, a.segundo_apellido) if p
            )
    out = []
    for e in entries:
        item = RaceEntryRead.model_validate(e)
        item.hurdler_name = names.get(e.hurdler_id)
        out.append(item)
    return out


async def _entry_read(db: AsyncSession, e: RaceEntry) -> RaceEntryRead:
    return (await _entries_read(db, [e]))[0]


async def _rank_race(db: AsyncSession, race: Race, now: datetime) -> list[RaceEntry]:
    """Puestos (los tiempos iguales empatan) y diferencia con el primero; con la carrera finalizada, también las marcas personales.

    Las participaciones sin resultado quedan sin puesto. Nunca falla por datos incompletos.
    """
    r = await db.execute(select(RaceEntry).where(RaceEntry.race_id == race.id))
    entries = list(r.scalars().all())

    for e in entries:
        e.position = None
        e.gap_to_first_ms = None
        e.updated_at = now

    ranked = sorted(
        (e for e in entries if e.status == "finished" and e.finish_time_ms is not None),
        key=lambda e: e.finish_time_ms,
    )
    best = ranked[0].finish_time_ms if ranked else None

    prev_time, prev_pos = None, 0
    for idx, e in enumerate(ranked, start=1):
        pos = prev_pos if e.finish_time_ms == prev_time else idx
        e.position = pos
        e.gap_to_first_ms = e.finish_time_ms - best
        prev_time, prev_pos = e.finish_time_ms, pos

    if race.status == "finished":
        await _sync_pb(db, {e.hurdler_id for e in entries}, race.distance_m, now)
    return entries


async def _sync_pb(db: AsyncSession, hurdler_ids: set, distance_m: int, now: datetime) -> None:
    """PB vigente = mínimo entre la marca histórica base y el mejor tiempo en carreras finalizadas.

    Se recalcula desde cero, así que también baja o sube si se corrige un tiempo, se borra una
    participación o la carrera deja de estar finalizada. Nunca borra la marca histórica base.
    """
    if not hurdler_ids:
        return
    await db.flush()
    attr, base_attr = PB_ATTR[distance_m], PB_BASE_ATTR[distance_m]
    rows = await db.execute(
        select(RaceEntry.hurdler_id, func.min(RaceEntry.finish_time_ms))
        .join(Race, Race.id == RaceEntry.race_id)
        .where(
            RaceEntry.hurdler_id.in_(hurdler_ids),
            RaceEntry.status == "finished",
            RaceEntry.finish_time_ms.is_not(None),
            Race.distance_m == distance_m,
            Race.status == "finished",
        )
        .group_by(RaceEntry.hurdler_id)
    )
    best_by = dict(rows.all())
    hr = await db.execute(select(Hurdler).where(Hurdler.id.in_(hurdler_ids)))
    for h in hr.scalars().all():
        candidates = [t for t in (getattr(h, base_attr), best_by.get(h.id)) if t is not None]
        pb = min(candidates) if candidates else None
        if getattr(h, attr) != pb:
            setattr(h, attr, pb)
            h.updated_at = now


async def _recompute_pb(db: AsyncSession, race: Race, now: datetime) -> None:
    """Recalcula el PB de los vallistas de la carrera (se usa al dejar de estar finalizada)."""
    r = await db.execute(select(RaceEntry.hurdler_id).where(RaceEntry.race_id == race.id))
    await _sync_pb(db, set(r.scalars().all()), race.distance_m, now)


async def _finalize_race(db: AsyncSession, race: Race, now: datetime) -> None:
    """Cierre de carrera: ranking, marcas personales y métricas de todas las participaciones.

    Idempotente: volver a marcar la carrera como finalizada recalcula todo. `race.status` ya debe ser "finished".
    """
    for e in await _rank_race(db, race, now):
        await _refresh_metrics(db, race, e, now)


# ---------------------------------------------------------------- carreras


@router.get("", response_model=list[RaceRead])
async def list_races(
    _: Annotated[dict, Depends(hurdles_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
    status_filter: str | None = None,
    suite_event_id: UUID | None = None,
    category_id: UUID | None = None,
    distance_m: int | None = None,
    stage: str | None = None,
):
    q = select(Race).order_by(Race.scheduled_at.desc().nullslast(), Race.created_at.desc())
    if status_filter:
        q = q.where(Race.status == status_filter)
    if suite_event_id:
        q = q.where(Race.suite_event_id == suite_event_id)
    if category_id:
        q = q.where(Race.category_id == category_id)
    if distance_m is not None:
        if distance_m not in get_args(Distance):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "distance_m debe ser 100, 110 o 400")
        q = q.where(Race.distance_m == distance_m)
    if stage:
        q = q.where(Race.stage == stage)
    r = await db.execute(q)
    return list(r.scalars().all())


@router.post("", response_model=RaceRead, status_code=status.HTTP_201_CREATED)
async def create_race(
    body: RaceCreate,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not await db.get(Regulation, body.regulation_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reglamento no encontrado")
    if not await db.get(Category, body.category_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoría no encontrada")
    if body.suite_event_id and not await db.get(SuiteEvent, body.suite_event_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evento no encontrado")

    race = Race(**body.model_dump(), status="draft", updated_at=datetime.now(timezone.utc))
    db.add(race)
    await db.commit()
    await db.refresh(race)
    return race


@router.get("/{race_id}", response_model=RaceRead)
async def get_race(
    race_id: UUID,
    _: Annotated[dict, Depends(hurdles_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await _get_race(db, race_id)


@router.patch("/{race_id}/status", response_model=RaceRead)
async def update_race_status(
    race_id: UUID,
    body: RaceStatusUpdate,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    race = await _get_race(db, race_id)
    now = datetime.now(timezone.utc)
    was_finished = race.status == "finished"
    race.status = body.status
    race.updated_at = now
    if body.status == "finished":
        await _finalize_race(db, race, now)
    elif was_finished:
        await _recompute_pb(db, race, now)
    await db.commit()
    await db.refresh(race)
    return race


@router.patch("/{race_id}/conditions", response_model=RaceRead)
async def update_race_conditions(
    race_id: UUID,
    body: RaceConditionsUpdate,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    race = await _get_race(db, race_id)
    race.wind_speed_ms = body.wind_speed_ms
    race.temperature_c = body.temperature_c
    race.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(race)
    return race


# ---------------------------------------------------------------- participaciones


@router.get("/{race_id}/entries", response_model=list[RaceEntryRead])
async def list_entries(
    race_id: UUID,
    _: Annotated[dict, Depends(hurdles_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _get_race(db, race_id)
    r = await db.execute(select(RaceEntry).where(RaceEntry.race_id == race_id).order_by(RaceEntry.lane))
    return await _entries_read(db, list(r.scalars().all()))


@router.post("/{race_id}/entries", response_model=RaceEntryRead, status_code=status.HTTP_201_CREATED)
async def create_entry(
    race_id: UUID,
    body: RaceEntryCreate,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    race = await _get_race(db, race_id)
    h = await db.get(Hurdler, body.hurdler_id)
    if not h:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vallista no encontrado")
    reg = await db.get(Regulation, race.regulation_id)
    if body.lane > reg.lanes_count:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, f"El reglamento permite {reg.lanes_count} carriles"
        )
    if await db.scalar(select(RaceEntry).where(RaceEntry.race_id == race_id, RaceEntry.hurdler_id == body.hurdler_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "El vallista ya participa en esta carrera")
    if await db.scalar(select(RaceEntry).where(RaceEntry.race_id == race_id, RaceEntry.lane == body.lane)):
        raise HTTPException(status.HTTP_409_CONFLICT, "El carril ya está ocupado")

    data = body.model_dump()
    # Si no se miden el día de la carrera, se toman los valores base del vallista
    data["height_m"] = data["height_m"] if data["height_m"] is not None else h.height_m
    data["leg_length_m"] = data["leg_length_m"] if data["leg_length_m"] is not None else h.leg_length_m

    now = datetime.now(timezone.utc)
    e = RaceEntry(race_id=race_id, **data, status="registered", updated_at=now)
    db.add(e)
    race.updated_at = now
    if race.status == "finished":
        await db.flush()
        await _rank_race(db, race, now)
    await db.commit()
    await db.refresh(e)
    return await _entry_read(db, e)


@router.patch("/{race_id}/entries/{entry_id}/anthropometry", response_model=RaceEntryRead)
async def update_entry_anthropometry(
    race_id: UUID,
    entry_id: UUID,
    body: RaceEntryAnthropometryUpdate,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _get_race(db, race_id)
    e = await _get_entry(db, race_id, entry_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(e, k, v)
    e.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(e)
    return await _entry_read(db, e)


@router.patch("/{race_id}/entries/{entry_id}/result", response_model=RaceEntryRead)
async def update_entry_result(
    race_id: UUID,
    entry_id: UUID,
    body: RaceEntryResultUpdate,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    race = await _get_race(db, race_id)
    e = await _get_entry(db, race_id, entry_id)
    if body.result_type_id and not await db.get(ResultType, body.result_type_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tipo de resultado no encontrado")

    if body.status == "finished":
        reg = await db.get(Regulation, race.regulation_id)
        if body.reaction_time_ms is not None and body.reaction_time_ms < reg.min_reaction_time_ms:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Tiempo de reacción menor a {reg.min_reaction_time_ms} ms: salida falsa; registra el estado dq",
            )
        last = await db.scalar(
            select(HurdleSplit.elapsed_ms)
            .where(HurdleSplit.entry_id == entry_id, HurdleSplit.elapsed_ms.is_not(None))
            .order_by(HurdleSplit.elapsed_ms.desc())
            .limit(1)
        )
        if last is not None and body.finish_time_ms <= last:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "El tiempo final debe ser mayor que el último parcial"
            )

    e.status = body.status
    e.finish_time_ms = body.finish_time_ms
    e.reaction_time_ms = body.reaction_time_ms
    e.result_type_id = body.result_type_id
    if "qualified" in body.model_fields_set:
        e.qualified = body.qualified
    now = datetime.now(timezone.utc)
    e.updated_at = now
    await _rank_race(db, race, now)
    await _refresh_metrics(db, race, e, now)
    await db.commit()
    await db.refresh(e)
    return await _entry_read(db, e)


@router.delete("/{race_id}/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entry(
    race_id: UUID,
    entry_id: UUID,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    race = await _get_race(db, race_id)
    e = await _get_entry(db, race_id, entry_id)
    now = datetime.now(timezone.utc)
    hurdler_id = e.hurdler_id
    await db.delete(e)
    await db.flush()
    await _rank_race(db, race, now)
    if race.status == "finished":
        await _sync_pb(db, {hurdler_id}, race.distance_m, now)
    race.updated_at = now
    await db.commit()
    return None


# ---------------------------------------------------------------- datos por valla


@router.get("/{race_id}/entries/{entry_id}/splits", response_model=list[HurdleSplitRead])
async def list_splits(
    race_id: UUID,
    entry_id: UUID,
    _: Annotated[dict, Depends(hurdles_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _get_race(db, race_id)
    await _get_entry(db, race_id, entry_id)
    r = await db.execute(select(HurdleSplit).where(HurdleSplit.entry_id == entry_id).order_by(HurdleSplit.point_no))
    return list(r.scalars().all())


@router.put("/{race_id}/entries/{entry_id}/splits/{point_no}", response_model=HurdleSplitRead)
async def upsert_split(
    race_id: UUID,
    entry_id: UUID,
    point_no: Annotated[int, Path(ge=1, le=POINTS, description="1–10 = valla H1–H10; 11 = tramo final")],
    body: HurdleSplitUpsert,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Crea o actualiza los datos de una valla. Solo se modifican los campos enviados; null borra el dato."""
    race = await _get_race(db, race_id)
    e = await _get_entry(db, race_id, entry_id)

    if point_no == POINTS:
        try:
            body.forbid_meta_fields()
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))

    if body.elapsed_ms is not None:
        r = await db.execute(
            select(HurdleSplit).where(
                HurdleSplit.entry_id == entry_id,
                HurdleSplit.point_no != point_no,
                HurdleSplit.elapsed_ms.is_not(None),
            )
        )
        for o in r.scalars().all():
            if (o.point_no < point_no and o.elapsed_ms >= body.elapsed_ms) or (
                o.point_no > point_no and o.elapsed_ms <= body.elapsed_ms
            ):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_ENTITY, "Los tiempos acumulados deben crecer con la distancia"
                )
        if e.finish_time_ms is not None and body.elapsed_ms >= e.finish_time_ms:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "El parcial debe ser menor que el tiempo final")

    now = datetime.now(timezone.utc)
    s = await db.scalar(select(HurdleSplit).where(HurdleSplit.entry_id == entry_id, HurdleSplit.point_no == point_no))
    if not s:
        s = HurdleSplit(entry_id=entry_id, point_no=point_no)
        db.add(s)
    for k in body.model_fields_set:
        setattr(s, k, getattr(body, k))
    s.updated_at = now
    await db.flush()
    await _refresh_metrics(db, race, e, now)
    race.updated_at = now
    await db.commit()
    await db.refresh(s)
    return s


@router.delete("/{race_id}/entries/{entry_id}/splits/{point_no}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_split(
    race_id: UUID,
    entry_id: UUID,
    point_no: Annotated[int, Path(ge=1, le=POINTS)],
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    race = await _get_race(db, race_id)
    e = await _get_entry(db, race_id, entry_id)
    s = await db.scalar(select(HurdleSplit).where(HurdleSplit.entry_id == entry_id, HurdleSplit.point_no == point_no))
    if not s:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hay datos registrados en ese punto")
    now = datetime.now(timezone.utc)
    await db.delete(s)
    await db.flush()
    await _refresh_metrics(db, race, e, now)
    race.updated_at = now
    await db.commit()
    return None


# ---------------------------------------------------------------- indicadores


@router.get("/{race_id}/entries/{entry_id}/metrics", response_model=RaceMetricsRead)
async def get_metrics(
    race_id: UUID,
    entry_id: UUID,
    _: Annotated[dict, Depends(hurdles_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    await _get_race(db, race_id)
    await _get_entry(db, race_id, entry_id)
    m = await _metrics_read(db, entry_id)
    if not m:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Los indicadores aún no han sido calculados")
    return m


@router.post("/{race_id}/entries/{entry_id}/metrics", response_model=RaceMetricsRead)
async def compute_entry_metrics(
    race_id: UUID,
    entry_id: UUID,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Fuerza el cálculo de tramos e indicadores con los datos disponibles; exige tiempo final."""
    race = await _get_race(db, race_id)
    e = await _get_entry(db, race_id, entry_id)
    if e.status != "finished" or e.finish_time_ms is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "El vallista debe tener tiempo final registrado")
    await _store_metrics(db, race, e, datetime.now(timezone.utc))
    await db.commit()
    return await _metrics_read(db, entry_id)
