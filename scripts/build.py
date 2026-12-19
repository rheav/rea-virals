"""rea-virals: medidas, brief e relatório de um destrinche.

Uma pasta de destrinche (<out>) tem:
  breakdown.json        saída do `rea-video decompose` (medições por corte, som e embalagem)
  shots/                quadros do rea-video (shot_NNN.jpg, shot_NNN_first.jpg)
  packaging/            legendas, overlays e recortes de stickers/PiP (quando detectados)
  transcript.json       scripts/transcrever.py (AssemblyAI; formato do whisper-cli -ojf, tempo de cada palavra)
  cortes.json, cortes/  unidades de `scripts/cortes.py` (jump cuts achados + divisões em takes) e seus quadros
  decup/base.json       análise geral (partes, câmera, elenco, cenários…), escrita pelo agente
  decup/[A-Z].json      decupagem corte a corte, um arquivo por trecho

Sem cortes.json, as unidades são os cortes do rea-video.

Uso:
  python3 build.py medidas <out> [--trechos 4] [--json]   números + trechos (--json grava <out>/medidas.json)
  python3 build.py brief <out> [--trechos 4]              grava <out>/decup/brief.md com cortes e falas preenchidos
  python3 build.py relatorio <out>                        monta <out>/relatorio.html e <out>/takes.json
  python3 build.py brief <out> --ate 6.0                  só o hook: brief só com os cortes até 6,0 s
  python3 build.py hook <out> [--ate 6.0]                 grava <out>/hook/hook.json e corta hook/original.mp4 (o vídeo do hook)
  python3 build.py hook <out> --montar t1.mp4 t2.mp4 …    apara e junta os takes gerados → hook/hook.mp4 + comparação
  python3 build.py comparar <out> <video> [--ate S]       lado a lado com o original → <out>/comparar/
  (o relatorio grava também <out>/eventos.json + eventos/evNN.png: o que aparece por cima, preso na frase da fala)
"""
from __future__ import annotations

import base64
from collections import Counter
import json
import math
import os
import re
import shutil
import statistics as st
import subprocess
import sys
import tempfile
from pathlib import Path

TEMPLATE = Path(__file__).with_name("template.html")
REGIMES = ("travada", "deriva", "acao", "imagem")

TRANS_PT = {
    "start": "início",
    "cut": "corte seco",
    "jump": "jump cut",
    "jump_inferred": "jump cut (achado)",
    "split": "divisão (take)",
    "flash": "flash",
    "fade": "fade",
    "dissolve": "fusão",
    "wipe": "wipe",
    "mg_transition": "troca gráfica",
}
MOVE_PT = {"push-in": "aproxima", "pull-out": "afasta", "pan / track": "pan/segue"}
SUPPORT_PT = {"fixed": "fixa", "moving": "em movimento", "handheld": "na mão", "mixed": "mista"}
SFX_PT = {
    "whoosh": "whoosh",
    "pop": "pop",
    "ding": "ding",
    "click": "clique",
    "impact": "impacto",
    "typing": "digitação",
    "hit": "batida",
}
ANIM_PT = {
    "cut": "corte seco",
    "pop": "pop (escala)",
    "fade": "fade",
    "slide": "desliza",
    "reveal": "palavra/letra",
    "cut_out": "some seco",
    "pop_out": "encolhe",
    "fade_out": "fade out",
    "slide_out": "desliza fora",
}
BAND_PT = {"top": "topo", "middle": "centro", "bottom": "base"}
CUE_KIND_PT = {
    "subtitle": "legenda",
    "huazi": "texto destaque",
    "title": "título",
    "label": "rótulo",
    "counter": "contador",
    "animated_sticker": "sticker/GIF animado",
    "static_sticker": "sticker/imagem estática",
    "pip": "picture-in-picture",
}
SETUP_PT = {
    "outdoor_backlit": "externa em contraluz",
    "outdoor_sun": "sol direto (luz dura)",
    "outdoor_soft": "externa suave (nublado / sombra aberta)",
    "low_key": "low-key (sujeito iluminado, fundo escuro)",
    "high_key": "high-key (tudo claro, quase sem sombra)",
    "colored_ambient": "luz colorida / RGB / neon",
    "product_still": "estúdio / produto em fundo limpo",
    "ambient_low_light": "noite / baixa luz ambiente",
    "back_lit": "contraluz (fundo mais claro que o sujeito)",
    "soft_front": "frontal suave (luz chapada)",
    "key_fill": "principal a 45° + preenchimento",
    "side_light": "luz lateral marcada",
}
KEY_SIDE_PT = {"left": "esquerda", "right": "direita"}
GRADE_LOOK_PT = {
    "natural": "natural (próximo às cores originais)",
    "teal-orange cinematic": "teal-orange cinematográfico (sombras azuladas, altas luzes quentes)",
    "airy Japanese-style": "claro e arejado (baixa saturação, pretos levantados)",
    "vintage film": "filme retrô (pretos levantados, quente)",
    "dark and desaturated": "escuro e dessaturado (cinematográfico)",
    "vivid, high saturation": "vibrante, alta saturação",
    "black and white": "preto e branco",
}
MAX_STICKER_BYTES = 60_000


def regime(r: dict) -> str:
    """Como a câmera se mexe neste corte, pelo movimento que o rea-video mediu."""
    f = r.get("features") or {}
    cam, pan, zoom = f.get("camera"), f.get("pan_px_per_s") or 0, f.get("zoom_per_s") or 0
    if cam == "planar_zoom_pan":
        return "imagem"
    if cam in ("static", "static_with_subject_motion"):
        return "travada"
    if pan > 20 or abs(zoom) > 0.03 or cam == "handheld_like":
        return "acao"
    return "deriva"


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def video_path(b: dict, out: Path) -> Path | None:
    """O vídeo original. O rea-video novo grava só o nome em source.path e guarda o caminho local em
    $REA_VIDEO_HOME/sources.json (chave sha256_head, ou nome:duração); sem ele, procura ao lado do pacote."""
    src = b.get("source") or {}
    p = str(src.get("path") or "")
    if not p:
        return None
    if Path(p).is_absolute():
        return Path(p)
    key = str(src.get("sha256_head") or f"{src.get('filename')}:{src.get('duration')}")
    f = Path(os.getenv("REA_VIDEO_HOME", str(Path.home() / ".rea-video"))).expanduser() / "sources.json"
    try:
        known = json.loads(f.read_text(encoding="utf-8")).get(key) if f.is_file() else None
    except (OSError, ValueError):
        known = None
    root = Path(out).resolve()
    for c in ([Path(known)] if known else []) + [root / p, root.parent / p]:
        if c.is_file():
            return c
    return Path(p)


def _wmode(pairs):
    acc = Counter()
    for v, w in pairs:
        if v is not None:
            acc[v] += w or 0.001
    return acc.most_common(1)[0][0] if acc else None


def _wmedian(pairs):
    pairs = sorted((float(v), float(w or 0.001)) for v, w in pairs)
    half, run = sum(w for _, w in pairs) / 2, 0.0
    for v, w in pairs:
        run += w
        if run >= half:
            return v
    return None


def aspects_top(b: dict) -> dict:
    """Os aspectos do vídeo inteiro. O rea-video novo só resume luz, câmera, plano e cor de cortes filmados de verdade
    (num vídeo de IA em modo "match" o resumo vem vazio), mas mede cada corte: aí o resumo sai dos cortes, ponderado
    pela duração, no mesmo formato."""
    top = b.get("aspects") or {}
    if top.get("lighting") or top.get("grade") or top.get("framing"):
        return top
    shots = b.get("shots") or []

    def per(key):
        return [(((r.get("aspects") or {}).get(key) or {}), float(r.get("duration") or 0)) for r in shots
                if ((r.get("aspects") or {}).get(key) or {}).get("measured")]

    def summary(rs, part):
        keys = {k for a, _ in rs for k in (a.get(part) or {})}
        d = {}
        for k in keys:
            vals = [((a.get(part) or {}).get(k), w) for a, w in rs if (a.get(part) or {}).get(k) is not None]
            if vals and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v, _ in vals):
                d[k] = round(_wmedian(vals), 3)
            elif vals and all(isinstance(v, (str, bool)) for v, _ in vals):
                d[k] = _wmode(vals)
        return d

    def shares(rs, k):
        tot = sum(w for _, w in rs) or 1
        acc = Counter()
        for a, w in rs:
            v = (a.get("measured") or {}).get(k)
            if v:
                acc[v] += w
        return {v: round(w / tot, 3) for v, w in acc.most_common()}

    out = dict(top)
    lt = per("lighting")
    if lt:
        m, r = summary(lt, "measured"), summary(lt, "result")
        out["lighting"] = {"result": {"setup": r.get("setup")}, "measured": m, "words": r,
                           "setup": {"key": r.get("setup"), "name": r.get("setup_name")}}
    gr = per("grade")
    if gr:
        r = summary(gr, "result")
        look = str(r.get("look") or "")
        out["grade"] = {"result": {"look": look.split(" (")[0] if look.split(" (")[0] in GRADE_LOOK_PT else look},
                        "measured": summary(gr, "measured"), "words": r}
    fr = per("framing")
    if fr:
        out["framing"] = {"result": summary(fr, "result"), "shot_sizes": shares(fr, "shot_size")}
    cam = per("camera")
    if cam:
        out["camera"] = {"result": summary(cam, "result"), "support_shares": shares(cam, "support")}
    return out


