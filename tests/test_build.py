"""Teste do build: regimes, trechos, relatório montado e JS válido. Rodar: python3 tests/test_build.py"""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build", ROOT / "scripts" / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def shot(i, start, dur, camera, pan=0.0, zoom=0.0):
    return {"index": i, "start": start, "end": start + dur, "duration": dur,
            "features": {"camera": camera, "pan_px_per_s": pan, "zoom_per_s": zoom},
            "aspects": {"framing": {"measured": {"shot_size": "medium shot"}}, "camera": {"measured": {"shake": 0.2}}}}


def main():
    S = [shot(1, 0, 2, "static"), shot(2, 2, 2, "smooth_move", pan=30), shot(3, 4, 2, "smooth_move", pan=3),
         shot(4, 6, 2, "planar_zoom_pan")]
    assert [build.regime(r) for r in S] == ["travada", "acao", "deriva", "imagem"]
    assert build.trechos(S, 2) == [[1, 2], [3, 4]]
    assert sum(build.trechos(S, 3), []) == [1, 2, 3, 4]

    base = json.loads((ROOT / "references" / "exemplo-base.json").read_text())
    base["parts"] = [{"id": "H1", "g": "hook", "name": "Hook", "t": [0, 2], "shots": [1], "func": "f", "molde": "m"},
                     {"id": "B1", "g": "body", "name": "Corpo", "t": [2, 8], "shots": [2, 3, 4], "func": "f", "molde": "m"}]
    decup = [{"shot": i, "t0": r["start"], "t1": r["end"], "acao": "a </script> b", "prompt_en": "p", "plano": "x",
              "camera": "c", "gerar": "Flow", "falas": [{"t": 0.5, "quem": "Ana (boca)", "fala": "Oi"}]} for i, r in enumerate(S, 1)]
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        (out / "decup").mkdir()
        (out / "breakdown.json").write_text(json.dumps({"shots": S, "aspects": {}}))
        (out / "decup" / "base.json").write_text(json.dumps(base))
        (out / "decup" / "A.json").write_text(json.dumps(decup[:3]))
        try:  # falta o corte 4
            build.build(out)
            raise AssertionError("build aceitou decupagem incompleta")
        except SystemExit as e:
            assert "faltam [4]" in str(e)
        (out / "decup" / "B.json").write_text(json.dumps(decup[3:]))
        html = build.build(out).read_text()
        assert "/*DATA*/null" not in html and '"regime": "acao"' in html
        script = re.search(r"<script>(.*)</script>", html, re.S).group(1)
        assert "</script>" not in script  # texto da decupagem não fecha a tag
        print(build.medidas(out, 2).splitlines()[0])
        if shutil.which("node"):
            js = out / "r.js"
            js.write_text(script)
            subprocess.run(["node", "--check", str(js)], check=True)
    print("ok")


if __name__ == "__main__":
    sys.exit(main())
