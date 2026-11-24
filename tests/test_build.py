"""Teste do build: regimes, trechos, medidas enriquecidas, relatório montado e JS válido. Rodar: python3 tests/test_build.py"""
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


def shot(i, start, dur, camera, pan=0.0, zoom=0.0, trans="cut", move=None, face=0.0):
    return {
        "index": i,
        "start": start,
        "end": start + dur,
        "duration": dur,
        "transition_in": trans,
        "features": {
            "camera": camera,
            "pan_px_per_s": pan,
            "zoom_per_s": zoom,
            "face_presence": face,
            "noise_sigma": 0.3,
        },
        "aspects": {
            "framing": {"measured": {"shot_size": "medium shot"}},
            "camera": {"measured": {"shake": 0.2, "move": move}},
            "lighting": {"measured": {"ratio": 1.5, "warmth": 8.0}},
            "grade": {"measured": {"sat": 0.35, "contrast": 0.18, "black": 10.0, "white": 86.0}},
        },
    }


def main():
    S = [
        shot(1, 0, 2, "static", trans="start", face=0.9),
        shot(2, 2, 2, "smooth_move", pan=30, trans="jump", move="push-in", face=0.8),
        shot(3, 4, 2, "smooth_move", pan=3, trans="dissolve"),
        shot(4, 6, 2, "planar_zoom_pan", trans="cut"),
    ]
    assert [build.regime(r) for r in S] == ["travada", "acao", "deriva", "imagem"]
    assert build.trechos(S, 2) == [[1, 2], [3, 4]]
    assert sum(build.trechos(S, 3), []) == [1, 2, 3, 4]

    base = json.loads((ROOT / "references" / "exemplo-base.json").read_text())
    base["parts"] = [
        {"id": "H1", "g": "hook", "name": "Hook", "t": [0, 2], "shots": [1], "func": "f", "molde": "m"},
        {"id": "B1", "g": "body", "name": "Corpo", "t": [2, 8], "shots": [2, 3, 4], "func": "f", "molde": "m"},
    ]
    decup = [
        {
            "shot": i,
            "t0": r["start"],
            "t1": r["end"],
            "acao": "a </script> b",
            "prompt_en": "p",
            "plano": "x",
            "camera": "c",
            "gerar": "Flow",
            "sfx": "whoosh seco" if i == 2 else "",
            "falas": [{"t": 0.5, "quem": "Ana (boca)", "fala": "Oi"}],
        }
        for i, r in enumerate(S, 1)
    ]
    breakdown = {
        "shots": S,
        "video_context": {"transcoded": True, "platform": ["tiktok"], "native30": False},
        "provenance": {"aigc": None, "hints": {"encoder": "Lavf"}},
        "per_clip_audio": {"ratio": 2.1, "at_cuts_db": 8.4, "within_shots_db": 4.0, "resets_at_cuts": True},
        "audio": {
            "has_audio": True,
            "rms_dbfs": -18.2,
            "peak_dbfs": -1.0,
            "voice": {"present": True, "ratio": 0.72, "style": "speech", "f0_median_hz": 210.0, "gender_hint": "female"},
            "music": {
                "present": True,
                "ratio": 0.85,
                "segments": [[0.0, 7.5]],
                "tempo_bpm": 124.0,
                "key": {"tonic": "D", "mode": "minor", "confidence": 0.8},
                "section_changes": [4.0],
            },
            "sfx": {"present": True, "count": 2, "types": {"whoosh": 1, "pop": 1}},
            "cuts_on_beat_ratio": 0.75,
            "cuts_on_beat_chance": 0.25,
            "beat_synced_edit": True,
        },
        "audio_plan": {
            "sfx_merged": [
                {"t": 2.02, "type": "whoosh", "confidence": "medium", "sync_with_visual": True, "on": {"what": "cut"}},
            ]
        },
        "sound_sources": {"music": {"ending": "hard_cut"}},
        "aspects": {
            "framing": {"shot_sizes": {"medium shot": 1.0}},
            "camera": {"support_shares": {"fixed": 0.5, "moving": 0.5}},
            "lighting": {
                "measured": {"ratio": 1.8, "key_side": "left", "top_bottom": 1.1, "transition": 0.4, "subject_luma": 140, "bg_luma": 90, "bg_blur": 0.35},
                "words": {"low_light": False, "mixed_color": True, "point_lights": 2},
                "setup": {"key": "key_fill", "name": "three-quarter key + fill"},
            },
            "grade": {
                "measured": {"shadow_b": -7.2, "highlight_b": 9.4},
                "words": {"look": "teal-orange cinematic"},
            },
            "editing": {"positions": 2, "jump_cuts": 1, "punch_ins": 1, "cuts_in_pauses": 0.67, "insert_share": 0.25, "beat_synced": True},
        },
        "packaging": {
            "summary_zh": ["4 subtitle lines"],
            "text_cues": [
                {
                    "id": "t1",
                    "t0": 0.1,
                    "t1": 1.9,
                    "text": "Oi mundo",
                    "kind": "subtitle",
                    "band": "bottom",
                    "line_h": 0.045,
                    "style": {"fill": "#fff200", "stroke": "#111111", "highlight": "#ff3366"},
                    "anim_in": {"kind": "pop"},
                },
                {
                    "id": "t2",
                    "t0": 2.1,
                    "t1": 3.5,
                    "text": "3 PASSOS",
                    "kind": "huazi",
                    "band": "middle",
                    "line_h": 0.09,
                    "style": {"fill": "#ffffff", "box": True, "box_color": "#e0337a"},
                    "anim_in": {"kind": "slide"},
                    "anchor": {"text": "Oi mundo", "rel": "during", "dt": 0.4},
                },
            ],
            "stickers": [
                {
                    "id": "sticker_01",
                    "t0": 4.2,
                    "t1": 5.8,
                    "kind": "animated_sticker",
                    "crosses_cut": False,
                    "confidence": "medium",
                    "image": "packaging/sticker_01.jpg",
                    "anchor": {"text": "Oi mundo", "rel": "after", "dt": 0.2},
                    "in_picture": False,
                }
            ],
            "sfx_anchored": [
                {"t": 2.12, "type": "pop", "confidence": "medium", "anchor": 'styled text "3 PASSOS" appears'},
            ],
        },
        "global_layers": {"frozen_ratio": 0.08, "boxes": [[0, 0, 1, 0.08]]},
    }

    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        (out / "decup").mkdir()
        (out / "packaging").mkdir()
        # tiny valid JPEG header stub for sticker data-uri test
        (out / "packaging" / "sticker_01.jpg").write_bytes(b"\xff\xd8\xff\xe0TESTJPEG\xff\xd9")
        (out / "breakdown.json").write_text(json.dumps(breakdown))
        (out / "decup" / "base.json").write_text(json.dumps(base))
        (out / "decup" / "A.json").write_text(json.dumps(decup[:3]))
        try:  # falta o corte 4
            build.build(out)
            raise AssertionError("build aceitou decupagem incompleta")
        except SystemExit as e:
            assert "faltam [4]" in str(e)
        (out / "decup" / "B.json").write_text(json.dumps(decup[3:]))

        med = build.medidas(out, 2)
        assert "recompressão de plataforma: SIM (tiktok)" in med
        assert "RESETA nos cortes" in med
        assert "124.0 BPM" in med and "tom D minor" in med
        assert "CORTE NA BATIDA" in med
        assert "1 jump cut(s)" in med and "1 punch-in(s)" in med
        assert "principal a 45° + preenchimento" in med and "bg_blur 0.35" in med
        assert "shadow_b=-7.2 / highlight_b=9.4" in med
        assert "cor #fff200" in med and "borda #111111" in med and "destaque #ff3366" in med
        assert "3 PASSOS" in med and "âncoras na fala" in med
        assert "overlays_in_frames" in med and "[1, 2]" in med

        html = build.build(out).read_text()
        assert "/*DATA*/null" not in html and '"regime": "acao"' in html
        assert '"per_clip_resets": true' in html
        assert '"overlay": true' in html
        assert "data:image/jpeg;base64," in html
        script = re.search(r"<script>(.*)</script>", html, re.S).group(1)
        assert "</script>" not in script  # texto da decupagem não fecha a tag
        if shutil.which("node"):
            js = out / "r.js"
            js.write_text(script)
            subprocess.run(["node", "--check", str(js)], check=True)

        # Retrocompatibilidade com breakdown mínimo (sem audio/packaging/video_context)
        (out / "breakdown.json").write_text(json.dumps({"shots": S, "aspects": {}}))
        min_med = build.medidas(out, 2)
        assert "4 cortes" in min_med
        min_html = build.build(out).read_text()
        assert "/*DATA*/null" not in min_html
    print("ok")


if __name__ == "__main__":
    sys.exit(main())