# A conta do Roteiro do ugc-factory para o Omni 1.2 Flash (scriptCut em web/src/lib/flow/models.ts): ritmo rápido de
# 3 palavras/s, 1,7 s do take sem fala, duração livre de 3 a 10 s em Âncora (OMNI_FL_MAX_SECONDS).
WORDS_PER_S = 3.0
IDLE_S = 1.7
TAKE_MIN_S, TAKE_MAX_S = 3, 10


def whisper_words(out: Path) -> list[dict]:
    """Palavras de <out>/transcript.json (formato do whisper-cli -ojf; o transcrever.py grava assim): {word, t, start,
    end}. `t` é onde a palavra começa (`t_dtw`) e cai para o início do token sem ele. Mesma regra do parseWhisperDtw do
    ugc-factory: pontuação solta gruda na palavra anterior."""
    p = out / "transcript.json"
    if not p.is_file():
        return []
    words: list[dict] = []
    for seg in _load(p).get("transcription") or []:
        for tk in seg.get("tokens") or []:
            text = str(tk.get("text") or "")
            trimmed = text.strip()
            if not trimmed or (trimmed.startswith("[") and trimmed.endswith("]")):
                continue
            off = tk.get("offsets") or {}
            a, z = float(off.get("from") or 0) / 1000, float(off.get("to") or 0) / 1000
            dtw = tk.get("t_dtw")
            at = dtw / 100 if isinstance(dtw, (int, float)) and dtw >= 0 else a
            punct = not any(ch.isalnum() for ch in trimmed)
            if not words or (text.startswith(" ") and not punct):
                words.append({"word": trimmed, "t": round(at, 3), "start": a, "end": z})
            else:
                words[-1]["word"] += trimmed
                if not punct:
                    words[-1]["end"] = z
    return words


def unit_words(u: dict, words: list[dict]) -> list[dict]:
    """As palavras que começam dentro da unidade (pelo tempo DTW, com 50 ms de folga para trás)."""
    return [w for w in words if u["start"] - 0.05 <= float(w["t"]) < u["end"] - 0.05]


def units(out: Path, b: dict) -> list[dict]:
    """As unidades da decupagem: as de cortes.json (jump cuts achados + divisões) ou os cortes do rea-video.
    Cada uma tem index/start/end/duration (como um corte do breakdown), shot (o corte do rea-video que a contém),
    kind e os quadros (sheet, first, look)."""
    S = b.get("shots") or []
    p = out / "cortes.json"
    if p.is_file():
        c = _load(p)
        if c.get("shots") != len(S) or abs(float(c.get("duration") or 0) - float(S[-1]["end"])) > 0.05:
            sys.exit("cortes.json é de outra rodada do rea-video: rode scripts/cortes.py de novo")
        U = [dict(u) for u in c["units"]]
    else:
        U = [{"index": r["index"], "start": r["start"], "end": r["end"], "duration": r["duration"], "shot": r["index"],
              "kind": str(r.get("transition_in") or "cut"),
              "sheet": f"shots/shot_{r['index']:03d}.jpg", "first": f"shots/shot_{r['index']:03d}_first.jpg"} for r in S]
    for u in U:
        u["layers"] = S[u["shot"] - 1].get("layers")  # só em memória: o fallback de texto queimado sem OCR
    return U


def trechos(shots: list[dict], n: int) -> list[list[int]]:
    """Divide os cortes em n trechos de duração parecida (cortes inteiros, em ordem)."""
    total = shots[-1]["end"] - shots[0]["start"]
    out, cur, acc = [], [], 0.0
    for r in shots:
        cur.append(r["index"])
        acc += r["duration"]
        if len(out) < n - 1 and acc >= total * (len(out) + 1) / n:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def _rng(vals, fmt="{:.2f}") -> str:
    vals = [v for v in vals if v is not None and v != 0]
    if not vals:
        return "—"
    return f"{fmt.format(min(vals))}–{fmt.format(max(vals))} (mediana {fmt.format(st.median(vals))})"


def _rng_signed(vals, fmt="{:.1f}") -> str:
    vals = [v for v in vals if v is not None]
    if not vals:
        return "—"
    return f"{fmt.format(min(vals))}–{fmt.format(max(vals))} (mediana {fmt.format(st.median(vals))})"


def _overlay_cues(b: dict) -> list[dict]:
    pack = b.get("packaging") or {}
    return [
        c for c in (pack.get("text_cues") or [])
        if isinstance(c, dict) and c.get("kind") != "scene" and not c.get("part_of_picture")
    ]


def _shot_has_frame_overlay(r: dict, cues: list[dict]) -> bool:
    """True when burned-in text overlaps the first or last frame of the shot (reference risk in Flow)."""
    t0, t1 = float(r.get("start") or 0), float(r.get("end") or 0)
    if cues:
        for c in cues:
            c0, c1 = float(c.get("t0") or 0), float(c.get("t1") or 0)
            if (c0 <= t0 + 0.35 and c1 >= t0) or (c0 <= t1 and c1 >= t1 - 0.35):
                return True
        return False
    for layer in r.get("layers") or []:
        if isinstance(layer, dict) and layer.get("kind") in ("subtitle", "title", "huazi", "label"):
            return True
    return False


def _format_anchor(anchor: dict | None) -> str:
    if not isinstance(anchor, dict) or not anchor.get("text"):
        return ""
    rel_map = {"during": "durante", "before": "antes de", "after": "depois de"}
    rel = rel_map.get(anchor.get("rel"), anchor.get("rel") or "em")
    dt = anchor.get("dt")
    dt_s = f"{float(dt):.1f}s " if isinstance(dt, (int, float)) else ""
    line = str(anchor.get("text") or "").replace("/", " ").strip()
    return f'{dt_s}{rel} "{line[:48]}"'.strip()


def _inline_sticker(out: Path | None, rel: str | None) -> str | None:
    if not out or not rel:
        return None
    p = (out / rel).resolve()
    try:
        p.relative_to(out.resolve())
    except ValueError:
        return None
    if not p.is_file() or p.stat().st_size > MAX_STICKER_BYTES:
        return None
    mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _sfx_list(b: dict) -> list[dict]:
    """Collect anchored / synced SFX candidates first, then salient ones, deduplicated by timestamp."""
    out: list[dict] = []
    seen_t: list[float] = []

    def add(item: dict, on_text: str, anchored: bool) -> None:
        t = item.get("t")
        if not isinstance(t, (int, float)):
            return
        tf = round(float(t), 2)
        if any(abs(tf - prev) < 0.12 for prev in seen_t):
            return
        seen_t.append(tf)
        kind = str(item.get("type") or "hit")
        out.append({
            "t": tf,
            "type": SFX_PT.get(kind, kind),
            "on": on_text,
            "anchored": anchored,
            "confidence": str(item.get("confidence") or "low"),
        })

    pack = b.get("packaging") or {}
    for e in pack.get("sfx_anchored") or []:
        if isinstance(e, dict):
            add(e, str(e.get("anchor") or "evento visual"), True)

    merged = (b.get("audio_plan") or {}).get("sfx_merged") or []
    for e in merged:
        if not isinstance(e, dict):
            continue
        on = e.get("on") or {}
        on_what = str(on.get("what") or e.get("anchor") or ("corte" if e.get("sync_with_visual") else ""))
        if on_what == "cut":
            on_what = "corte"
        if on_what:
            add(e, on_what, bool(on_what))

    out.sort(key=lambda x: x["t"])
    return out


