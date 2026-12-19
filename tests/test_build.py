"""Teste do build: regimes, trechos, medidas enriquecidas, relatório montado e JS válido. Rodar: python3 tests/test_build.py"""
import importlib.util
import json
import os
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

        # Whisper com DTW: pontuação gruda na palavra; sem DTW (-1) o tempo é o início do token
        (out / "breakdown.json").write_text(json.dumps(breakdown))
        tok = lambda text, a, z, dtw: {"text": text, "offsets": {"from": a, "to": z}, "t_dtw": dtw}  # noqa: E731
        (out / "transcript.json").write_text(json.dumps({"transcription": [{"tokens": [
            tok("[_BEG_]", 0, 0, -1), tok(" Oi", 300, 600, 45), tok(",", 600, 610, 60),
            tok(" tudo", 2100, 2400, -1), tok(" bem", 2400, 2700, 255), tok("?", 2700, 2710, 270),
            tok(" olha", 3100, 3400, 310)]}]}))
        W = build.whisper_words(out)
        assert [w["word"] for w in W] == ["Oi,", "tudo", "bem?", "olha"], W
        assert W[0]["t"] == 0.45 and W[1]["t"] == 2.1

        # Unidades do cortes.py: o corte 2 do rea-video tem um jump cut achado em 3,0 s → 5 unidades
        def unit(i, a, z, shot_n, kind):
            n = f"cortes/c{i:03d}"
            return {"index": i, "start": a, "end": z, "duration": z - a, "shot": shot_n, "kind": kind,
                    "sheet": n + ".jpg", "first": n + "_first.jpg", "look": n + "_look.jpg", "look_t": a + 0.3}
        U = [unit(1, 0, 2, 1, "start"), unit(2, 2, 3, 2, "jump"), unit(3, 3, 4, 2, "jump_inferred"),
             unit(4, 4, 6, 3, "dissolve"), unit(5, 6, 8, 4, "cut")]
        (out / "cortes.json").write_text(json.dumps({"version": 1, "shots": 4, "duration": 8.0, "units": U}))
        med = build.medidas(out, 2, as_json=True)
        assert med.startswith("5 cortes") and "jump cut (achado)" in med and "achou 1 jump cut(s)" in med
        assert len(json.loads((out / "medidas.json").read_text())["cortes"]) == 5

        brief = build.brief(out, 2).read_text()
        assert "{{VIDEO}}" not in brief and "{{LISTA_DE_CORTES}}" not in brief and "{{ELENCO" in brief
        assert "- corte 3: 3.00–4.00 s (1.00 s) · jump cut (achado)" in brief
        assert "- corte 2 (2.10 s): tudo bem?" in brief and "- corte 3 (3.10 s): olha" in brief

        dec5 = [dict(decup[min(i, 3)], shot=i + 1, t0=U[i]["start"], t1=U[i]["end"]) for i in range(5)]
        dec5[1] = {k: v for k, v in dec5[1].items() if k != "falas"}  # sem `falas`: o take usa o Whisper
        dec5[4] = dict(dec5[4], falas=[])  # `falas` vazia: a decupagem viu que ninguém fala
        dec5[2] = dict(dec5[2], falas=[{"t": 3.1, "quem": "Ana", "fala": "Olha só"}], prompt_blueprint_en="bp",
                       movimento_en="points at the camera")
        (out / "decup" / "A.json").write_text(json.dumps(dec5[:3]))
        (out / "decup" / "B.json").write_text(json.dumps(dec5[3:]))
        base["parts"][1]["shots"] = [2, 3, 4, 5]
        (out / "decup" / "base.json").write_text(json.dumps(base))
        html = build.build(out).read_text()
        tk = json.loads((out / "takes.json").read_text())
        assert [t["fala"] for t in tk["takes"]] == ["Oi", "tudo bem?", "Olha só", "Oi", ""]
        assert tk["roteiro_flow"].startswith("Oi\n---\ntudo bem?\n---\nOlha só")
        assert tk["takes"][0]["gerar_s"] == 3 and tk["takes"][0]["cabe"]
        assert len(tk["movimentos"]) == 4 and tk["movimentos"][2] == "points at the camera"  # alinhado às 4 falas
        assert '"cortes/c003_look.jpg"' in html and '"jump cut (achado)"' in html and '"movimento_en"' in html
        script = re.search(r"<script>(.*)</script>", html, re.S).group(1)
        if shutil.which("node"):
            js = out / "r5.js"
            js.write_text(script)
            subprocess.run(["node", "--check", str(js)], check=True)

        # Só o hook: o brief e o hook.json levam só os cortes que começam antes de --ate
        hb = build.brief(out, 4, ate=3.0).read_text()
        assert "- corte 2: 2.00–3.00 s" in hb and "- corte 3:" not in hb and "Trechos: A = cortes 1–2" in hb
        if shutil.which("ffmpeg"):
            ff = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)  # noqa: E731
            src = out / "orig.mp4"
            ff("-f", "lavfi", "-i", "testsrc=s=180x320:r=30:d=8", "-f", "lavfi", "-i", "sine=d=8", "-shortest", str(src))
            c = json.loads((out / "cortes.json").read_text())
            (out / "cortes.json").write_text(json.dumps(dict(c, video=str(src))))
            for f, part in (("A", dec5[:3]), ("B", dec5[3:])):
                (out / "decup" / f"{f}.json").write_text(json.dumps([dict(s, prompt_blueprint_en=f"bp {s['shot']}") for s in part]))
            hj = json.loads(build.hook(out, 3.0).read_text())
            assert [x["n"] for x in hj["cortes"]] == [1, 2] and hj["ate"] == 3.0 and "image 1" in hj["prompt_quadro"]
            assert hj["cortes"][0]["quadro"].endswith("cortes/c001_first.jpg") and hj["cortes"][1]["prompt"] == "bp 2"
            vo = Path(hj["video_origem"])  # o hook cortado, com áudio: o ingrediente do pedido único
            assert vo.name == "original.mp4" and abs(build._dur(vo) - 3.0) < 0.1 and build._has_audio(vo)
            assert hj["um_pedido"] is True and "flow_conferir_tomada" in hj["como"][1]
            rel = (out / "relatorio.html").read_text()  # o hook refaz o relatório: o passo 2 aponta o quadro ao lado dele
            assert '"quadro": "cortes/c001_first.jpg"' in rel and '"prompt_quadro": "Recreate image 2' in rel
            hj = json.loads(build.hook(out, 8.0).read_text())  # os 5 cortes: 4 com fala, o 5º sem
            takes5 = []
            for i in range(5):
                tf = out / f"take{i}.mp4"
                audio = [] if i == 4 else ["-f", "lavfi", "-i", "sine=d=3", "-shortest"]  # o 5º vem sem som
                ff("-f", "lavfi", "-i", "testsrc=s=360x640:r=24:d=3", *audio, str(tf))
                takes5.append(tf)
            build.speech_end = lambda p: 0.8  # sem Whisper no teste: a fala acaba em 0,8 s
            build.montar(out, takes5)
            got = build._dur(out / "hook" / "hook.mp4")
            assert abs(got - (4 * 1.0 + 2.0)) < 0.1, got  # com fala: até 0,8 + 0,2 s; sem fala: a duração do corte (2 s)
            assert (out / "hook" / "lado-a-lado.mp4").is_file() and (out / "hook" / "quadros.jpg").is_file()
            try:
                build.montar(out, takes5[:2])
                raise AssertionError("aceitou takes de menos")
            except SystemExit as e:
                assert "5 cortes" in str(e)

        # cortes.json de outra rodada do rea-video é recusado
        (out / "cortes.json").write_text(json.dumps({"version": 1, "shots": 3, "duration": 8.0, "units": U}))
        try:
            build.medidas(out, 2)
            raise AssertionError("aceitou cortes.json de outra rodada")
        except SystemExit as e:
            assert "outra rodada" in str(e)
    test_ancora()
    test_transcrever()
    test_rea_video_novo()
    print("ok")


