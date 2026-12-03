---
name: rea-virals
description: Destrincha um vídeo viral para o dono REPRODUZIR no Flow, HeyGen ou SnapGen. Faz a decupagem corte a corte (gestos com o segundo exato, quem fala, causa → efeito), mede câmera, luz e cor, monta o enredo com molde adaptável e escreve um prompt por corte, tudo num relatório HTML em pt-BR. Use quando o dono mandar um vídeo e pedir "destrinche", "decupagem", "como reproduzir/refazer este vídeo", "analisa esse viral", "quero fazer um vídeo assim", ou falar em hook/corpo/fecho, fotografia ou câmera de um vídeo de referência.
---

# rea-virals: destrinchar um viral para reproduzir

O dono quer refazer o tipo de vídeo, não só entender. O relatório responde, para cada corte: o que acontece
(do primeiro ao último quadro, com o segundo de cada gesto), quem fala o quê, como a câmera se mexe, e o
prompt para gerar aquele corte com o AVATAR DO DONO (blueprint): a pessoa do vídeo não aparece no prompt, quem
aparece é o Look. Por cima: o enredo em partes (hook, corpo, fecho) com um molde para trocar o tema, o visual
geral (câmera, luz, cor) para filmar igual, e a seção "Gerar com o seu avatar" (quadros para o Look, um take por
corte, roteiro para colar no Flow), também gravada em `takes.json`.

Tudo em pt-BR. Só os prompts ficam em inglês.

**Regra que não se quebra:** gesto de menos de 1 s que muda o sentido não pode passar (tirar uma peça de roupa, um
tapa, uma piscada, uma careta). Quadros espaçados escondem o gesto: o hook é lido a cada 0,1 s, e cada corte é
descrito como causa → efeito.

## 0. Pré-requisitos

```bash
rea-video --help >/dev/null && ffmpeg -version >/dev/null && which whisper-cli && echo ok
```
- `rea-video`: a skill irmã. Sem ela, instale com `bash ~/Code/tools/rea-video/scripts/install_skill.sh`
  (repo `github.com/JuneYaooo/rea-video`).
- Modelo do Whisper: `$WHISPER_MODEL`, ou ache um com
  `find ~ -maxdepth 6 -name 'ggml-large*.bin' 2>/dev/null | head -1`.
- Pasta da skill (`SKILL_DIR`) = o "Base directory" que aparece ao carregar a skill. Os scripts estão em
  `$SKILL_DIR/scripts/`.

## 1. Pasta de trabalho

```bash
OUT="$(cd "$SKILL_DIR" && pwd -P)/out/<nome-curto>"   # ex.: out/hot-pursuit (out/ fica fora do git)
```

## 2. Medir com o rea-video (~2 min para 100 s de vídeo)

```bash
rea-video decompose <video> -o "$OUT" --lang en      # sem --vlm: quem olha as imagens é você e os agentes
rea-video summary "$OUT/breakdown.json"
```
Não leia o `breakdown.json` inteiro (é enorme). Os números saem no passo 4 (`build.py medidas`), que extrai:
- alerta de recompressão de plataforma (`transcoded`) e metadados (`provenance`), para não confundir falta de grão com IA;
- tabela por corte com transição (`cut`/`jump`/`dissolve`…), direção de câmera, presença de rosto e flag de texto queimado no quadro;
- luz (setup, direção, dureza, `bg_blur`, separação), cor (look + split-toning) e suporte de câmera;
- edição e som (`per_clip_audio`: se o áudio reseta por corte ou corre contínuo, BGM/BPM/tom/viradas, corte na batida/pausas, jump cuts, punch-ins, candidatos de SFX ancorados);
- embalagem para o Studio (`packaging`: cor hex/borda/caixa/animação das legendas, títulos/rótulos, stickers/PiP, âncoras na fala e lista de cortes com texto queimado no 1º/último quadro).

## 3. Transcrever, com o tempo de cada palavra