def extract_measured(b: dict, out: Path | None = None, U: list[dict] | None = None) -> dict:
    """Extrai do breakdown.json tudo o que o rea-video já mediu de graça (câmera, luz, cor, som, edição, embalagem).
    `U` = as unidades (units()); sem ela, o texto queimado é conferido nos cortes do rea-video."""
    shots = b.get("shots") or []
    vc = b.get("video_context") or {}
    prov = b.get("provenance") or {}
    asp_top = aspects_top(b)
    audio = b.get("audio") or {}
    per_clip = b.get("per_clip_audio") or {}
    sources = b.get("sound_sources") or {}
    pack = b.get("packaging") or {}
    glob = b.get("global_layers") or {}

    cues = _overlay_cues(b)
    shots_with_overlay = [r["index"] for r in (U or shots) if _shot_has_frame_overlay(r, cues)]

    # --- Contexto do arquivo ---
    transcoded = {
        "yes": bool(vc.get("transcoded")),
        "platforms": [str(p) for p in (vc.get("platform") or []) if p],
        "native30": bool(vc.get("native30")),
    }
    provenance = {}
    if prov.get("aigc"):
        provenance["aigc"] = prov["aigc"]
    if prov.get("hints"):
        provenance["hints"] = prov["hints"]

    # --- Luz e cor (aspectos medidos pelo rea-video) ---
    lt = asp_top.get("lighting") or {}
    lt_m = lt.get("measured") or {}
    lt_w = lt.get("words") or {}
    lt_setup = lt.get("setup") or {}
    gr = asp_top.get("grade") or {}
    gr_m = gr.get("measured") or {}
    gr_w = gr.get("words") or {}
    cam_top = asp_top.get("camera") or {}

    setup_key = lt_setup.get("key") or (lt.get("result") or {}).get("setup")
    setup_label = SETUP_PT.get(setup_key, lt_setup.get("name") or setup_key or "")

    key_dir = ""
    if lt_m.get("ratio") is not None:
        r_val = float(lt_m["ratio"])
        side = KEY_SIDE_PT.get(lt_m.get("key_side"), "")
        if r_val < 1.35:
            key_dir = "frontal (lados equilibrados)"
        elif r_val < 2.5:
            key_dir = f"3/4 frontal pela {side}" if side else "3/4 frontal"
        else:
            key_dir = f"lateral pela {side}" if side else "lateral"
    tb = lt_m.get("top_bottom")
    vert = ""
    if isinstance(tb, (int, float)):
        vert = "de baixo" if tb < 0.85 else ("de cima" if tb > 1.35 else "na altura do sujeito")

    tr = lt_m.get("transition")
    quality = ""
    if isinstance(tr, (int, float)):
        quality = "suave" if tr >= 0.32 else ("dura" if tr <= 0.16 else "média-suave")
    elif lt_m.get("ratio") is not None and float(lt_m["ratio"]) < 1.35:
        quality = "suave (sem sombra marcada)"

    blur = lt_m.get("bg_blur")
    depth = ""
    if isinstance(blur, (int, float)):
        depth = (
            "fundo bem desfocado (pouca profundidade)"
            if blur < 0.45
            else ("fundo levemente suave" if blur < 0.8 else "fundo nítido")
        )

    sep = ""
    if isinstance(lt_m.get("subject_luma"), (int, float)) and isinstance(lt_m.get("bg_luma"), (int, float)):
        diff = float(lt_m["subject_luma"]) - float(lt_m["bg_luma"])
        sep = (
            "sujeito mais claro que o fundo"
            if diff > 25
            else ("fundo mais claro que o sujeito (contraluz)" if diff < -25 else "sujeito e fundo no mesmo nível")
        )

    raw_look = str((gr.get("result") or {}).get("look") or gr_w.get("look") or "")
    grade_look = GRADE_LOOK_PT.get(raw_look, gr_w.get("look") or raw_look or None)
    light_grade = {
        "setup_key": setup_key or None,
        "setup": setup_label or None,
        "key_direction": key_dir or None,
        "vertical": vert or None,
        "quality": quality or None,
        "depth": depth or None,
        "bg_blur": round(float(blur), 2) if isinstance(blur, (int, float)) else None,
        "separation": sep or None,
        "low_light": bool(lt_w.get("low_light")),
        "mixed_color": bool(lt_w.get("mixed_color")),
        "point_lights": int(lt_w.get("point_lights") or 0),
        "grade_look": grade_look,
        "shadow_b": round(float(gr_m["shadow_b"]), 1) if isinstance(gr_m.get("shadow_b"), (int, float)) else None,
        "highlight_b": round(float(gr_m["highlight_b"]), 1) if isinstance(gr_m.get("highlight_b"), (int, float)) else None,
        "support_shares": {
            SUPPORT_PT.get(k, k): round(float(v), 2)
            for k, v in (cam_top.get("support_shares") or {}).items()
            if isinstance(v, (int, float)) and v >= 0.01
        },
    }

    # --- Edição & ritmo ---
    ed = asp_top.get("editing") or {}
    trans_counts = Counter(
        str(u["kind"]) for u in U if u["kind"] != "start"
    ) if U else Counter(
        str(r.get("transition_in") or "cut")
        for r in shots
        if (r.get("transition_in") or "cut") != "start"
    )
    editing = {
        "transitions": {TRANS_PT.get(k, k): v for k, v in trans_counts.most_common()},
        "positions": ed.get("positions"),
        "jump_cuts": ed.get("jump_cuts"),
        "punch_ins": ed.get("punch_ins"),
        "cuts_in_pauses": ed.get("cuts_in_pauses"),
        "insert_share": ed.get("insert_share"),
        "beat_synced": bool(audio.get("beat_synced_edit") or ed.get("beat_synced")),
        "cuts_on_beat_ratio": audio.get("cuts_on_beat_ratio"),
        "cuts_on_beat_chance": audio.get("cuts_on_beat_chance"),
    }

    # --- Som, música & SFX ---
    voice = audio.get("voice") or {}
    music = audio.get("music") or {}
    sfx_raw = audio.get("sfx") or {}
    sfx_events = _sfx_list(b)
    key_info = music.get("key") or {}
    key_str = f"{key_info['tonic']} {key_info['mode']}" if key_info.get("tonic") and key_info.get("mode") else None

    audio_out = {
        "has_audio": bool(audio.get("has_audio")),
        "rms_dbfs": audio.get("rms_dbfs"),
        "peak_dbfs": audio.get("peak_dbfs"),
        "silence_ratio": audio.get("silence_ratio"),
        "per_clip_resets": per_clip.get("resets_at_cuts"),
        "at_cuts_db": per_clip.get("at_cuts_db"),
        "within_shots_db": per_clip.get("within_shots_db"),
        "voice_present": bool(voice.get("present")),
        "voice_ratio": voice.get("ratio"),
        "voice_style": voice.get("style"),
        "voice_f0_hz": voice.get("f0_median_hz"),
        "voice_gender_hint": voice.get("gender_hint"),
        "music_present": bool(music.get("present")),
        "music_ratio": music.get("ratio"),
        "music_segments": music.get("segments") or [],
        "bpm": None if music.get("no_beat") else music.get("tempo_bpm"),
        "bpm_alt": music.get("tempo_alternatives") or [],
        "no_beat": bool(music.get("no_beat")),
        "key": key_str,
        "section_changes": (music.get("section_changes") or [])[:8],
        "music_ending": (sources.get("music") or {}).get("ending"),
        "sfx_count": sfx_raw.get("count") or len(sfx_events),
        "sfx_types": {SFX_PT.get(k, k): v for k, v in (sfx_raw.get("types") or {}).items()},
        "sfx_anchored": sfx_events[:25],
    }

    # --- Embalagem / Overlays (packaging/) ---
    def _box_hex(st_c: dict) -> str | None:
        bc = st_c.get("box_color")
        if isinstance(bc, str) and bc.startswith("#"):
            return bc
        bx = st_c.get("box")
        return bx if isinstance(bx, str) and bx.startswith("#") else None

    sub_cues = [c for c in cues if c.get("kind") == "subtitle"]
    subtitle_style = None
    if sub_cues:
        min_occ = max(1, int(len(sub_cues) * 0.2)) if len(sub_cues) >= 5 else 1
        fills = Counter((c.get("style") or {}).get("fill") for c in sub_cues if isinstance((c.get("style") or {}).get("fill"), str))
        strokes = Counter((c.get("style") or {}).get("stroke") for c in sub_cues if isinstance((c.get("style") or {}).get("stroke"), str))
        boxes = Counter(_box_hex(c.get("style") or {}) for c in sub_cues if _box_hex(c.get("style") or {}))
        highs = Counter((c.get("style") or {}).get("highlight") for c in sub_cues if isinstance((c.get("style") or {}).get("highlight"), str))
        bands = Counter(c.get("band") for c in sub_cues if c.get("band"))
        anims = Counter((c.get("anim_in") or {}).get("kind") for c in sub_cues if (c.get("anim_in") or {}).get("kind"))
        lhs = [float(c["line_h"]) for c in sub_cues if isinstance(c.get("line_h"), (int, float))]
        top_if = lambda cnt: cnt.most_common(1)[0][0] if cnt and cnt.most_common(1)[0][1] >= min_occ else None
        subtitle_style = {
            "count": len(sub_cues),
            "fill": fills.most_common(1)[0][0] if fills else None,
            "stroke": top_if(strokes),
            "box": top_if(boxes),
            "highlight": top_if(highs),
            "band": BAND_PT.get(bands.most_common(1)[0][0], bands.most_common(1)[0][0]) if bands else None,
            "line_h_pct": round(st.median(lhs) * 100, 1) if lhs else None,
            "anims": [f"{ANIM_PT.get(k, k)}×{v}" for k, v in anims.most_common(4)],
        }

    overlays = []
    for c in sorted((x for x in cues if x.get("kind") != "subtitle"), key=lambda x: float(x.get("t0") or 0))[:25]:
        st_c = c.get("style") or {}
        anim_k = (c.get("anim_in") or {}).get("kind")
        overlays.append({
            "t0": round(float(c.get("t0") or 0), 2),
            "t1": round(float(c.get("t1") or 0), 2),
            "kind": CUE_KIND_PT.get(c.get("kind"), str(c.get("kind") or "texto")),
            "text": str(c.get("text") or "").replace("/", " ").strip()[:60],
            "fill": st_c.get("fill") if isinstance(st_c.get("fill"), str) else None,
            "stroke": st_c.get("stroke") if isinstance(st_c.get("stroke"), str) else None,
            "box": _box_hex(st_c),
            "band": BAND_PT.get(c.get("band"), c.get("band")),
            "anim": ANIM_PT.get(anim_k, anim_k) if anim_k else None,
            "follows": bool(c.get("follows")),
            "anchor": _format_anchor(c.get("anchor")) or None,
        })

    stickers = []
    for st_item in (pack.get("stickers") or []):
        if not isinstance(st_item, dict) or st_item.get("in_picture"):
            continue
        stickers.append({
            "id": str(st_item.get("id") or ""),
            "t0": round(float(st_item.get("t0") or 0), 2),
            "t1": round(float(st_item.get("t1") or 0), 2),
            "kind": CUE_KIND_PT.get(st_item.get("kind"), str(st_item.get("kind") or "sticker")),
            "crosses_cut": bool(st_item.get("crosses_cut")),
            "confidence": str(st_item.get("confidence") or ""),
            "image": st_item.get("image"),
            "data_uri": _inline_sticker(out, st_item.get("image")) if len(stickers) < 12 else None,
            "anchor": _format_anchor(st_item.get("anchor")) or None,
        })

    anchors = []
    for c in cues:
        a_txt = _format_anchor(c.get("anchor"))
        if a_txt:
            anchors.append({
                "t": round(float(c.get("t0") or 0), 2),
                "kind": CUE_KIND_PT.get(c.get("kind"), str(c.get("kind") or "texto")),
                "label": str(c.get("text") or "").replace("/", " ").strip()[:48],
                "where": a_txt,
            })
    for st_item in stickers:
        if st_item.get("anchor"):
            anchors.append({
                "t": st_item["t0"],
                "kind": st_item["kind"],
                "label": st_item["id"] or st_item["kind"],
                "where": st_item["anchor"],
            })
    anchors.sort(key=lambda x: x["t"])

    frozen = float(glob.get("frozen_ratio") or 0)
    g_boxes = glob.get("boxes") or []
    global_layers = {"frozen_ratio": round(frozen, 3), "boxes": len(g_boxes)} if (frozen > 0.02 or g_boxes) else None

    packaging_out = {
        "summary": [str(s) for s in (pack.get("summary_zh") or []) if s],
        "subtitle_style": subtitle_style,
        "overlays": overlays,
        "stickers": stickers,
        "anchors": anchors[:30],
        "global_layers": global_layers,
        "shots_with_overlay": shots_with_overlay,
        "files": pack.get("files") or {},
    }

    return {
        "transcoded": transcoded,
        "provenance": provenance,
        "light_grade": light_grade,
        "editing": editing,
        "audio": audio_out,
        "packaging": packaging_out,
    }