def test_ancora():
    W = [{"word": w, "t": i * 0.5} for i, w in enumerate("so you send her the plan and you send her the list".split())]
    a = build.ancora(W, 1.0)  # "send" começa em 1,0 s
    assert a["frase"] == "send her" and a["dt"] == 0.0 and a["unica"], a
    b = build.ancora(W, 4.0)  # o 2º "send her": a 1ª ocorrência venceria, então a frase cresce até ser única
    assert b["frase"] == "send her the list" and b["unica"], b
    c = build.ancora(W, 0.88)  # 0,12 s antes de "send": o editor soltou o evento um pouco antes da palavra
    assert c["frase"].startswith("send") and c["dt"] == -0.12, c
    d = build.ancora(W, 9.0)  # depois da última palavra: a frase recua para ter 2 palavras
    assert d["frase"] == "the list" and d["dt"] == 4.0, d
    assert build.ancora([], 1.0) is None


def test_transcrever():
    spec_t = importlib.util.spec_from_file_location("transcrever", ROOT / "scripts" / "transcrever.py")
    tr = importlib.util.module_from_spec(spec_t)
    spec_t.loader.exec_module(tr)
    W = [{"text": "So", "start": 50, "end": 110}, {"text": "Japan.", "start": 700, "end": 1200},
         {"text": "Wait,", "start": 2100, "end": 2400}, {"text": "what?", "start": 2400, "end": 2700}]
    # o transcript.json da AssemblyAI é lido palavra por palavra pelo build.py, com o tempo de cada uma
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "transcript.json").write_text(json.dumps(tr.whisper_json(W, "en")))
        got = build.whisper_words(Path(d))
    assert got == [{"word": "So", "t": 0.05, "start": 0.05, "end": 0.11}, {"word": "Japan.", "t": 0.7, "start": 0.7, "end": 1.2},
                   {"word": "Wait,", "t": 2.1, "start": 2.1, "end": 2.4}, {"word": "what?", "t": 2.4, "start": 2.4, "end": 2.7}], got
    assert tr.srt(W) == "1\n00:00:00,050 --> 00:00:01,200\nSo Japan.\n\n2\n00:00:02,100 --> 00:00:02,700\nWait, what?\n"
    # pede o modelo do UGC Factory e apaga a transcrição depois de ler, sem rede (a chamada é falsa)
    calls = []
    def fake(key, method, path, body=None, ctype=None):
        calls.append(f"{method} {path}")
        if path == "/v2/upload":
            return {"upload_url": "u"}
        if method == "POST":
            assert json.loads(body) == {"audio_url": "u", "speech_models": [tr.MODEL], "language_detection": True}
            return {"id": "t1"}
        return {} if method == "DELETE" else {"status": "completed", "words": W, "language_code": "en"}
    tr._call, sleep = fake, tr.time.sleep
    tr.time.sleep = lambda s: None
    try:
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.wav").write_bytes(b"0" * 100)
            words, lang = tr.transcrever(Path(d) / "a.wav", key="k")
    finally:
        tr.time.sleep = sleep
    assert words == W and lang == "en"
    assert calls == ["POST /v2/upload", "POST /v2/transcript", "GET /v2/transcript/t1", "DELETE /v2/transcript/t1"], calls
    test_reserva_whisper(W)


