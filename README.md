# rea-virals

Skill de agente (Claude Code, Codex) que destrincha um vídeo viral para reproduzir no Flow, HeyGen ou SnapGen.

Recebe um vídeo e entrega um relatório HTML em português:
- **Enredo** em partes (hook, corpo, fecho), cada uma com um molde para trocar pelo seu tema.
- **Corte a corte**, inclusive os jump cuts de talking head que o rea-video não vê (`scripts/cortes.py`):
  - os quadros do corte;
  - cada gesto com o segundo exato, e quem fala o quê;
  - como a câmera se mexe;
  - onde gerar (Flow, HeyGen) e o prompt em inglês para refazer o corte com o **seu avatar** (blueprint).
- **Gerar com o seu avatar**: o quadro de cada cenário para o Look, um take por corte com a fala e a duração que cabe
  no Omni 1.2, o roteiro para colar no Flow e os movimentos (também em `takes.json`).
- **Visual e câmera**:
  - o que foi medido: altura da câmera, tamanho do plano, suporte, tremor, cadência, cor (incl. look/split-toning), luz (setup, direção, dureza, profundidade `bg_blur`) e alerta de recompressão de plataforma;
  - os 4 jeitos de mexer a câmera, com o prompt de cada um;
  - bíblia visual, cenários, faça e evite.
- **Elenco** com prompts de aparência, **ferramentas**, **edição, som e embalagem (Studio)** (áudio por corte vs contínuo, BGM/BPM/tom, corte na batida/pausas, SFX ancorados, estilo medido das legendas, stickers/PiP, âncoras na fala e aviso de texto nos quadros de referência) e o **roteiro completo**.

Usa o [rea-video](https://github.com/JuneYaooo/rea-video) para medir. O agente e alguns subagentes olham os
quadros (o hook a cada 0,1 s) e escrevem a decupagem.

## Instalar

```bash
git clone https://github.com/rheav/rea-virals ~/Code/tools/rea-virals
bash ~/Code/tools/rea-virals/install.sh
```
Requer `rea-video`, `ffmpeg`, `whisper-cli` (whisper.cpp) com um modelo `ggml-*.bin`, e Python ≥ 3.10.

## Usar

Peça ao agente: "destrincha este vídeo: ~/Downloads/video.mp4". O passo a passo está em [SKILL.md](SKILL.md).

Só o hook: "reproduz só o hook deste vídeo com o meu avatar". O agente decupa só os primeiros cortes, quadro a quadro,
e grava `hook/hook.json`. Nele, cada corte tem o 1º quadro, que vira o Look do avatar na mesma pose, e o prompt do
take. Depois `build.py hook --montar` apara os takes gerados e junta tudo, com o original ao lado para comparar.
Os destrinches ficam em `out/<nome>/` (fora do git).

## Teste

```bash
python3 tests/test_build.py
PY="$(sed -n '1s/^#!//p' "$(command -v rea-video)")"; "$PY" tests/test_cortes.py   # com o Python do rea-video
```