def medidas(out: Path, n: int = 4, as_json: bool = False) -> str:
    b = _load(out / "breakdown.json")
    S = b["shots"]
    U = units(out, b)
    dur = S[-1]["end"]
    m = extract_measured(b, U=U)
    overlay_set = set(m["packaging"]["shots_with_overlay"])

    L = [f"{len(U)} cortes · {dur:.1f} s · {len(U) / dur * 60:.1f} cortes/min · {dur / len(U):.1f} s por corte", ""]
    if (out / "cortes.json").is_file():
        nj = sum(1 for u in U if u["kind"] == "jump_inferred")
        ns = sum(1 for u in U if u["kind"] == "split")
        L[-1:] = [f"(rea-video: {len(S)} cortes · rea-virals achou {nj} jump cut(s) e dividiu {ns} vez(es) para caber num take)", ""]

    # Arquivo & recompressão
    if m["transcoded"]["yes"]:
        plats = ", ".join(m["transcoded"]["platforms"]) or "plataforma"
        L.append(
            f"AVISO recompressão de plataforma: SIM ({plats}) — noise_sigma e dureza de sombra ficam degradados; "
            f"não usar 'sem grão' como prova de IA (nativo 30fps: {'sim' if m['transcoded']['native30'] else 'não'})"
        )
    else:
        L.append(f"recompressão de plataforma: não detectada (nativo 30fps: {'sim' if m['transcoded']['native30'] else 'não'})")
    if m["provenance"]:
        L.append("metadados: " + json.dumps(m["provenance"], ensure_ascii=False))
    L.append("")

    # Tabela por corte
    L.append(" n    início   dur  regime   pan/s  zoom/s  trans              mov        rosto  txt  plano")
    rows = []
    for u in U:
        r = S[u["shot"] - 1]
        f = r.get("features") or {}
        a = r.get("aspects") or {}
        size = (a.get("framing", {}).get("measured", {}) or {}).get("shot_size", "")
        tr = TRANS_PT.get(u["kind"], u["kind"])
        mv_code = (a.get("camera", {}).get("measured", {}) or {}).get("move") or ""
        mv = MOVE_PT.get(mv_code, mv_code) or "-"
        rosto = "sim" if (f.get("face_presence") or 0) >= 0.4 else "-"
        txt = "sim" if u["index"] in overlay_set else "-"
        rows.append({"n": u["index"], "t0": u["start"], "t1": u["end"], "dur": u["duration"], "shot_rv": u["shot"],
                     "kind": u["kind"], "regime": regime(r), "face": rosto == "sim", "overlay": txt == "sim",
                     "look": u.get("look"), "look_t": u.get("look_t")})
        L.append(
            f"{u['index']:>2} {u['start']:>8.2f} {u['duration']:>5.1f}  {regime(r):<8} "
            f"{f.get('pan_px_per_s') or 0:>6.1f} {f.get('zoom_per_s') or 0:>7.3f}  "
            f"{tr:<18} {mv:<10} {rosto:<5}  {txt:<3}  {size}"
        )
    L.append("")

    # Regimes & planos
    for g in REGIMES:
        sel = [u for u in U if regime(S[u["shot"] - 1]) == g]
        L.append(f"regime {g:<8} {len(sel):>2} cortes  {sum(u['duration'] for u in sel):5.1f} s  cortes {[u['index'] for u in sel]}")
    sizes = (aspects_top(b).get("framing", {}) or {}).get("shot_sizes") or {}
    if sizes:
        L.append("tamanho do plano: " + " · ".join(f"{k} {v:.0%}" for k, v in sorted(sizes.items(), key=lambda kv: -kv[1])))
    if m["light_grade"]["support_shares"]:
        L.append("suporte de câmera: " + " · ".join(f"{k} {v:.0%}" for k, v in m["light_grade"]["support_shares"].items()))

    # Câmera, luz e cor
    asp = [r.get("aspects") or {} for r in S]
    L.append("tremor (shake): " + _rng([(a.get("camera", {}).get("measured", {}) or {}).get("shake") for a in asp]))
    L.append("ruído (noise_sigma): " + _rng([(r.get("features") or {}).get("noise_sigma") for r in S]))
    L.append("contraste de luz (ratio): " + _rng([(a.get("lighting", {}).get("measured", {}) or {}).get("ratio") for a in asp]))
    L.append("calor (warmth, >0 = quente): " + _rng_signed([(a.get("lighting", {}).get("measured", {}) or {}).get("warmth") for a in asp], "{:.1f}"))
    lg = m["light_grade"]
    lt_bits = [x for x in (
        f"setup {lg['setup']}" if lg["setup"] else "",
        f"direção {lg['key_direction']}" if lg["key_direction"] else "",
        lg["vertical"] or "",
        f"dureza {lg['quality']}" if lg["quality"] else "",
    ) if x]
    if lt_bits:
        L.append("luz (medido): " + " · ".join(lt_bits))
    depth_bits = [x for x in (
        f"{lg['depth']} (bg_blur {lg['bg_blur']})" if lg["depth"] and lg["bg_blur"] is not None else (lg["depth"] or ""),
        lg["separation"] or "",
        "luz mista (sujeito/fundo)" if lg["mixed_color"] else "",
        f"luzes pontuais no fundo ({lg['point_lights']})" if lg["point_lights"] else "",
        "baixa luz" if lg["low_light"] else "",
    ) if x]
    if depth_bits:
        L.append("profundidade e separação: " + " · ".join(depth_bits))
    for k in ("sat", "contrast", "black", "white"):
        L.append(f"cor {k}: " + _rng([(a.get("grade", {}).get("measured", {}) or {}).get(k) for a in asp], "{:.2f}" if k in ("sat", "contrast") else "{:.0f}"))
    if lg["grade_look"]:
        split_s = (
            f" · split-toning shadow_b={lg['shadow_b']} / highlight_b={lg['highlight_b']}"
            if lg["shadow_b"] is not None and lg["highlight_b"] is not None
            else ""
        )
        L.append(f"cor look (medido): {lg['grade_look']}{split_s}")
    p24 = [r["index"] for r in S if (r.get("features") or {}).get("dup_period") == 5]
    L.append(f"cadência 24→30 (dup_period 5): {p24 or 'nenhum corte'}")

    # Edição & ritmo
    ed = m["editing"]
    L.append("")
    L.append("--- Edição e ritmo ---")
    if ed["transitions"]:
        L.append("transições: " + " · ".join(f"{k}×{v}" for k, v in ed["transitions"].items()))
    ed_bits = []
    if ed["positions"] is not None:
        ed_bits.append(f"{ed['positions']} posição(ões) de câmera")
    if ed["jump_cuts"]:
        ed_bits.append(f"{ed['jump_cuts']} jump cut(s)")
    if ed["punch_ins"]:
        ed_bits.append(f"{ed['punch_ins']} punch-in(s)")
    if ed["cuts_in_pauses"] is not None:
        ed_bits.append(f"{ed['cuts_in_pauses']:.0%} dos cortes nas pausas da fala")
    if ed["insert_share"] is not None and ed["positions"] is not None:
        ed_bits.append(f"inserts/B-roll {ed['insert_share']:.0%}")
    if ed_bits:
        L.append("montagem: " + " · ".join(ed_bits))
    if ed["cuts_on_beat_ratio"] is not None:
        chance = f" (acaso {ed['cuts_on_beat_chance']:.0%})" if ed["cuts_on_beat_chance"] is not None else ""
        flag = " → CORTE NA BATIDA" if ed["beat_synced"] else ""
        L.append(f"corte na batida: {ed['cuts_on_beat_ratio']:.0%}{chance}{flag}")

    # Som, música & SFX
    au = m["audio"]
    L.append("")
    L.append("--- Som, música e SFX ---")
    if not au["has_audio"]:
        L.append("áudio: sem trilha de áudio")
    else:
        if au["rms_dbfs"] is not None:
            L.append(f"nível: {au['rms_dbfs']} dBFS (pico {au['peak_dbfs']} dBFS)")
        if au["per_clip_resets"] is not None:
            modo = (
                "RESETA nos cortes (áudio nativo por clipe / som direto)"
                if au["per_clip_resets"]
                else "CONTÍNUO entre cortes (VO / trilha montada por cima)"
            )
            L.append(f"áudio por corte (medido): {modo} — variação nos cortes {au['at_cuts_db']} dB vs dentro do plano {au['within_shots_db']} dB")
        if au["voice_present"]:
            v_bits = [f"{(au['voice_ratio'] or 0):.0%} da duração"]
            if au["voice_style"]:
                v_bits.append(f"estilo {au['voice_style']}")
            if au["voice_f0_hz"]:
                v_bits.append(f"tom ~{au['voice_f0_hz']} Hz ({au['voice_gender_hint'] or '?'})")
            L.append("voz: " + " · ".join(v_bits))
        else:
            L.append("voz: ausente / mínima")
        if au["music_present"] or au["music_segments"]:
            segs = ", ".join(f"{a:.1f}–{z:.1f}s" for a, z in au["music_segments"][:8])
            mu_bits = [
                f"{'presente' if au['music_present'] else 'trechos pontuais'} ({(au['music_ratio'] or 0):.0%})"
                + (f" [{segs}]" if segs else "")
            ]
            if au["bpm"]:
                alt = f" (ou {'/'.join(str(x) for x in au['bpm_alt'])})" if au["bpm_alt"] else ""
                mu_bits.append(f"{au['bpm']} BPM{alt}")
            elif au["no_beat"]:
                mu_bits.append("sem batida marcada")
            if au["key"]:
                mu_bits.append(f"tom {au['key']}")
            if au["section_changes"]:
                mu_bits.append("viradas em " + ", ".join(f"{t}s" for t in au["section_changes"]))
            if au["music_ending"]:
                mu_bits.append(f"final: {au['music_ending']}")
            L.append("música: " + " · ".join(mu_bits))
        else:
            L.append("música: sem trilha contínua detectada")
        if au["sfx_count"] or au["sfx_anchored"]:
            types_s = " · ".join(f"{k}×{v}" for k, v in au["sfx_types"].items())
            L.append(f"SFX (candidatos de sinal — confirmar pelo ouvido): {au['sfx_count']} no total" + (f" ({types_s})" if types_s else ""))
            for e in au["sfx_anchored"][:15]:
                L.append(f"  - {e['t']:>5.2f}s  {e['type']:<10} em: {e['on']} [{e['confidence']}]")
        else:
            L.append("SFX: nenhum transiente forte detectado (efeitos leves podem existir sob voz/música)")

    # Embalagem / Overlays (packaging)
    pk = m["packaging"]
    L.append("")
    L.append("--- Embalagem / Overlays (Studio) ---")
    if pk["subtitle_style"]:
        ss = pk["subtitle_style"]
        s_bits = [f"{ss['count']} linhas"]
        if ss["band"]:
            s_bits.append(f"posição {ss['band']}")
        if ss["fill"]:
            s_bits.append(f"cor {ss['fill']}")
        if ss["stroke"]:
            s_bits.append(f"borda {ss['stroke']}")
        if ss["box"]:
            s_bits.append(f"caixa {ss['box']}")
        if ss["highlight"]:
            s_bits.append(f"destaque {ss['highlight']}")
        if ss["line_h_pct"]:
            s_bits.append(f"altura {ss['line_h_pct']}% da tela")
        if ss["anims"]:
            s_bits.append("entrada: " + ", ".join(ss["anims"]))
        L.append("legenda (medido): " + " · ".join(s_bits))
    else:
        L.append("legenda (medido): nenhuma trilha de legenda queimada detectada")
    if pk["overlays"]:
        L.append(f"textos / títulos / rótulos ({len(pk['overlays'])}):")
        for o in pk["overlays"][:15]:
            st_bits = [x for x in (o["fill"], f"borda {o['stroke']}" if o["stroke"] else "", o["anim"] or "", o["band"] or "") if x]
            anc = f" → âncora: {o['anchor']}" if o["anchor"] else ""
            L.append(f"  - {o['t0']:.1f}–{o['t1']:.1f}s [{o['kind']}] \"{o['text']}\"" + (f" ({', '.join(st_bits)})" if st_bits else "") + anc)
    if pk["stickers"]:
        L.append(f"stickers / GIFs / PiP ({len(pk['stickers'])}):")
        for st_item in pk["stickers"]:
            cross = " · cruza corte" if st_item["crosses_cut"] else ""
            img_s = f" · {st_item['image']}" if st_item.get("image") else ""
            anc = f" → âncora: {st_item['anchor']}" if st_item.get("anchor") else ""
            L.append(f"  - {st_item['t0']:.1f}–{st_item['t1']:.1f}s [{st_item['kind']}]{cross}{img_s}{anc}")
    if pk["anchors"]:
        L.append(f"âncoras na fala ({len(pk['anchors'])} — ao trocar a copy, manter alinhado à frase, não ao segundo):")
        for a in pk["anchors"][:12]:
            L.append(f"  - {a['t']:.1f}s [{a['kind']}] \"{a['label']}\" → {a['where']}")
    if pk["global_layers"]:
        gl = pk["global_layers"]
        L.append(f"camadas persistentes entre cortes: área fixa {gl['frozen_ratio']:.0%} ({gl['boxes']} caixa(s))")
    if pk["shots_with_overlay"]:
        L.append(
            f"AVISO texto no quadro de referência (overlays_in_frames): cortes {pk['shots_with_overlay']} têm texto/legenda sobre o 1º/último quadro — "
            "não usar shot_NNN_first.jpg cru como referência no Flow (limpar texto ou escolher quadro limpo)"
        )

    L.append("")
    L.append(f"trechos para {n} agentes (o 1º leva o hook):")
    tre = trechos(U, n)
    for i, t in enumerate(tre):
        a, z = U[t[0] - 1], U[t[-1] - 1]
        L.append(f"  {chr(65 + i)}: cortes {t[0]}–{t[-1]}  ({a['start']:.2f}–{z['end']:.2f} s)")
    if as_json:
        (out / "medidas.json").write_text(json.dumps(
            {"medido": m, "cortes": rows, "trechos": tre}, ensure_ascii=False, indent=1), encoding="utf-8")
    return "\n".join(L)


