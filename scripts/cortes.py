"""rea-virals · cortes finos: as unidades que a decupagem e os takes usam.

O rea-video só vê um jump cut quando muda >= 17% do quadro. Num talking head (mesma câmera, mesma pessoa) muda
3–9% (medido em 2026-12-03 em 10 cortes de um vídeo de 45 s) e o vídeo inteiro vira 1 corte. Este script:
  1. acha esses jump cuts dentro dos cortes do rea-video que têm rosto: com as caixas de texto do OCR fora da conta,
     o quadro do corte muda >= JUMP_MIN e é um pico isolado (os quadros a ±JUMP_SIDE_S mudam menos de JUMP_PEAK dele);
  2. divide as unidades que não cabem num take do Flow (--max-take, 10 s: mais longas, ou com mais fala do que o Omni
     diz nesse tempo) no melhor ponto da fala (fim de frase > pontuação > vírgula > maior pausa), pelas palavras do
     transcript.json (AssemblyAI, tempo de cada palavra);
  3. tira de cada unidade a folha de 4 quadros, o 1º quadro e o melhor quadro para o Look (nítido, rosto de frente,
     menos texto por cima).
Grava <out>/cortes.json e <out>/cortes/. O build.py passa a usar estas unidades no lugar dos cortes do rea-video.

Roda com o Python do rea-video (numpy, opencv e o detector de rosto dele):
  PY="$(sed -n '1s/^#!//p' "$(command -v rea-video)")"
  "$PY" scripts/cortes.py <out> [--video <arquivo>] [--max-take 10]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402

try:
    from rea_video import faces as rv_faces
except ImportError:  # sem o rea-video, o melhor quadro sai só por nitidez e texto
    rv_faces = None
try:
    from rea_video.media import frame_times
except ImportError:
    frame_times = None

VERSION = 1
THUMB_W = 96            # mesma miniatura do detector do rea-video
TEXT_PAD = 0.015        # folga em volta da caixa do OCR (fração da tela)
JUMP_MIN = 0.025        # fração dos pixels (fora do texto) que muda no quadro do corte
JUMP_PEAK = 0.6         # o quadro mais forte a ±JUMP_SIDE_S muda menos que isto do pico (0,55–0,65: mesmo resultado
                        # nos 2 vídeos medidos; 0,5 perdeu um corte real com a mão em movimento logo antes)
JUMP_SIDE_S = 0.12
EDGE_S = 0.3            # nenhum corte achado tão perto do início/fim de um corte do rea-video
MIN_UNIT_S = 0.5
FACE_SHOT = 0.4         # só procura jump cut em corte com rosto (face_presence do rea-video)
MAX_TAKE_S = 10.0       # Omni 1.2 em Âncora (OMNI_FL_MAX_SECONDS no ugc-factory)
MIN_TAKE_S = 3.0
LOOK_STEP_S = 0.2
SHEET_CELL = 240


TIME_SLACK = 0.3   # o tempo das caixas do OCR erra (medido: "good news" em 105,50–105,60 s, na tela até ~106 s)
BAND_MAX = 0.4     # faixa de legenda mais alta que isto (legendas espalhadas): volta à máscara por tempo


def text_boxes(b: dict) -> tuple[tuple[float, float, float, float] | None, list, list]:
    """(faixa, caixas). faixa = a área onde as legendas aparecem no vídeo todo, com uma linha de folga: o OCR perde
    legendas e erra o tempo delas, então a faixa fica fora da conta sempre (medido em 2026-12-03: com a máscara por
    tempo, 2 falsos em 31 cortes; com a faixa, 0). caixas = (t0, t1, bbox) dos outros textos por cima (títulos,
    rótulos), que entram só quando estão na tela. todas = (t0, t1, bbox) de todos os textos, para pontuar o Look."""
    cues = [c for c in (b.get("packaging") or {}).get("text_cues") or []
            if isinstance(c, dict) and isinstance(c.get("bbox"), list) and len(c["bbox"]) == 4 and not c.get("part_of_picture")]
    subs = [c for c in cues if c.get("kind") == "subtitle"]
    band = None
    if subs:
        lh = float(np.median([c["bbox"][3] for c in subs]))
        y0 = max(0.0, min(c["bbox"][1] for c in subs) - lh)
        y1 = min(1.0, max(c["bbox"][1] + c["bbox"][3] for c in subs) + 0.5 * lh)
        if y1 - y0 <= BAND_MAX:
            band = (0.0, y0, 1.0, y1 - y0)
    every = [(float(c.get("t0") or 0), float(c.get("t1") or 0), tuple(float(v) for v in c["bbox"])) for c in cues]
    boxes = [x for x, c in zip(every, cues) if band is None or c.get("kind") != "subtitle"]
    return band, boxes, every


def _active(boxes, ta: float, tb: float):
    return [bb for t0, t1, bb in boxes if t0 - TIME_SLACK <= tb and t1 + TIME_SLACK >= ta]


def _mask(shape, bbs) -> np.ndarray:
    h, w = shape
    m = np.ones((h, w), bool)
    for x, y, bw, bh in bbs:
        x0, y0 = int(max(0.0, x - TEXT_PAD) * w), int(max(0.0, y - TEXT_PAD) * h)
        x1, y1 = int(np.ceil(min(1.0, x + bw + TEXT_PAD) * w)), int(np.ceil(min(1.0, y + bh + TEXT_PAD) * h))
        m[y0:y1, x0:x1] = False
    return m


def change_signal(video: Path, band, boxes) -> tuple[np.ndarray, np.ndarray, float]:
    """Por quadro: fração dos pixels da miniatura que mudou desde o anterior, com o texto do OCR fora da conta."""
    fixed = [band] if band else []
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        sys.exit(f"não consegui abrir o vídeo: {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    ch, prev, i = [], None, 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        h, w = fr.shape[:2]
        g = cv2.cvtColor(cv2.resize(fr, (THUMB_W, max(2, round(h * THUMB_W / w))), interpolation=cv2.INTER_AREA),
                         cv2.COLOR_BGR2GRAY).astype(np.float32)
        if prev is None:
            ch.append(0.0)
        else:
            m = _mask(g.shape, fixed + _active(boxes, (i - 1) / fps, i / fps))
            if m.mean() < 0.3:
                ch.append(0.0)  # quase tudo é texto: não dá para medir a imagem
            else:
                thr = max(6.0, 0.35 * float(min(g[m].std(), prev[m].std())))
                ch.append(float((np.abs(g - prev)[m] > thr).mean()))
        prev, i = g, i + 1
    cap.release()
    ch = np.array(ch)
    times = frame_times(str(video), len(ch), fps) if frame_times else None
    return ch, (times if times is not None else np.arange(len(ch)) / fps), fps


def find_jumps(ch: np.ndarray, times: np.ndarray, t0: float, t1: float, fps: float) -> list[int]:
    """Quadros (índices) de jump cut dentro de [t0, t1]: mudança >= JUMP_MIN e pico isolado."""
    k = max(2, round(JUMP_SIDE_S * fps))
    hits: list[int] = []
    for i in range(1, len(ch)):
        t = float(times[i])
        if t < t0 + EDGE_S or t > t1 - EDGE_S or ch[i] < JUMP_MIN:
            continue
        nb = np.concatenate([ch[max(1, i - k):i], ch[i + 1:i + 1 + k]])
        if nb.size and float(nb.max()) > JUMP_PEAK * float(ch[i]):
            continue
        if hits and t - float(times[hits[-1]]) < MIN_UNIT_S:
            if ch[i] > ch[hits[-1]]:
                hits[-1] = i
            continue
        hits.append(i)
    return hits


def _cut_at(a: dict, nxt: dict) -> float:
    # a fala começa um pouco antes do tempo DTW (medido: "I'm" na legenda em 32,87 s, DTW 32,98 s)
    return max(float(a["t"]) + 0.05, float(nxt["t"]) - 0.15)


def split_point(words: list[dict], lo: float, hi: float) -> tuple[float, str] | None:
    """Melhor lugar para dividir a fala entre lo e hi: antes da palavra que vem depois de um fim de frase, de ;/: ou
    de vírgula; sem pontuação (a transcrição às vezes não põe), na maior pausa, medida entre os tempos DTW de duas palavras
    (medido em 2026-12-03: pausas de frase 0,50–0,68 s, palavras seguidas 0,08–0,36 s)."""
    best = None
    for a, nxt in zip(words, words[1:]):
        t = _cut_at(a, nxt)
        if not lo < t <= hi:
            continue
        end = a["word"].rstrip()[-1:]
        rank, why = (3, "fim de frase") if end in ".?!" else (2, "pontuação") if end in ";:" else (1, "vírgula") if end == "," else (0, "pausa")
        key = (rank, float(nxt["t"]) - float(a["t"]))
        if best is None or key > best[0]:
            best = (key, t, why if rank else f"pausa de {key[1]:.2f} s")
    return (best[1], best[2]) if best else None


def speech_s(n_words: int) -> float:
    """Quanto tempo de take o Omni 1.2 precisa para dizer n palavras (a conta do Roteiro do ugc-factory)."""
    return build.IDLE_S + n_words / build.WORDS_PER_S


def split_long(units: list[dict], words: list[dict], max_take: float) -> list[dict]:
    """Divide toda unidade que não cabe num take: mais longa que max_take ou com mais fala do que o Omni diz em
    max_take. Cada pedaço fica com >= MIN_TAKE_S."""
    cap = int((max_take - build.IDLE_S) * build.WORDS_PER_S)  # palavras que cabem num take
    out = []
    for u in units:
        cur = dict(u)
        while True:
            inside = [w for w in words if cur["start"] <= float(w["t"]) < cur["end"]]
            if cur["end"] - cur["start"] <= max_take and speech_s(len(inside)) <= max_take:
                break
            lo, hi = cur["start"] + MIN_TAKE_S, min(cur["start"] + max_take, cur["end"] - MIN_TAKE_S)
            if len(inside) > cap:
                hi = min(hi, _cut_at(inside[cap - 1], inside[cap]))
            if hi <= lo:
                break  # shortcut: fala rápida demais num pedaço curto fica inteira (o relatório marca), não vira take < 3 s
            sp = split_point(inside, lo, hi) or (hi, "sem fala" if not inside else "no meio da fala")
            out.append({**cur, "end": round(sp[0], 3)})
            cur = {**cur, "start": round(sp[0], 3), "kind": "split", "split_on": sp[1], "signal": None}
        out.append(cur)
    return out


def _look_score(fr: np.ndarray, bbs) -> dict:
    h, w = fr.shape[:2]
    small = cv2.resize(fr, (360, max(2, round(h * 360 / w))), interpolation=cv2.INTER_AREA)
    sharp = float(cv2.Laplacian(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    face, frontal = 0.0, 0.0
    if rv_faces is not None:
        fs = rv_faces.detect(small)
        if fs:
            face = min(1.0, float(fs[0]["score"]))
            lm = fs[0].get("landmarks")
            if lm:
                eyes = abs(lm[0][0] - lm[1][0]) + 1e-6
                yaw = abs(lm[2][0] - (lm[0][0] + lm[1][0]) / 2) / eyes  # 0 de frente, ~0.5 de perfil
                frontal = max(0.0, 1.0 - 2.0 * yaw)
    text = min(1.0, sum(bw * bh for _, _, bw, bh in bbs))
    return {"sharp": sharp, "face": face, "frontal": frontal, "text": text}


def _pick_look(cands: list[tuple[float, dict, np.ndarray]]) -> tuple[float, dict, np.ndarray]:
    top = max(c[1]["sharp"] for c in cands) or 1.0
    use_face = rv_faces is not None

    def score(c):
        s = c[1]
        person = 0.3 + 0.7 * s["face"] * s["frontal"] if use_face else 1.0
        return (s["sharp"] / top) * person * (1.0 - min(0.9, 4.0 * s["text"]))

    return max(cands, key=score)


def _sheet(frames: list[np.ndarray]) -> np.ndarray:
    cells = []
    for fr in frames:
        h, w = fr.shape[:2]
        cells.append(cv2.resize(fr, (SHEET_CELL, round(h * SHEET_CELL / w)), interpolation=cv2.INTER_AREA))
    return np.hstack(cells)


def frames_pass(video: Path, units: list[dict], times: np.ndarray, boxes, dest: Path) -> None:
    """Uma leitura do vídeo: folha de 4 quadros, 1º quadro e melhor quadro (Look) de cada unidade."""
    dest.mkdir(parents=True, exist_ok=True)
    n = len(times)

    def idx(t: float) -> int:
        return int(min(n - 1, max(0, np.searchsorted(times, t))))

    want: dict[int, list[tuple[int, str]]] = {}
    for k, u in enumerate(units):
        a, z = float(u["start"]), float(u["end"])
        d = z - a
        want.setdefault(idx(a + min(0.05, d / 4)), []).append((k, "first"))
        for q in (0.125, 0.375, 0.625, 0.875):
            want.setdefault(idx(a + d * q), []).append((k, "sheet"))
        t = a + min(0.15, d / 4)
        while t < z - min(0.15, d / 4):
            want.setdefault(idx(t), []).append((k, "look"))
            t += LOOK_STEP_S
    sheets: dict[int, list[np.ndarray]] = {}
    cands: dict[int, list] = {}
    cap = cv2.VideoCapture(str(video))
    i = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        for k, what in want.get(i, []):
            name = f"c{units[k]['index']:03d}"
            if what == "first":
                cv2.imwrite(str(dest / f"{name}_first.jpg"), fr, [cv2.IMWRITE_JPEG_QUALITY, 88])
                units[k]["first"] = f"cortes/{name}_first.jpg"
            elif what == "sheet":
                sheets.setdefault(k, []).append(fr)
                if len(sheets[k]) == 4:
                    cv2.imwrite(str(dest / f"{name}.jpg"), _sheet(sheets.pop(k)), [cv2.IMWRITE_JPEG_QUALITY, 82])
                    units[k]["sheet"] = f"cortes/{name}.jpg"
            else:
                t = float(times[i])
                cands.setdefault(k, []).append((t, _look_score(fr, _active(boxes, t, t)), fr.copy()))
        done = [k for k in cands if float(times[i]) >= float(units[k]["end"])]
        for k in done:
            _save_look(units[k], cands.pop(k), boxes, dest)
        i += 1
    cap.release()
    for k in list(cands):
        _save_look(units[k], cands.pop(k), boxes, dest)


def _save_look(u: dict, cands: list, boxes, dest: Path) -> None:
    t, s, fr = _pick_look(cands)
    name = f"c{u['index']:03d}_look.jpg"
    cv2.imwrite(str(dest / name), fr, [cv2.IMWRITE_JPEG_QUALITY, 92])
    u.update({"look": f"cortes/{name}", "look_t": round(t, 2), "look_face": bool(s["face"] >= 0.6),
              "look_text": bool(_active(boxes, t, t))})


def run(out: Path, video: Path | None, max_take: float) -> dict:
    b = build._load(out / "breakdown.json")
    video = video or Path((b.get("source") or {}).get("path") or "")
    if not video.is_file():
        sys.exit(f"vídeo não encontrado ({video}); passe --video <arquivo>")
    band, boxes, every = text_boxes(b)
    ch, times, fps = change_signal(video, band, boxes)
    words = build.whisper_words(out)
    units = []
    for r in b["shots"]:
        a, z = float(r["start"]), float(r["end"])
        cuts = []
        if float((r.get("features") or {}).get("face_presence") or 0) >= FACE_SHOT:
            cuts = find_jumps(ch, times, a, z, fps)
        edges = [(a, str(r.get("transition_in") or "cut"), None)] + [
            (round(float(times[i]), 3), "jump_inferred", round(float(ch[i]), 3)) for i in cuts]
        for (s0, kind, sig), (s1, _, _) in zip(edges, edges[1:] + [(z, None, None)]):
            units.append({"start": s0, "end": round(s1, 3), "shot": r["index"], "kind": kind, "signal": sig})
    units = split_long(units, words, max_take)
    for k, u in enumerate(units, 1):
        u["index"] = k
        u["duration"] = round(u["end"] - u["start"], 3)
    frames_pass(video, units, times, every, out / "cortes")
    data = {
        "version": VERSION,
        "video": str(video),
        "shots": len(b["shots"]),
        "duration": float(b["shots"][-1]["end"]),
        "params": {"jump_min": JUMP_MIN, "jump_peak": JUMP_PEAK, "jump_side_s": JUMP_SIDE_S, "max_take_s": max_take,
                   "face_shot": FACE_SHOT, "words": len(words)},
        "units": units,
    }
    (out / "cortes.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    out_dir = Path(args[0]).expanduser().resolve()
    vid = Path(args[args.index("--video") + 1]).expanduser() if "--video" in args else None
    mt = float(args[args.index("--max-take") + 1]) if "--max-take" in args else MAX_TAKE_S
    d = run(out_dir, vid, mt)
    U = d["units"]
    kinds = {k: sum(1 for u in U if u["kind"] == k) for k in ("jump_inferred", "split")}
    print(f"{len(U)} unidades · {d['shots']} cortes do rea-video · {kinds['jump_inferred']} jump cuts achados · "
          f"{kinds['split']} divisões para caber em {mt:g} s")
    for u in U:
        extra = f" sinal {u['signal']}" if u.get("signal") else (f" ({u['split_on']})" if u.get("split_on") else "")
        print(f"  {u['index']:>3} {u['start']:7.2f}–{u['end']:7.2f}  {u['duration']:5.2f}s  corte rv {u['shot']:>2}  "
              f"{u['kind']}{extra}  look {u.get('look_t')}s{' (texto)' if u.get('look_text') else ''}")