def test_reserva_whisper(W):
    """Sem chave ou com a AssemblyAI fora, o Whisper roda no mesmo áudio e devolve as palavras no mesmo formato."""
    import urllib.error
    spec_t = importlib.util.spec_from_file_location("transcrever", ROOT / "scripts" / "transcrever.py")
    tr = importlib.util.module_from_spec(spec_t)  # novo: o teste anterior trocou o _call
    spec_t.loader.exec_module(tr)
    # 503 nas 3 tentativas = FalhaAssembly (antes: sys.exit, sem reserva)
    tries = []
    def urlopen_503(req, timeout=None):
        tries.append(1)
        raise urllib.error.HTTPError(req.full_url, 503, "x", {}, None)
    orig = tr.urllib.request.urlopen, tr.time.sleep
    tr.urllib.request.urlopen, tr.time.sleep = urlopen_503, (lambda s: None)
    try:
        tr._call("k", "GET", "/v2/x")
        raise AssertionError("devia falhar")
    except tr.FalhaAssembly as e:
        assert "503" in str(e) and len(tries) == 3
    finally:
        tr.urllib.request.urlopen, tr.time.sleep = orig
    # o whisper-cli com o comando da v0.7.2; tokens em pedaços e pontuação solta viram uma palavra, em ms
    seen = {}
    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        of = Path(cmd[cmd.index("-of") + 1])
        tok = lambda t, a, z, d: {"text": t, "offsets": {"from": a, "to": z}, "t_dtw": d}
        of.with_suffix(".json").write_text(json.dumps({"result": {"language": "en"}, "transcription": [{"tokens": [
            tok("[_BEG_]", 0, 0, -1), tok(" So", 0, 120, 5), tok(" Jap", 600, 900, 70), tok("an", 900, 1200, 95),
            tok(".", 1200, 1200, 120)]}]}))
        return type("R", (), {"returncode": 0, "stderr": ""})()
    orig_run, orig_model = tr.subprocess.run, tr.modelo_whisper
    tr.subprocess.run, tr.modelo_whisper = fake_run, (lambda: "/m/ggml-large-v3.bin")
    try:
        words, lang = tr.whisper(Path("/a.wav"))
    finally:
        tr.subprocess.run, tr.modelo_whisper = orig_run, orig_model
    assert seen["cmd"][:10] == ["whisper-cli", "-m", "/m/ggml-large-v3.bin", "-f", "/a.wav", "-l", "auto", "-dtw", "large.v3", "-nfa"], seen
    assert words == [{"text": "So", "start": 50, "end": 120}, {"text": "Japan.", "start": 700, "end": 1200}] and lang == "en", words
    # a decisão: com a AssemblyAI ok ela fica; sem chave, falha ou TRANSCREVER_MOTOR=whisper, o Whisper
    orig = tr.transcrever, tr.whisper
    tr.whisper = lambda a: ([{"text": "w", "start": 0, "end": 10}], "en")
    try:
        tr.transcrever = lambda a: (W, "en")
        assert tr.palavras(Path("/a.wav"))[2] == "AssemblyAI"
        def sem(a):
            raise tr.FalhaAssembly(tr.SEM_CHAVE)
        tr.transcrever = sem
        assert tr.palavras(Path("/a.wav"))[2] == "Whisper (reserva)"
        tr.transcrever = lambda a: (W, "en")
        os.environ["TRANSCREVER_MOTOR"] = "whisper"
        assert tr.palavras(Path("/a.wav")) == ([{"text": "w", "start": 0, "end": 10}], "en", "Whisper (reserva)")
    finally:
        os.environ.pop("TRANSCREVER_MOTOR", None)
        tr.transcrever, tr.whisper = orig
    # sem chave nenhuma, transcrever() não sai do processo: levanta para a reserva
    orig_ch = tr.chave
    tr.chave = lambda: None
    try:
        tr.transcrever(Path("/a.wav"))
        raise AssertionError("devia falhar")
    except tr.FalhaAssembly:
        pass
    finally:
        tr.chave = orig_ch


