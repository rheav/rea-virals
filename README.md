# rea-virals

Skill de agente (Claude Code, Codex) que destrincha um vídeo viral para reproduzir no Flow, HeyGen ou SnapGen.

Recebe um vídeo e entrega um relatório HTML em português:
- **Enredo** em partes (hook, corpo, fecho), cada uma com um molde para trocar pelo seu tema.
- **Corte a corte**, inclusive os jump cuts de talking head que o rea-video não vê (`scripts/cortes.py`):
  - os quadros do corte;
  - cada gesto com o segundo exato, e quem fala o quê;
  - como a câmera se mexe;
  - onde gerar (Flow, HeyGen) e o prompt em inglês para refazer o corte com o **seu avatar** (blueprint).
- **Gerar** (no topo, em 4 passos, com onde clicar no app): os quadros e o prompt para os Looks, o hook (quando há
  `hook/hook.json`: o vídeo do hook num pedido só, e corte a corte como reserva), o roteiro e os movimentos para colar no Flow (também em `takes.json`), Juntar e o que
  fica para o Studio. O resto do relatório fica fechado em "Detalhes técnicos".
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
Requer `rea-video`, `ffmpeg`, Python ≥ 3.10 e uma chave da AssemblyAI (`ASSEMBLYAI_API_KEY`, ou a do UGC Factory no
Keychain, serviço `ugc-factory.assemblyai`). Sem chave ou sem rede, a fala sai do `whisper-cli` local com o
`ggml-large-v3.bin` (`WHISPER_MODEL`).

## Usar

Peça ao agente: "destrincha este vídeo: ~/Downloads/video.mp4". O passo a passo está em [SKILL.md](SKILL.md).

Só o hook: "reproduz só o hook deste vídeo com o meu avatar". O agente decupa só os primeiros cortes, quadro a quadro,
corta `hook/original.mp4` e grava `hook/hook.json`. Padrão (pessoa em cena, 3–15 s): o vídeo do hook vai ao Flow como
ingrediente, num pedido só, com um 1º quadro do avatar já na cena; cada tomada é conferida (movimento e pele) e ganha
a fala num pedido normal do Flow com a voz da Bíblia. Reserva (vídeo recusado, ninguém em cena, mais de 15 s): um Look e um take por corte, e
`build.py hook --montar` apara e junta. Nos dois, sai o original ao lado para comparar.
Os destrinches ficam em `out/<nome>/` (fora do git).

## Teste

```bash
python3 tests/test_build.py
PY="$(sed -n '1s/^#!//p' "$(command -v rea-video)")"; "$PY" tests/test_cortes.py   # com o Python do rea-video
```