def brief(out: Path, n: int = 4, ate: float | None = None) -> Path:
    """Grava <out>/decup/brief.md a partir de references/brief-modelo.md, com vídeo, cortes e falas preenchidos.
    Ficam para o agente só {{UMA_FRASE_SOBRE_O_VIDEO}} e {{ELENCO…}}. Com `ate`, só os cortes do hook, num trecho só."""
    b = _load(out / "breakdown.json")
    U = units(out, b)
    if ate is not None:
        U, n = hook_units(U, ate), 1
    S = b["shots"]
    src = b.get("source") or {}
    c = _load(out / "cortes.json") if (out / "cortes.json").is_file() else {}
    video = c.get("video") or video_path(b, out) or "<video>"
    overlay_set = set(extract_measured(b, U=U)["packaging"]["shots_with_overlay"])
    cortes_txt = []
    for u in U:
        r = S[u["shot"] - 1]
        bits = [TRANS_PT.get(u["kind"], u["kind"]), regime(r)]
        if u["index"] in overlay_set:
            bits.append("texto no 1º/último quadro")
        cortes_txt.append(f"- corte {u['index']}: {u['start']:.2f}–{u['end']:.2f} s ({u['duration']:.2f} s) · " + " · ".join(bits)
                          + (f" · quadros: `{out / u['sheet']}`" if u.get("sheet") else ""))
    tre = trechos(U, n)
    cortes_txt.append("")
    cortes_txt.append("Trechos: " + " · ".join(f"{chr(65 + i)} = cortes {t[0]}–{t[-1]}" for i, t in enumerate(tre)))
    words = whisper_words(out)
    falas_txt = [f"- corte {u['index']} ({ws[0]['t']:.2f} s): " + " ".join(w["word"] for w in ws)
                 for u in U if (ws := unit_words(u, words))] or ["- (sem transcript.json: rode scripts/transcrever.py)"]
    if (out / "packaging" / "subtitles.srt").is_file():
        falas_txt.append(f"\nLegenda queimada lida pelo OCR (tempo bom, texto às vezes colado): `{out / 'packaging' / 'subtitles.srt'}`")
    fill = {
        "{{VIDEO}}": str(video),
        "{{DURACAO}}": f"{S[-1]['end']:.2f}",
        "{{LARGURA}}": str(src.get("width") or "?"),
        "{{ALTURA}}": str(src.get("height") or "?"),
        "{{FPS}}": f"{src.get('fps') or '?'}",
        "{{OUT}}": str(out),
        "{{LISTA_DE_CORTES}}": "\n".join(cortes_txt),
        "{{FALAS: \"tempo texto\" em ordem}}": "\n".join(falas_txt),
    }
    text = (TEMPLATE.parent.parent / "references" / "brief-modelo.md").read_text(encoding="utf-8").split("\n---\n", 1)[1]
    for k, v in fill.items():
        text = text.replace(k, v)
    dest = out / "decup" / "brief.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text.lstrip(), encoding="utf-8")
    return dest


