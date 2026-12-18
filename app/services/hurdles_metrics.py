"""Cálculo de los indicadores de carreras de vallas (100 m fem., 110 m masc. y 400 m) a partir de los datos por valla.

Funciones puras, sin acceso a BD y sin lanzar errores por datos incompletos: cada indicador se calcula solo
si están todos los datos que necesita; si no, vale None.

Geometría (salida→H1 / entre vallas / H10→meta), en metros:
  110 m masc.: 13.72 / 9.14 / 14.02      100 m fem.: 13.00 / 8.50 / 10.50      400 m: 45.00 / 35.00 / 40.00

Puntos: 1–10 = vallas H1–H10; 11 = meta. Tramos (seq): 1 salida→H1, 2 H1→H2, …, 10 H9→H10, 11 H10→meta.

  T_tramo = tiempo acumulado en la valla − tiempo acumulado en la anterior (tramo 1: desde el disparo; tramo 11: FT − H10)
  V_tramo = longitud del tramo / T_tramo
  V_car   = distancia / FT
  V_max   = mayor V entre los 9 tramos inter-valla (2–10);  H_Vmax = ese tramo
  IF      = (V_max − V_H10) / V_max × 100   (V_H10 = velocidad del tramo H9→H10)
  Efectividad técnica = promedio del tiempo de pase de las 10 vallas
  400 m: secciones de 3 tramos inter-valla (2–4, 5–7, 8–10), 105 m cada una:  T_S = suma de tiempos;  V_S = 105 / T_S
"""

HURDLE_LAYOUT = {
    100: (13.00, 8.50, 10.50),
    110: (13.72, 9.14, 14.02),
    400: (45.00, 35.00, 40.00),
}
HURDLES = 10
POINTS = HURDLES + 1  # 11 = meta
SECTIONS_400 = {1: (2, 3, 4), 2: (5, 6, 7), 3: (8, 9, 10)}


def _layout(distance_m: int) -> tuple[float, float, float]:
    if distance_m not in HURDLE_LAYOUT:
        raise ValueError("Distancia no soportada (100, 110 o 400 m)")
    return HURDLE_LAYOUT[distance_m]


def segment_length_m(distance_m: int, seq: int) -> float:
    first, between, last = _layout(distance_m)
    return first if seq == 1 else last if seq == POINTS else between


def hurdle_position_m(distance_m: int, hurdle_no: int) -> float:
    first, between, _ = _layout(distance_m)
    return first + (hurdle_no - 1) * between


def _speed(length_m: float, time_ms: int) -> float:
    return length_m / (time_ms / 1000)


def compute_metrics(*, distance_m: int, finish_time_ms: int, splits) -> dict:
    """`splits`: objetos con `point_no`, `elapsed_ms`, `clearance_ms` y `steps` (cualquiera puede ser None)."""
    first, between, _ = _layout(distance_m)

    elapsed: dict[int, int] = {POINTS: int(finish_time_ms)}
    clearance: dict[int, int] = {}
    steps: dict[int, int] = {}
    for s in splits:
        k = int(s.point_no)
        if s.elapsed_ms and 1 <= k <= HURDLES:
            elapsed[k] = int(s.elapsed_ms)
        if s.clearance_ms and 1 <= k <= HURDLES:
            clearance[k] = int(s.clearance_ms)
        if s.steps:
            steps[k] = int(s.steps)

    def seg_time(seq: int) -> int | None:
        if seq == 1:
            return elapsed.get(1)
        a, b = elapsed.get(seq - 1), elapsed.get(seq)
        return b - a if a is not None and b is not None and b > a else None

    times = {seq: seg_time(seq) for seq in range(1, POINTS + 1)}

    intervals: list[dict] = []
    for seq in range(1, POINTS + 1):
        t, st = times[seq], steps.get(seq)
        if t is None and st is None:
            continue
        length = segment_length_m(distance_m, seq)
        intervals.append(
            {
                "kind": "segment",
                "seq": seq,
                "length_m": length,
                "time_ms": t,
                "speed_ms": _speed(length, t) if t else None,
                "steps": st,
            }
        )

    if distance_m == 400:
        for no, segs in SECTIONS_400.items():
            t = sum(times[x] for x in segs) if all(times[x] is not None for x in segs) else None
            st = sum(steps[x] for x in segs) if all(x in steps for x in segs) else None
            if t is None and st is None:
                continue
            length = 3 * between
            intervals.append(
                {
                    "kind": "section",
                    "seq": no,
                    "length_m": length,
                    "time_ms": t,
                    "speed_ms": _speed(length, t) if t else None,
                    "steps": st,
                }
            )

    v_max = vmax_seg = vmax_from = vmax_to = fatigue = None
    inter = {seq: _speed(between, times[seq]) for seq in range(2, HURDLES + 1) if times[seq]}
    if len(inter) == HURDLES - 1:  # los 9 tramos inter-valla
        vmax_seg = max(inter, key=inter.get)
        v_max = inter[vmax_seg]
        vmax_from = hurdle_position_m(distance_m, vmax_seg - 1)
        vmax_to = hurdle_position_m(distance_m, vmax_seg)
        fatigue = (v_max - inter[HURDLES]) / v_max * 100

    avg_clearance = round(sum(clearance.values()) / HURDLES) if len(clearance) == HURDLES else None

    return {
        "intervals": intervals,
        "v_car_ms": _speed(distance_m, finish_time_ms),
        "v_max_ms": v_max,
        "vmax_segment_no": vmax_seg,
        "vmax_from_m": vmax_from,
        "vmax_to_m": vmax_to,
        "fatigue_index_pct": fatigue,
        "avg_clearance_ms": avg_clearance,
        "steps_to_h1": steps.get(1),
        "steps_final_segment": steps.get(POINTS),
    }
