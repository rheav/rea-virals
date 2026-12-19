"""rea-virals · a fala com o tempo de cada palavra: AssemblyAI, e o Whisper large-v3 local como reserva.

Mesmo modelo e mesmas chamadas do UGC Factory e do Copy Hub (assemblyai-stt-3-7): envia o áudio, pede a transcrição,
espera, lê e APAGA a transcrição na AssemblyAI. Grava <prefixo>.json no formato do `whisper-cli -ojf` (um token por
palavra, `t_dtw` = onde a palavra começa), que o build.py e o cortes.py leem, e <prefixo>.srt.

Chave: ASSEMBLYAI_API_KEY no ambiente; senão a que o UGC Factory guardou neste Mac (Ajustes › Transcrição → Keychain,
serviço `ugc-factory.assemblyai`). A chave nunca é impressa.

Reserva: sem chave, ou com a AssemblyAI fora (rede, 5xx/429 depois das tentativas, prazo, chave recusada), roda o
`whisper-cli` com o ggml-large-v3 (WHISPER_MODEL, senão os caminhos de MODELOS_WHISPER) no MESMO áudio, o original,
nunca a voz separada (stems/vocals.wav: medido em 2026-12-19, o Whisper repete frases em loop nela), e grava os mesmos
arquivos. TRANSCREVER_MOTOR=whisper força a reserva. A saída diz qual motor rodou.

Uso:
  python3 scripts/transcrever.py <audio.wav> <prefixo>     ex.: "$OUT/audio16k.wav" "$OUT/transcript"
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "https://api.assemblyai.com"
MODEL = "assemblyai-stt-3-7"  # o do UGC Factory (AAI_MODEL); sem ele a conta cai num modelo descontinuado
KEYCHAIN_SERVICE = "ugc-factory.assemblyai"
SEM_CHAVE = "sem chave (cole uma no UGC Factory, Ajustes › Transcrição, ou defina ASSEMBLYAI_API_KEY)"
MODELOS_WHISPER = ("~/.cache/whisper.cpp/ggml-large-v3.bin", "~/Code/apps/video-editor/models/ggml-large-v3.bin")


class FalhaAssembly(Exception):
    """A AssemblyAI não deu a transcrição: o motivo vai na mensagem, e o Whisper assume."""


def chave() -> str | None:
    k = os.environ.get("ASSEMBLYAI_API_KEY", "").strip()
    if k:
        return k
    # shortcut: o 1º item do Keychain, não a ordem de reserva do UGC Factory; ler a lista dele se houver várias chaves
    r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                       capture_output=True, text=True, timeout=10, check=False)
    return None if r.returncode or not r.stdout.strip() else r.stdout.strip()


def _call(key: str, method: str, path: str, body: bytes | None = None, ctype: str | None = None) -> dict:
    """Uma chamada, com 3 tentativas em 429 / 5xx / rede."""
    for tentativa in range(1, 4):
        req = urllib.request.Request(BASE + path, data=body, method=method, headers={"authorization": key})
        if ctype:
            req.add_header("content-type", ctype)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            txt = e.read().decode("utf-8", "replace")[:200]
            if (e.code == 429 or e.code >= 500) and tentativa < 3:
                time.sleep(2 ** tentativa)
                continue
            if e.code in (401, 403):
                raise FalhaAssembly(f"chave recusada ({e.code}): confira no UGC Factory (Ajustes › Transcrição)") from e
            raise FalhaAssembly(f"HTTP {e.code}: {txt}") from e
        except (urllib.error.URLError, OSError) as e:  # rede e prazo do socket (TimeoutError)
            if tentativa == 3:
                raise FalhaAssembly(f"rede: {getattr(e, 'reason', e)}") from e
            time.sleep(tentativa)
    raise AssertionError("inalcançável")


def transcrever(audio: Path, key: str | None = None) -> tuple[list[dict], str | None]:
    """[{text, start, end}] em ms (pontuação grudada na palavra) e o idioma detectado."""
    key = key or chave()
    if not key:
        raise FalhaAssembly(SEM_CHAVE)
    data = audio.read_bytes()
    prazo = time.time() + max(120.0, len(data) / 32_000 * 3)
    up = _call(key, "POST", "/v2/upload", data, "application/octet-stream")
    sub = _call(key, "POST", "/v2/transcript", json.dumps(
        {"audio_url": up["upload_url"], "speech_models": [MODEL], "language_detection": True}).encode(), "application/json")
    try:
        espera = 1.0
        while True:
            time.sleep(espera)
            tr = _call(key, "GET", f"/v2/transcript/{sub['id']}")
            if tr.get("status") == "completed":
                words = [{"text": w["text"], "start": w["start"], "end": w["end"]} for w in tr.get("words") or []]
                return words, tr.get("language_code")
            if tr.get("status") == "error":
                raise FalhaAssembly(f"não transcreveu: {tr.get('error') or 'erro sem mensagem'}")
            if time.time() > prazo:
                raise FalhaAssembly("não respondeu a tempo")
            espera = min(5.0, espera * 1.5)
    finally:
        try:  # nada fica na AssemblyAI, nem quando algo falhou
            _call(key, "DELETE", f"/v2/transcript/{sub['id']}")
        except (SystemExit, Exception):  # noqa: BLE001
            pass


def modelo_whisper() -> str:
    for m in (os.environ.get("WHISPER_MODEL", ""), *MODELOS_WHISPER):
        if m and Path(m).expanduser().is_file():
            return str(Path(m).expanduser())
    sys.exit("sem a AssemblyAI e sem o modelo do Whisper: defina WHISPER_MODEL (o ggml-large-v3.bin) ou "
             "ASSEMBLYAI_API_KEY")


def whisper(audio: Path) -> tuple[list[dict], str | None]:
    """A reserva: o comando da v0.7.2 (`-dtw` dá onde cada palavra começa e só funciona com `-nfa`), lido pelo
    whisper_words do build.py e devolvido como as palavras da AssemblyAI ({text, start, end} em ms)."""
    model = modelo_whisper()
    preset = "large.v3" if "large-v3" in model and "turbo" not in model else ("large.v3.turbo" if "turbo" in model else "medium")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build import whisper_words  # noqa: E402
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(["whisper-cli", "-m", model, "-f", str(audio), "-l", "auto", "-dtw", preset, "-nfa", "-ojf",
                            "-of", str(Path(tmp) / "transcript")], capture_output=True, text=True, check=False)
        if r.returncode or not (Path(tmp) / "transcript.json").is_file():
            sys.exit(f"o Whisper falhou ({r.returncode}): {r.stderr.strip()[-300:]}")
        lang = (json.loads((Path(tmp) / "transcript.json").read_text()).get("result") or {}).get("language")
        ws = whisper_words(Path(tmp))
    out = []
    for w in ws:
        start = round(w["t"] * 1000)
        out.append({"text": w["word"], "start": start, "end": max(start, round(w["end"] * 1000))})
    return out, lang


def palavras(audio: Path) -> tuple[list[dict], str | None, str]:
    """As palavras pela AssemblyAI; sem chave ou com ela fora, pelo Whisper. O 3º item diz qual motor rodou."""
    try:
        if os.environ.get("TRANSCREVER_MOTOR", "").strip().lower() == "whisper":
            raise FalhaAssembly("TRANSCREVER_MOTOR=whisper")
        words, lang = transcrever(audio)
        return words, lang, "AssemblyAI"
    except FalhaAssembly as e:
        print(f"AssemblyAI fora ({e}): Whisper large-v3 no áudio original", file=sys.stderr)
    words, lang = whisper(audio)
    return words, lang, "Whisper (reserva)"


def linhas(words: list[dict]) -> list[list[dict]]:
    """As palavras em linhas: fim de frase, pausa de mais de 0,7 s, vírgula depois de 10 palavras, ou 20 palavras."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        longa = (len(cur) >= 10 and re.search(r"[,;:]$", w["text"])) or len(cur) >= 20
        if nxt is None or re.search(r"[.?!…][\"”')\]]*$", w["text"]) or nxt["start"] - w["end"] > 700 or longa:
            out.append(cur)
            cur = []
    return out