def test_rea_video_novo():
    """rea-video de 2026-12: source.path só com o nome (o caminho fica em $REA_VIDEO_HOME/sources.json) e aspects {}
    num vídeo de IA; a rea-virals acha o vídeo e refaz o resumo de luz, cor e plano pelos cortes."""
    import os
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        vid = td / "elsewhere" / "v.mp4"
        vid.parent.mkdir()
        vid.write_bytes(b"x")
        (td / "home").mkdir()
        (td / "home" / "sources.json").write_text(json.dumps({"abc": str(vid)}))
        old = os.environ.get("REA_VIDEO_HOME")
        os.environ["REA_VIDEO_HOME"] = str(td / "home")
        try:
            assert build.video_path({"source": {"path": "v.mp4", "sha256_head": "abc"}}, td / "out") == vid
            assert build.video_path({"source": {"path": "nada.mp4", "sha256_head": "zzz"}}, td / "out") == Path("nada.mp4")
        finally:
            os.environ.pop("REA_VIDEO_HOME", None) if old is None else os.environ.__setitem__("REA_VIDEO_HOME", old)
    lt = lambda r, s: {"measured": {"ratio": r, "key_side": "left"}, "result": {"setup": s, "setup_name": s + " n", "low_light": True}}
    b = {"aspects": {}, "shots": [
        {"duration": 10, "aspects": {"lighting": lt(1.4, "ambient_low_light"), "framing": {"measured": {"shot_size": "close-up"}, "result": {}},
                                     "grade": {"measured": {"sat": 0.3}, "result": {"look": "natural (close to the original colours)"}}}},
        {"duration": 2, "aspects": {"lighting": lt(3.0, "window"), "framing": {"measured": {"shot_size": "wide"}, "result": {}}}},
    ]}
    a = build.aspects_top(b)
    assert a["lighting"]["measured"]["ratio"] == 1.4 and a["lighting"]["setup"]["key"] == "ambient_low_light", a["lighting"]
    assert a["lighting"]["words"]["low_light"] is True
    assert a["grade"]["result"]["look"] == "natural", a["grade"]
    assert a["framing"]["shot_sizes"] == {"close-up": 0.833, "wide": 0.167}, a["framing"]
    assert build.aspects_top({"aspects": {"lighting": {"x": 1}}, "shots": []}) == {"lighting": {"x": 1}}
    m = build.extract_measured(b)
    assert m["light_grade"]["setup_key"] == "ambient_low_light" and m["light_grade"]["grade_look"].startswith("natural")


if __name__ == "__main__":
    sys.exit(main())
