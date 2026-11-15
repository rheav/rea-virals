"""rea-virals: medidas e relatório de um destrinche.

Uma pasta de destrinche (<out>) tem:
  breakdown.json        saída do `rea-video decompose` (medições por corte)
  shots/                quadros do rea-video (shot_NNN.jpg, shot_NNN_first.jpg)
  decup/base.json       análise geral (partes, câmera, elenco, cenários…), escrita pelo agente
  decup/[A-Z].json      decupagem corte a corte, um arquivo por trecho

Uso:
  python3 build.py medidas <out> [--trechos 4]   números de câmera/cor/luz + divisão em trechos para os agentes
  python3 build.py relatorio <out>               monta <out>/relatorio.html
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

TEMPLATE = Path(__file__).with_name("template.html")
REGIMES = ("travada", "deriva", "acao", "imagem")


def regime(r: dict) -> str:
    """Como a câmera se mexe neste corte, pelo movimento que o rea-video mediu."""
    f = r["features"]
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


def medidas(out: Path, n: int = 4) -> str:
    b = _load(out / "breakdown.json")
    S = b["shots"]
    dur = S[-1]["end"]
    L = [f"{len(S)} cortes · {dur:.1f} s · {len(S) / dur * 60:.1f} cortes/min · {dur / len(S):.1f} s por corte", ""]
    L.append(" n    início   dur  regime   pan/s  zoom/s  plano")
    for r in S:
        f = r["features"]
        size = (r["aspects"].get("framing", {}).get("measured", {}) or {}).get("shot_size", "")
        L.append(f"{r['index']:>2} {r['start']:>8.2f} {r['duration']:>5.1f}  {regime(r):<8} {f.get('pan_px_per_s') or 0:>6.1f} {f.get('zoom_per_s') or 0:>7.3f}  {size}")
    L.append("")
    for g in REGIMES:
        sel = [r for r in S if regime(r) == g]
        L.append(f"regime {g:<8} {len(sel):>2} cortes  {sum(r['duration'] for r in sel):5.1f} s  cortes {[r['index'] for r in sel]}")
    sizes = (b.get("aspects", {}).get("framing", {}) or {}).get("shot_sizes") or {}
    if sizes:
        L.append("tamanho do plano: " + " · ".join(f"{k} {v:.0%}" for k, v in sorted(sizes.items(), key=lambda kv: -kv[1])))

    def rng(vals, fmt="{:.2f}"):
        vals = [v for v in vals if v]
        return f"{fmt.format(min(vals))}–{fmt.format(max(vals))} (mediana {fmt.format(st.median(vals))})" if vals else "—"

    asp = [r["aspects"] for r in S]
    L.append("tremor (shake): " + rng([(a.get("camera", {}).get("measured", {}) or {}).get("shake") for a in asp]))
    L.append("ruído (noise_sigma): " + rng([r["features"].get("noise_sigma") for r in S]))
    L.append("contraste de luz (ratio): " + rng([(a.get("lighting", {}).get("measured", {}) or {}).get("ratio") for a in asp]))
    L.append("calor (warmth, >0 = quente): " + rng([(a.get("lighting", {}).get("measured", {}) or {}).get("warmth") for a in asp], "{:.1f}"))
    for k in ("sat", "contrast", "black", "white"):
        L.append(f"cor {k}: " + rng([(a.get("grade", {}).get("measured", {}) or {}).get(k) for a in asp], "{:.2f}" if k in ("sat", "contrast") else "{:.0f}"))
    p24 = [r["index"] for r in S if r["features"].get("dup_period") == 5]
    L.append(f"cadência 24→30 (dup_period 5): {p24 or 'nenhum corte'}")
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
    for s, r in zip(shots, b["shots"]):
        f = r["features"]
        s["med"] = {"regime": regime(r), "pan": round(f.get("pan_px_per_s") or 0, 1), "zoom": round(f.get("zoom_per_s") or 0, 3)}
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