```bash
SRC="$OUT/stems/vocals.wav"; [ -f "$SRC" ] || SRC="<video>"
ffmpeg -v error -y -i "$SRC" -ar 16000 -ac 1 "$OUT/audio16k.wav"
whisper-cli -m "$WHISPER_MODEL" -f "$OUT/audio16k.wav" -l auto -dtw large.v3 -nfa -ojf -osrt -of "$OUT/transcript" >/dev/null 2>&1
```
- `-dtw` dá o tempo de cada palavra (`transcript.json`), e só funciona com `-nfa` (flash attention desligado). O
  nome vai com pontos e tem de casar com o modelo: `ggml-large-v3.bin` → `large.v3`; `ggml-medium.bin` → `medium`.
- Quando `stems/vocals.wav` existir, usar a voz separada limpa o Whisper sob música alta.

## 4. Achar os jump cuts e medir (~1 min)

O detector do rea-video não vê jump cut de talking head (a pessoa pula, o fundo fica: 3–9 % do quadro muda, abaixo
do limiar dele). O `cortes.py` acha, divide o que não cabe num take e escolhe o quadro do Look de cada corte:
```bash
PY="$(sed -n '1s/^#!//p' "$(command -v rea-video)")"   # o Python do rea-video (numpy, OpenCV, YuNet)
"$PY" -I "$SKILL_DIR/scripts/cortes.py" "$OUT"          # → cortes.json + cortes/cNNN.jpg, _first, _look
python3 "$SKILL_DIR/scripts/build.py" medidas "$OUT" --json   # números + trechos; grava medidas.json
```
- Jump cut = um quadro em que ≥ 2,5 % da imagem (fora da faixa de legenda) muda e os vizinhos a ±0,12 s mudam bem
  menos. Procura só em cortes com rosto. Medido em 2026-12-03: 10 de 10 num talking head de 45 s e 28 num de 137 s,
  todos conferidos quadro a quadro, nenhum falso.
- Divisão = um corte mais longo que 10 s, ou com mais fala do que o Omni diz em 10 s, é dividido na maior pausa
  (ou pontuação) entre 3 s e o limite.
- Desconfiou de um corte? `rea-video tiles <video> --start <t-0.15> --end <t+0.15> --every 0.0334` e olhe.
- Sem `cortes.json` tudo funciona como antes, com os cortes do rea-video.

## 5. Visão geral

Olhe `$OUT/storyboard.jpg` e `$OUT/audio.png` (voz, música, efeitos). Monte, à mão:
- o elenco: nomes que aparecem (lettering, falas) e aparência;
- uma frase sobre o vídeo.

## 6. Decupagem em paralelo (~10 min)

1. `python3 "$SKILL_DIR/scripts/build.py" brief "$OUT"` grava `$OUT/decup/brief.md` com vídeo, cortes e a fala de
   cada corte. Troque à mão os dois `{{ }}` que sobram (a frase sobre o vídeo e o elenco).
2. Lance os agentes **numa mensagem só** (`general-purpose`, em segundo plano), um por trecho da divisão que
   `build.py medidas` imprimiu (4 por padrão; vídeo curto, 2). Prompt de cada um:

   > Leia primeiro, inteiro: `<OUT>/decup/brief.md`. Seu trecho: cortes X a Y (t0 s a t1 s). Id do arquivo: `A` →
   > grave `<OUT>/decup/A.json`. [Só no A: É o hook: nos primeiros cortes use `--every 0.1`; diga exatamente o que
   > acontece e se há provocação, piada ou virada.] [Atenção especial: o que importa neste trecho.] Responda em pt-BR.

3. Enquanto esperam, não repita o trabalho deles. Pode adiantar o `base.json` (passo 7).
4. Quando o A voltar, **confira você mesmo os cortes do hook** nas imagens que ele gerou
   (`$OUT/decup/A_shot0*_*.jpg`). É a parte que o dono mais quer reproduzir.
