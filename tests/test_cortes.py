"""Teste do cortes.py: faixa de legenda, pico isolado, divisão pela fala e um vídeo sintético com um jump cut.
Rodar com o Python do rea-video (numpy, opencv):
  PY="$(sed -n '1s/^#!//p' "$(command -v rea-video)")"; "$PY" tests/test_cortes.py
"""
import json
import sys
import tempfile
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError:
    print("pulado: sem numpy/opencv (rode com o Python do rea-video)")
    sys.exit(0)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build  # noqa: E402
import cortes  # noqa: E402


def words(spec):
    return [{"word": w, "t": t, "start": t, "end": t + 0.2} for w, t in spec]


def synthetic_video(path: Path, jump_frame: int, n: int = 120, fps: int = 30) -> None:
    """Fundo fixo + um retângulo texturizado (a "pessoa") que pula 14 px no quadro jump_frame; ruído leve em todos."""
    rng = np.random.default_rng(7)
    h, w = 284, 160
    bg = np.tile(np.linspace(40, 200, w, dtype=np.float32), (h, 1))
    tex = rng.integers(0, 255, (120, 60)).astype(np.float32)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (w, h))
    for i in range(n):
        fr = bg.copy()
        x = 40 if i < jump_frame else 54
        fr[80:200, x:x + 60] = tex
        fr += rng.normal(0, 1.5, fr.shape)
        vw.write(cv2.cvtColor(np.clip(fr, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR))
    vw.release()


def main():
    # faixa de legenda: as legendas viram uma faixa fixa; rótulos ficam por tempo; parte da imagem fica de fora
    b = {"packaging": {"text_cues": [
        {"t0": 0, "t1": 1, "kind": "subtitle", "bbox": [0.3, 0.60, 0.4, 0.05]},
        {"t0": 1, "t1": 2, "kind": "subtitle", "bbox": [0.2, 0.62, 0.6, 0.04]},
        {"t0": 0, "t1": 9, "kind": "label", "bbox": [0.1, 0.3, 0.1, 0.04]},
        {"t0": 0, "t1": 9, "kind": "label", "bbox": [0.1, 0.1, 0.1, 0.04], "part_of_picture": True},
    ]}}
    band, boxes, every = cortes.text_boxes(b)
    assert band[0] == 0 and band[2] == 1 and band[1] < 0.6 and band[1] + band[3] > 0.66, band
    assert len(boxes) == 1 and len(every) == 3

    # pico isolado: só o 150 é corte; 200/201 são movimento (dois quadros fortes seguidos); 100 é fraco
    fps = 30
    ch = np.full(300, 0.005)
    ch[150], ch[200], ch[201], ch[100] = 0.08, 0.05, 0.045, 0.02
    assert cortes.find_jumps(ch, np.arange(300) / fps, 0, 10, fps) == [150]

    # divisão pela fala: 30 palavras em 9 s não cabem num take (1,7 + 30/3 = 11,7 s); divide na maior pausa
    ws = words([(f"a{k}", 0.2 + 0.28 * k) for k in range(15)] + [(f"b{k}", 5.1 + 0.28 * k) for k in range(15)])
    units = cortes.split_long([{"start": 0.0, "end": 9.4, "shot": 1, "kind": "start", "signal": None}], ws, 10.0)
    assert len(units) == 2 and units[1]["kind"] == "split" and units[1]["split_on"].startswith("pausa"), units
    assert ws[14]["t"] < units[1]["start"] < ws[15]["t"]
    # pontuação ganha da pausa maior (depois dos 3 s mínimos do take)
    ws[11]["word"] += "."
    units = cortes.split_long([{"start": 0.0, "end": 9.4, "shot": 1, "kind": "start", "signal": None}], ws, 10.0)
    assert units[1]["split_on"] == "fim de frase" and ws[11]["t"] < units[1]["start"] < ws[12]["t"], units
    # cabe: nada muda
    short = cortes.split_long([{"start": 0.0, "end": 6.0, "shot": 1, "kind": "start", "signal": None}], ws[:12], 10.0)
    assert len(short) == 1

    # vídeo sintético: 1 corte do rea-video com rosto, um jump cut no quadro 60 (2,0 s)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        video = out / "v.avi"
        synthetic_video(video, 60)
        bd = {"source": {"path": str(video)}, "shots": [
            {"index": 1, "start": 0.0, "end": 4.0, "duration": 4.0, "transition_in": "start", "features": {"face_presence": 0.9}}]}
        (out / "breakdown.json").write_text(json.dumps(bd))
        data = cortes.run(out, None, 10.0)
        U = data["units"]
        assert [u["kind"] for u in U] == ["start", "jump_inferred"], U
        assert abs(U[1]["start"] - 2.0) < 0.04, U[1]
        for u in U:
            for k in ("first", "sheet", "look"):
                assert (out / u[k]).is_file(), (k, u)
        assert len(build.units(out, bd)) == 2
        bd["shots"].append({"index": 2, "start": 4.0, "end": 5.0, "duration": 1.0})
        try:
            build.units(out, bd)
            raise AssertionError("aceitou cortes.json de outra rodada")
        except SystemExit as e:
            assert "outra rodada" in str(e)
    print("ok")


if __name__ == "__main__":
    sys.exit(main())
