from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import hurdles_read, hurdles_write
from app.db.session import get_db
from app.models import AthleteMirror, Category, Hurdler
from app.schemas.hurdles import HurdlerDeportistaCreate, HurdlerRead

router = APIRouter(prefix="/hurdlers", tags=["hurdles-vallistas"])


def _nombre_completo(a: AthleteMirror) -> str:
    parts = [a.primer_nombre, a.segundo_nombre, a.primer_apellido, a.segundo_apellido]
    return " ".join(p for p in parts if p)


def _to_read(h: Hurdler, a: AthleteMirror) -> HurdlerRead:
    return HurdlerRead(
        id=h.id,
        athlete_id=h.athlete_id,
        nickname=h.nickname,
        category_id=h.category_id,
        height_m=h.height_m,
        leg_length_m=h.leg_length_m,
        pb_100mh_ms=h.pb_100mh_ms,
        pb_110mh_ms=h.pb_110mh_ms,
        pb_400mh_ms=h.pb_400mh_ms,
        active=h.active,
        primer_nombre=a.primer_nombre,
        primer_apellido=a.primer_apellido,
        segundo_nombre=a.segundo_nombre,
        segundo_apellido=a.segundo_apellido,
        nombre_completo=_nombre_completo(a),
        documento_identidad=a.documento_identidad,
    )


@router.get("", response_model=list[HurdlerRead])
async def list_hurdlers(
    _: Annotated[dict, Depends(hurdles_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
    solo_activos: bool = True,
    buscar: str | None = None,
    category_id: UUID | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    q = select(Hurdler, AthleteMirror).join(AthleteMirror, Hurdler.athlete_id == AthleteMirror.id)
    if solo_activos:
        q = q.where(Hurdler.active.is_(True), AthleteMirror.activo.is_(True))
    if category_id:
        q = q.where(Hurdler.category_id == category_id)
    if buscar and buscar.strip():
        pat = f"%{buscar.strip()}%"
        q = q.where(
            or_(
                AthleteMirror.primer_nombre.ilike(pat),
                AthleteMirror.primer_apellido.ilike(pat),
                AthleteMirror.documento_identidad.ilike(pat),
            )
        )
    q = q.order_by(AthleteMirror.primer_apellido, AthleteMirror.primer_nombre).offset(skip).limit(limit)
    r = await db.execute(q)
    return [_to_read(h, a) for h, a in r.all()]


@router.post("", response_model=HurdlerRead, status_code=status.HTTP_201_CREATED)
async def create_hurdler_with_athlete(
    body: HurdlerDeportistaCreate,
    _: Annotated[dict, Depends(hurdles_write)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    documento = body.documento_identidad.strip() if body.documento_identidad else ""
    documento = documento or None
    if documento:
        ex = await db.scalar(
            select(AthleteMirror).where(AthleteMirror.documento_identidad == documento)
        )
        if ex:
            raise HTTPException(status.HTTP_409_CONFLICT, "Documento ya registrado como deportista")

    if body.category_id and not await db.get(Category, body.category_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoría no encontrada")

    now = datetime.now(timezone.utc)
    athlete = AthleteMirror(
        primer_nombre=body.primer_nombre.strip(),
        segundo_nombre=body.segundo_nombre.strip() if body.segundo_nombre else None,
        primer_apellido=body.primer_apellido.strip(),
        segundo_apellido=body.segundo_apellido.strip() if body.segundo_apellido else None,
        fecha_nacimiento=body.fecha_nacimiento,
        sexo=str(body.sexo).lower().strip(),
        lateralidad=body.lateralidad,
        documento_identidad=documento,
        deporte_principal="hurdles",
        notas=body.notas,
        activo=True,
        updated_at=now,
    )
    db.add(athlete)
    await db.flush()

    h = Hurdler(
        athlete_id=athlete.id,
        nickname=body.nickname.strip() if body.nickname else None,
        category_id=body.category_id,
        height_m=body.height_m,
        leg_length_m=body.leg_length_m,
        pb_100mh_ms=body.pb_100mh_ms,
        pb_110mh_ms=body.pb_110mh_ms,
        pb_400mh_ms=body.pb_400mh_ms,
        pb_100mh_base_ms=body.pb_100mh_ms,
        pb_110mh_base_ms=body.pb_110mh_ms,
        pb_400mh_base_ms=body.pb_400mh_ms,
        active=True,
        updated_at=now,
    )
    db.add(h)
    await db.commit()
    await db.refresh(athlete)
    await db.refresh(h)
    return _to_read(h, athlete)


@router.get("/{hurdler_id}", response_model=HurdlerRead)
async def get_hurdler(
    hurdler_id: UUID,
    _: Annotated[dict, Depends(hurdles_read)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    r = await db.execute(
        select(Hurdler, AthleteMirror)
        .join(AthleteMirror, Hurdler.athlete_id == AthleteMirror.id)
        .where(Hurdler.id == hurdler_id)
    )
    row = r.one_or_none()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vallista no encontrado")
    h, a = row
    return _to_read(h, a)