5. Confira em cada JSON que `prompt_blueprint_en` não descreve a pessoa do vídeo (cabelo, rosto, roupa, etnia) e
   termina na linha `SPOKEN DIALOGUE …: "…"` (ou `NO DIALOGUE`).

## 7. `base.json`

Escreva `$OUT/decup/base.json` seguindo `references/base-guia.md` (exemplo real: `references/exemplo-base.json`):
- partes do enredo (hook / corpo / fecho), cada uma com a função e o molde;
- visual e câmera: números de `build.py medidas` em linguagem de gente (incl. setup/direção/dureza da luz, `bg_blur`, look/split-toning e aviso se houve recompressão de plataforma), os 4 regimes, bloco de câmera, faça e evite;
- bíblia visual, cenários, elenco (aparência em inglês para gerar a referência);
- ferramentas e edição/som/embalagem (áudio por corte vs contínuo de `per_clip_audio`, música/BPM/tom, corte na batida/pausas, SFX, estilo medido das legendas/overlays/stickers e âncoras na fala).

Aplique o que os agentes corrigiram: quem fala, gestos, aparência do elenco, SFX confirmados.
Cada número no texto tem de bater com `build.py medidas`. O que não foi medido vai escrito como inferido.
O `build.py relatorio` anexa automaticamente as medições completas (`medido`, incluindo miniaturas de stickers e avisos de `overlays_in_frames`) ao HTML.

## 8. Montar e conferir

```bash
python3 "$SKILL_DIR/scripts/build.py" relatorio "$OUT"   # → relatorio.html + takes.json; recusa decupagem incompleta
```
Confira no navegador antes de entregar (agent-browser numa aba sua):
- quantidade de `.clip` igual à de cortes;
- nenhuma imagem quebrada;
- nenhum erro no console;
- um print do hook.

Depois feche a sua aba e abra para o dono: `open -a "Microsoft Edge" "$OUT/relatorio.html"`.

## 9. Entregar

Resposta curta em pt-BR:
- o que o vídeo é, em uma frase;
- o que a decupagem achou que muda o sentido (gestos, quem fala);
- o caminho do relatório e do `takes.json`;
- o que é inferido;
- os riscos de geração (ex.: nudez recusada no Flow, takes que não cabem em 10 s).

Não cole JSON nem tabelas enormes. Ofereça o próximo passo, sem fazer: criar os Looks com o avatar dele
(`flow_looks_criar_e_acompanhar` do MCP ugc-gen: blueprint = a foto do avatar, fotos = `cortes/cNNN_look.jpg` dos
cenários; 0 crédito). Os takes de vídeo são pagos: só com o pedido dele.

## Não faça

- Descrever um corte só pelo 1º quadro ou pela folha de 4 quadros.
- Dar por medido o que é inferido (modelo usado, quem fala sem boca visível, intenção).
- Gerar vídeo pago para "testar o prompt" sem o dono pedir.
- Pôr vídeo, quadros ou `out/` no git: o repo é público.

## Arquivos

| Arquivo | Para quê |
|---|---|
| `scripts/build.py` | `medidas` (números + trechos), `brief` (brief dos agentes) e `relatorio` (HTML + `takes.json`) |
| `scripts/cortes.py` | Jump cuts que o rea-video não vê, divisão em takes, quadros e quadro do Look (Python do rea-video) |
| `scripts/template.html` | O relatório; os dados entram no lugar de `/*DATA*/null` |
| `references/brief-modelo.md` | Brief dos agentes de decupagem |
| `references/base-guia.md` | Campos do `base.json` e as ferramentas do dono (Flow, HeyGen, SnapGen, Studio) |
| `references/exemplo-base.json` | `base.json` real (paródia de reality, 45 cortes) |
| `tests/test_build.py` | `python3 tests/test_build.py` |
| `tests/test_cortes.py` | `"$PY" tests/test_cortes.py` (com o Python do rea-video) |