def takes(U: list[dict], words: list[dict], shots: list[dict]) -> dict:
    """Um take por unidade, pronto para gerar com o avatar do dono: fala (a da decupagem, corrigida pelo agente; sem
    ela, a da transcrição), quanto tempo o Omni precisa para dizê-la, o quadro de referência do Look e os prompts."""
    by_n = {s["shot"]: s for s in shots}
    out = []
    for u in U:
        s = by_n.get(u["index"], {})
        if s.get("falas") is not None:  # a decupagem conferiu a boca: lista vazia = ninguém fala (a transcrição às vezes inventa)
            fala = " ".join(str(f.get("fala") or "").strip() for f in s["falas"]).strip()
        else:
            fala = " ".join(w["word"] for w in unit_words(u, words))
        n_words = len(fala.split())
        need = IDLE_S + n_words / WORDS_PER_S if n_words else u["duration"]
        sec = max(TAKE_MIN_S, math.ceil(need - 0.05))
        out.append({
            "n": u["index"], "t0": u["start"], "t1": u["end"], "dur": u["duration"], "kind": u["kind"],
            "fala": fala, "palavras": n_words, "precisa_s": round(need, 1), "gerar_s": min(sec, TAKE_MAX_S),
            "cabe": sec <= TAKE_MAX_S,
            "fala_rapida": bool(n_words and n_words / u["duration"] > WORDS_PER_S),
            "look": u.get("look") or u.get("first"), "look_t": u.get("look_t"), "look_texto": u.get("look_text"),
            "gerar": s.get("gerar"), "prompt_blueprint_en": s.get("prompt_blueprint_en"), "prompt_en": s.get("prompt_en"),
            "movimento": (s.get("movimento_en") or "").strip()[:300],  # o Roteiro aceita até 300 caracteres
        })
    falados = [t for t in out if t["fala"]]
    # `movimentos` anda junto com as cenas do roteiro (uma por fala): é o `direcao.moves` do flow_roteiro_gerar
    return {"takes": out, "roteiro_flow": "\n---\n".join(t["fala"] for t in falados),
            "movimentos": [t["movimento"] for t in falados], "palavras_por_s": WORDS_PER_S, "sem_fala_s": IDLE_S,
            "take_s": [TAKE_MIN_S, TAKE_MAX_S]}


# Eventos de tela ancorados na FALA (validado em 2026-12-08 no divya-dela17: o clone fala 1,6× mais devagar e o
# segundo do original errou 8,4 s na mediana; a frase acertou 15 de 15). Um evento = {frase, dt}: aparece `dt` s
# depois de começar a frase. A frase tem 2+ palavras e é a PRIMEIRA vez que aquilo é dito (o Studio pega a 1ª
# ocorrência): com 1 palavra só, 10 de 15.
def _tok(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower())


def ancora(words: list[dict], t: float, max_n: int = 5) -> dict | None:
    """A frase da fala onde o tempo `t` cai: {frase, dt, palavra, unica}. `dt` = t menos o começo da frase."""
    if not words:
        return None
    starts = [float(w["t"]) for w in words]
    i = max((k for k in range(len(starts)) if starts[k] <= t + 1e-6), default=0)
    # o editor solta o evento um pouco ANTES da palavra: a que começa até 0,15 s depois ganha, se estiver mais perto
    if i + 1 < len(starts) and 0 <= starts[i + 1] - t <= 0.15 and starts[i + 1] - t < t - starts[i]:
        i += 1
    toks = [_tok(w["word"]) for w in words]
    i = max(0, min(i, len(toks) - 2))  # perto do fim, a frase recua para ter 2 palavras
    unica, n = False, min(2, len(toks) - i)
    for m in range(2, max_n + 1):
        if i + m > len(toks):
            break
        ph = toks[i:i + m]
        first = next(k for k in range(len(toks) - m + 1) if toks[k:k + m] == ph)
        if first == i:
            unica, n = True, m
            break
    return {"frase": " ".join(w["word"] for w in words[i:i + n]), "dt": round(t - starts[i], 2), "palavra": i,
            "unica": unica}


