"""rea-virals: medidas e relatório de um destrinche.

Uma pasta de destrinche (<out>) tem:
  breakdown.json        saída do `rea-video decompose` (medições por corte, som e embalagem)
  shots/                quadros do rea-video (shot_NNN.jpg, shot_NNN_first.jpg)
  packaging/            legendas, overlays e recortes de stickers/PiP (quando detectados)
  decup/base.json       análise geral (partes, câmera, elenco, cenários…), escrita pelo agente
  decup/[A-Z].json      decupagem corte a corte, um arquivo por trecho

Uso:
  python3 build.py medidas <out> [--trechos 4]   números de câmera/cor/luz/som/embalagem + trechos
  python3 build.py relatorio <out>               monta <out>/relatorio.html
"""
from __future__ import annotations

import base64
from collections import Counter
import json
import statistics as st
import sys
from pathlib import Path

TEMPLATE = Path(__file__).with_name("template.html")
REGIMES = ("travada", "deriva", "acao", "imagem")

TRANS_PT = {
    "start": "início",
    "cut": "corte seco",
    "jump": "jump cut",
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


def extract_measured(b: dict, out: Path | None = None) -> dict:
    """Extrai do breakdown.json tudo o que o rea-video já mediu de graça (câmera, luz, cor, som, edição, embalagem)."""
    shots = b.get("shots") or []
    vc = b.get("video_context") or {}
    prov = b.get("provenance") or {}
    asp_top = b.get("aspects") or {}
    audio = b.get("audio") or {}
    per_clip = b.get("per_clip_audio") or {}
    sources = b.get("sound_sources") or {}
    pack = b.get("packaging") or {}
    glob = b.get("global_layers") or {}

    cues = _overlay_cues(b)
    shots_with_overlay = [r["index"] for r in shots if _shot_has_frame_overlay(r, cues)]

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


def medidas(out: Path, n: int = 4) -> str:
    b = _load(out / "breakdown.json")
    S = b["shots"]
    dur = S[-1]["end"]
    m = extract_measured(b)
    overlay_set = set(m["packaging"]["shots_with_overlay"])

    L = [f"{len(S)} cortes · {dur:.1f} s · {len(S) / dur * 60:.1f} cortes/min · {dur / len(S):.1f} s por corte", ""]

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
    L.append(" n    início   dur  regime   pan/s  zoom/s  trans       mov        rosto  txt  plano")
    for r in S:
        f = r.get("features") or {}
        a = r.get("aspects") or {}
        size = (a.get("framing", {}).get("measured", {}) or {}).get("shot_size", "")
        tr_code = str(r.get("transition_in") or "cut")
        tr = TRANS_PT.get(tr_code, tr_code)
        mv_code = (a.get("camera", {}).get("measured", {}) or {}).get("move") or ""
        mv = MOVE_PT.get(mv_code, mv_code) or "-"
        rosto = "sim" if (f.get("face_presence") or 0) >= 0.4 else "-"
        txt = "sim" if r["index"] in overlay_set else "-"
        L.append(
            f"{r['index']:>2} {r['start']:>8.2f} {r['duration']:>5.1f}  {regime(r):<8} "
            f"{f.get('pan_px_per_s') or 0:>6.1f} {f.get('zoom_per_s') or 0:>7.3f}  "
            f"{tr:<11} {mv:<10} {rosto:<5}  {txt:<3}  {size}"
        )
    L.append("")

    # Regimes & planos
    for g in REGIMES:
        sel = [r for r in S if regime(r) == g]
        L.append(f"regime {g:<8} {len(sel):>2} cortes  {sum(r['duration'] for r in sel):5.1f} s  cortes {[r['index'] for r in sel]}")
    sizes = (b.get("aspects", {}).get("framing", {}) or {}).get("shot_sizes") or {}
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
    for i, t in enumerate(trechos(S, n)):
        a, z = S[t[0] - 1], S[t[-1] - 1]
        L.append(f"  {chr(65 + i)}: cortes {t[0]}–{t[-1]}  ({a['start']:.2f}–{z['end']:.2f} s)")
    return "\n".join(L)


def build(out: Path) -> Path:
    base = _load(out / "decup" / "base.json")
    b = _load(out / "breakdown.json")
    shots = []
    for f in sorted((out / "decup").glob("[A-Z].json")):
        shots += _load(f)
    shots.sort(key=lambda s: s["shot"])
    want = list(range(1, len(b["shots"]) + 1))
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

    medido = extract_measured(b, out=out)
    overlay_set = set(medido["packaging"]["shots_with_overlay"])
    sfx_all = medido["audio"]["sfx_anchored"]

    for s, r in zip(shots, b["shots"]):
        f = r.get("features") or {}
        a = r.get("aspects") or {}
        tr_code = str(r.get("transition_in") or "cut")
        mv_code = (a.get("camera", {}).get("measured", {}) or {}).get("move")
        t0, t1 = float(r.get("start") or 0), float(r.get("end") or 0)
        shot_sfx = [e for e in sfx_all if t0 - 0.12 <= e["t"] <= t1 + 0.12][:4]
        s["med"] = {
            "regime": regime(r),
            "pan": round(f.get("pan_px_per_s") or 0, 1),
            "zoom": round(f.get("zoom_per_s") or 0, 3),
            "trans": tr_code,
            "trans_pt": TRANS_PT.get(tr_code, tr_code),
            "move": MOVE_PT.get(mv_code, mv_code) if mv_code else None,
            "face": bool((f.get("face_presence") or 0) >= 0.4),
            "overlay": r["index"] in overlay_set,
            "sfx": shot_sfx,
        }
    base["medido"] = medido
    base["shots"] = shots
    data = json.dumps(base, ensure_ascii=False).replace("</", "<\\/")  # texto nunca fecha o <script>
    dest = out / "relatorio.html"
    dest.write_text(TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", data), encoding="utf-8")
    return dest


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2 or args[0] not in ("medidas", "relatorio"):
        sys.exit(__doc__)
    out = Path(args[1]).expanduser().resolve()
    if args[0] == "medidas":
        n = int(args[args.index("--trechos") + 1]) if "--trechos" in args else 4
        print(medidas(out, n))
    else:
        print(build(out))