def whisper_json(words: list[dict], lang: str | None, modelo: str = MODEL) -> dict:
    """O formato do `whisper-cli -ojf`: texto com espaço na frente, offsets em ms e t_dtw em centésimos."""
    return {"model": {"type": modelo}, "result": {"language": lang or "auto"}, "transcription": [
        {"offsets": {"from": ln[0]["start"], "to": ln[-1]["end"]},
         "text": "".join(f" {w['text']}" for w in ln),
         "tokens": [{"text": f" {w['text']}", "offsets": {"from": w["start"], "to": w["end"]},
                     "t_dtw": round(w["start"] / 10)} for w in ln]}
        for ln in linhas(words)]}


def srt(words: list[dict]) -> str:
    def ts(ms: int) -> str:
        return f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return "\n".join(f"{i}\n{ts(ln[0]['start'])} --> {ts(ln[-1]['end'])}\n{' '.join(w['text'] for w in ln)}\n"
                     for i, ln in enumerate(linhas(words), 1))


def gravar(audio: Path, prefixo: Path) -> tuple[Path, str]:
    words, lang, motor = palavras(audio)
    modelo = MODEL if motor == "AssemblyAI" else "whisper-cli"
    prefixo.with_suffix(".json").write_text(json.dumps(whisper_json(words, lang, modelo), ensure_ascii=False),
                                            encoding="utf-8")
    prefixo.with_suffix(".srt").write_text(srt(words), encoding="utf-8")
    return prefixo.with_suffix(".json"), motor


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    p, motor = gravar(Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser())
    print(f"{p} · {sum(len(s['tokens']) for s in json.loads(p.read_text())['transcription'])} palavras · {motor}")