EVENT_KINDS = ("print", "personagem", "texto", "logo", "b-roll", "emoji", "seta", "outro")


def eventos(out: Path, U: list[dict], words: list[dict], shots: list[dict], b: dict) -> dict:
    """<out>/eventos.json + eventos/evNN.png: o que aparece por cima da pessoa (prints, personagens, etiquetas,
    logos, b-roll), cada um preso na frase em que entra e na frase em que sai. Fontes: `eventos_na_tela` da
    decupagem (o agente olhou os quadros) e os stickers que o rea-video recortou (sem repetir os mesmos)."""
    evs: list[dict] = []
    for s in shots:
        for e in s.get("eventos_na_tela") or []:
            if isinstance(e, dict) and isinstance(e.get("t0"), (int, float)):
                evs.append({"t0": float(e["t0"]), "t1": float(e.get("t1") or e["t0"]), "tipo": str(e.get("tipo") or "outro"),
                            "rotulo": str(e.get("rotulo") or ""), "caixa": e.get("caixa"), "fonte": "decupagem"})
    for st_item in ((b.get("packaging") or {}).get("stickers") or []):
        if not isinstance(st_item, dict) or st_item.get("in_picture"):
            continue
        t0 = float(st_item.get("t0") or 0)
        if any(abs(e["t0"] - t0) < 0.3 for e in evs):
            continue
        evs.append({"t0": t0, "t1": float(st_item.get("t1") or t0), "tipo": "outro", "rotulo": str(st_item.get("id") or "sticker"),
                    "caixa": None, "imagem": st_item.get("image"), "fonte": "rea-video"})
    evs.sort(key=lambda e: e["t0"])
    src = None
    try:
        src = _source(out)
    except SystemExit:
        pass
    (out / "eventos").mkdir(exist_ok=True)
    res = []
    for n, e in enumerate(evs, 1):
        a0, a1 = ancora(words, e["t0"]), ancora(words, e["t1"])
        take = next((u["index"] for u in U if u["start"] - 0.05 <= e["t0"] < u["end"]), U[-1]["index"] if U else None)
        png = out / "eventos" / f"ev{n:02d}.png"
        box = e.get("caixa")
        if e.get("imagem") and (out / e["imagem"]).is_file():
            shutil.copyfile(out / e["imagem"], png)
        elif src and isinstance(box, list) and len(box) == 4:
            x, y, w, h = (min(1.0, max(0.0, float(v))) for v in box)
            at = e["t0"] + min(0.15, max(0.0, (e["t1"] - e["t0"]) / 2))  # um pouco depois de entrar: já assentou
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(src), "-frames:v", "1", "-vf",
                            f"crop=iw*{w:.4f}:ih*{h:.4f}:iw*{x:.4f}:ih*{y:.4f}", str(png)], check=False)
        res.append({
            "ev": n, "tipo": e["tipo"], "rotulo": e["rotulo"], "t0": round(e["t0"], 2), "t1": round(e["t1"], 2),
            "frase": a0["frase"] if a0 else None, "dt": a0["dt"] if a0 else None, "frase_unica": bool(a0 and a0["unica"]),
            "frase_fim": a1["frase"] if a1 else None, "dt_fim": a1["dt"] if a1 else None,
            "take": take, "caixa": box, "png": os.path.relpath(png, out) if png.is_file() else None, "fonte": e["fonte"],
        })
    doc = {"versao": 1, "video": str(src) if src else None, "regra": "aparece dt s depois do começo de `frase`; some dt_fim s depois do começo de `frase_fim`", "eventos": res}
    (out / "eventos.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


# O Look de um quadro do hook: o MESMO quadro com o avatar no lugar da pessoa. O prompt de Look do app (LOOK_PROMPT)
# não serve aqui: ele refaz a pose para o HeyGen (uma mão só, boca entreaberta), e o hook precisa da pose do original.
# A frase da luz veio de um Look com o rosto 44% mais claro que o quadro (L 49 contra 34): o take manteve a luz e o
# rosto "acendeu" no corte (2026-12-03).
FRAME_SWAP_PROMPT = (
    "Recreate image 2 as ONE photorealistic video frame with exactly the same composition: same camera position, "
    "framing, lens and angle; the same pose of the body, head, gaze and BOTH hands; every prop in the same place and "
    "state (what each hand holds, what is inside each container); the same set, light and colors. The light on the "
    "face and body is image 2's: the same exposure, warmth, direction and shadows, never brighter, never relit or "
    "evened out. Only the person "
    "changes: they become the character of image 1, with image 1's exact face, skin tone, hair (or lack of it), ears, "
    "jewellery and distinctive traits, never the face, hair or skin of the person in image 2. Keep image 2's clothing, "
    "fitted to the new body. Image 1 may be a character sheet with many panels: take only the identity from it and "
    "output a single frame, never a sheet or a grid. Remove every caption, title, sticker, emoji, logo and UI element "
    "of image 2. Raw vertical 9:16 phone video frame: natural skin texture, real phone sharpness and noise, no beauty "
    "filter, no studio polish."
)


def hook_units(U: list[dict], ate: float) -> list[dict]:
    """Os cortes que começam antes de `ate` (o fim do hook, em segundos)."""
    H = [u for u in U if u["start"] < ate - 0.05]
    if not H:
        sys.exit(f"nenhum corte começa antes de {ate} s")
    return H


def _hook_end(out: Path, U: list[dict]) -> float:
    """Sem --ate: o fim da 1ª parte do base.json (o hook do destrinche completo)."""
    p = out / "decup" / "base.json"
    if not p.is_file():
        sys.exit("diga onde o hook acaba: --ate <segundos> (o fim do último corte do hook)")
    last = max(_load(p)["parts"][0]["shots"])
    return float(U[last - 1]["end"])


def _decup(out: Path) -> dict[int, dict]:
    return {s["shot"]: s for f in sorted((out / "decup").glob("[A-Z].json")) for s in _load(f)}


def _source(out: Path) -> Path:
    c = _load(out / "cortes.json") if (out / "cortes.json").is_file() else {}
    b = _load(out / "breakdown.json")
    v = c.get("video") or video_path(b, out)
    if not v or not Path(v).is_file():
        sys.exit(f"não achei o vídeo original ({v})")
    return Path(v)


def hook(out: Path, ate: float | None = None) -> Path:
    """<out>/hook/hook.json + hook/original.mp4 (o hook cortado do original, COM áudio). Padrão (`um_pedido`, pessoa em
    cena e 3–15 s): o vídeo do hook vai ao Flow como ingrediente, num pedido só. Reserva: um take por corte, cada um
    partindo do 1º quadro do corte (o Look do avatar naquela pose), aparado de volta à duração do original na montagem."""
    b = _load(out / "breakdown.json")
    U = units(out, b)
    ate = _hook_end(out, U) if ate is None else ate
    H = hook_units(U, ate)
    shots = _decup(out)
    falta = [u["index"] for u in H if u["index"] not in shots]
    if falta:
        sys.exit(f"decupagem do hook incompleta: faltam os cortes {falta}")
    tk = takes(H, whisper_words(out), list(shots.values()))
    cortes = []
    for t, u in zip(tk["takes"], H):
        if not t["prompt_blueprint_en"]:
            sys.exit(f"corte {t['n']} sem prompt_blueprint_en na decupagem")
        cortes.append({**{k: t[k] for k in ("n", "t0", "t1", "dur", "fala", "palavras", "gerar_s", "cabe")},
                       "quadro": str(out / u["first"]),
                       "prompt": t["prompt_blueprint_en"],
                       "movimento": shots[t["n"]].get("movimento_en")})
    src, fim = _source(out), round(float(H[-1]["end"]), 3)
    dest = out / "hook" / "hook.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    orig = dest.parent / "original.mp4"  # com áudio: a voz sai daqui; o app tira a faixa antes de mandar ao Flow
    _run(["ffmpeg", "-v", "error", "-y", "-t", f"{fim:.3f}", "-i", str(src), "-c:v", "libx264", "-crf", "18",
          "-pix_fmt", "yuv420p", "-c:a", "aac", str(orig)])
    data = {"video": str(src), "ate": fim, "video_origem": str(orig),
            "um_pedido": 3 <= fim <= 15,  # o Flow aceita vídeo de 3–15 s como ingrediente
            "cortes": cortes, "prompt_quadro": FRAME_SWAP_PROMPT,
            "como": ["Padrão (pessoa em cena, 3–15 s): 1º quadro = flow_gerar_imagens com o blueprint da coleção + o "
                     "`quadro` do corte 1 (prompt Avatar na cena, 0 cr)",
                     "Um pedido: flow_gerar_video com `video_origem`, primeiro_quadro = a imagem acima, quantidade 2 "
                     "(3 cr/s por tomada, sai mudo); depois flow_conferir_tomada e a fala por flow_roteiro_gerar (voz da Bíblia)",
                     "Reserva (vídeo recusado, ninguém em cena, mais de 15 s): um Look por corte com `prompt_quadro`, "
                     "um take por corte (1º quadro = o Look, `prompt`, duração `gerar_s`) e "
                     "build.py hook <out> --montar take1.mp4 take2.mp4 … (na ordem dos cortes)"]}
    dest.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    if (out / "relatorio.html").exists():  # o relatório já feito ganha o passo 2 com este hook
        try:
            build(out)
        except SystemExit as e:
            print(f"relatório não atualizado: {e}", file=sys.stderr)
    return dest


def _run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"{cmd[0]} falhou: {r.stderr.strip()[-400:]}")
    return r.stdout


def _dur(p: Path) -> float:
    return float(_run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]))


def _has_audio(p: Path) -> bool:
    return bool(_run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(p)]).strip())


def speech_end(p: Path) -> float:
    """Onde a fala de um take gerado termina (fim da última palavra, pela AssemblyAI ou, sem ela, pelo Whisper)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import transcrever  # noqa: E402  (só aqui: o resto do build.py não fala com a rede)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        _run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-ar", "16000", "-ac", "1", str(wav)])
        words = transcrever.palavras(wav)[0]
    return max((w["end"] / 1000 for w in words), default=0.0)


def montar(out: Path, files: list[Path]) -> Path:
    """Apara cada take gerado (sem fala: a duração do corte original; com fala: até o fim da fala) e junta na ordem."""
    h = _load(out / "hook" / "hook.json")
    C = h["cortes"]
    if len(files) != len(C):
        sys.exit(f"o hook tem {len(C)} cortes: mande {len(C)} takes, na ordem")
    ins, chains = [], []
    for i, (c, f) in enumerate(zip(C, files)):
        z = min(_dur(f), c["dur"] if not c["palavras"] else speech_end(f) + 0.2)
        ins += ["-i", str(f)]
        chains.append(f"[{i}:v]trim=0:{z:.3f},setpts=PTS-STARTPTS,scale=720:1280,setsar=1,fps=30[v{i}];")
        a = f"[{i}:a]" if _has_audio(f) else f"anullsrc=r=48000:cl=stereo,"
        chains.append(f"{a}atrim=0:{z:.3f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[a{i}];")
    n = len(C)
    graph = "".join(chains) + "".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
    dest = out / "hook" / "hook.mp4"
    _run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
          "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", str(dest)])
    comparar(out, dest, h["ate"])
    return dest


def comparar(out: Path, video: Path, ate: float | None = None) -> Path:
    """O original (até `ate`) e a reprodução lado a lado (lado-a-lado.mp4, com o som da reprodução) e uma folha com um
    quadro a cada 0,5 s dos dois, original em cima (quadros.jpg)."""
    src = _source(out)
    ate = ate or _dur(src)
    dest = out / ("hook" if video.parent.name == "hook" else "comparar")
    dest.mkdir(parents=True, exist_ok=True)
    side = dest / "lado-a-lado.mp4"
    _run(["ffmpeg", "-v", "error", "-y", "-t", f"{ate:.3f}", "-i", str(src), "-i", str(video), "-filter_complex",
          "[0:v]scale=540:960,setsar=1,fps=30[a];[1:v]scale=540:960,setsar=1,fps=30[b];[a][b]hstack=inputs=2[v]",
          "-map", "[v]", "-map", "1:a?", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", str(side)])
    step = max(0.5, ate / 24)  # um quadro a cada 0,5 s; num vídeo longo, 24 quadros espalhados
    n = max(2, round(ate / step))
    sheet = dest / "quadros.jpg"
    _run(["ffmpeg", "-v", "error", "-y", "-t", f"{ate:.3f}", "-i", str(src), "-i", str(video), "-filter_complex",
          f"[0:v]fps=1/{step:.4f},scale=160:-2,tile={n}x1:color=black[a];"
          f"[1:v]fps=1/{step:.4f},scale=160:-2,tile={n}x1:color=black[b];[a][b]vstack[v]",
          "-map", "[v]", "-frames:v", "1", "-q:v", "3", str(sheet)])
    return side


def build(out: Path) -> Path:
    base = _load(out / "decup" / "base.json")
    b = _load(out / "breakdown.json")
    U = units(out, b)
    shots = []
    for f in sorted((out / "decup").glob("[A-Z].json")):
        shots += _load(f)
    shots.sort(key=lambda s: s["shot"])
    want = list(range(1, len(U) + 1))
    got = [s["shot"] for s in shots]
    if got != want:
        dup = sorted({x for x in got if got.count(x) > 1})
        sys.exit(f"decupagem incompleta: faltam {sorted(set(want) - set(got))}, repetidos {dup}")
    in_parts = sorted(n for p in base["parts"] for n in p["shots"])
    if in_parts != want:
        sys.exit(f"base.json: as partes têm de cobrir cada corte uma vez só (cobrem {in_parts})")
    ids = {r["id"] for r in base["camera"]["regimes"]}
    if ids != set(REGIMES):
        sys.exit(f"base.json: camera.regimes precisa dos ids {REGIMES}, tem {sorted(ids)}")

    medido = extract_measured(b, out=out, U=U)
    overlay_set = set(medido["packaging"]["shots_with_overlay"])
    sfx_all = medido["audio"]["sfx_anchored"]

    for s, u in zip(shots, U):
        r = b["shots"][u["shot"] - 1]
        f = r.get("features") or {}
        a = r.get("aspects") or {}
        mv_code = (a.get("camera", {}).get("measured", {}) or {}).get("move")
        t0, t1 = float(u["start"]), float(u["end"])
        shot_sfx = [e for e in sfx_all if t0 - 0.12 <= e["t"] <= t1 + 0.12][:4]
        s["med"] = {
            "regime": regime(r),
            "pan": round(f.get("pan_px_per_s") or 0, 1),
            "zoom": round(f.get("zoom_per_s") or 0, 3),
            "trans": u["kind"],
            "trans_pt": TRANS_PT.get(u["kind"], u["kind"]),
            "move": MOVE_PT.get(mv_code, mv_code) if mv_code else None,
            "face": bool((f.get("face_presence") or 0) >= 0.4),
            "overlay": u["index"] in overlay_set,
            "sfx": shot_sfx,
        }
    words = whisper_words(out)
    tk = takes(U, words, shots)
    (out / "takes.json").write_text(json.dumps(tk, ensure_ascii=False, indent=1), encoding="utf-8")
    base["eventos"] = eventos(out, U, words, shots, b)["eventos"]
    base["medido"] = medido
    base["shots"] = shots
    base["frames"] = {str(u["index"]): {k: u.get(k) for k in ("sheet", "first", "look")} for u in U}
    base["takes"] = tk
    base["prompt_quadro"] = FRAME_SWAP_PROMPT
    base["out"] = str(out)  # o comando de montar o hook no relatório
    hj = out / "hook" / "hook.json"
    if hj.exists():  # o hook quadro a quadro entra no passo 2 do relatório
        h = _load(hj)
        for c in h["cortes"]:
            c["quadro"] = os.path.relpath(c["quadro"], out)
        base["hook"] = h
    data = json.dumps(base, ensure_ascii=False).replace("</", "<\\/")  # texto nunca fecha o <script>
    dest = out / "relatorio.html"
    dest.write_text(TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", data), encoding="utf-8")
    return dest


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2 or args[0] not in ("medidas", "brief", "relatorio", "hook", "comparar"):
        sys.exit(__doc__)
    out = Path(args[1]).expanduser().resolve()
    n = int(args[args.index("--trechos") + 1]) if "--trechos" in args else 4
    ate = float(args[args.index("--ate") + 1]) if "--ate" in args else None
    if args[0] == "medidas":
        print(medidas(out, n, as_json="--json" in args))
    elif args[0] == "brief":
        print(brief(out, n, ate))
    elif args[0] == "hook" and "--montar" in args:
        print(montar(out, [Path(f).expanduser().resolve() for f in args[args.index("--montar") + 1:]]))
    elif args[0] == "hook":
        print(hook(out, ate))
    elif args[0] == "comparar":
        print(comparar(out, Path(args[2]).expanduser().resolve(), ate))
    else:
        print(build(out))
