---
name: rea-virals
description: Destrincha um vídeo viral para o dono REPRODUZIR no Flow, HeyGen ou SnapGen. Faz a decupagem corte a corte (gestos com o segundo exato, quem fala, causa → efeito), mede câmera, luz e cor, monta o enredo com molde adaptável e escreve um prompt por corte, tudo num relatório HTML em pt-BR. Use quando o dono mandar um vídeo e pedir "destrinche", "decupagem", "como reproduzir/refazer este vídeo", "analisa esse viral", "quero fazer um vídeo assim", ou falar em hook/corpo/fecho, fotografia ou câmera de um vídeo de referência.
---

# rea-virals: destrinchar um viral para reproduzir

O dono quer refazer o tipo de vídeo, não só entender. O relatório responde, para cada corte: o que acontece
(do primeiro ao último quadro, com o segundo de cada gesto), quem fala o quê, como a câmera se mexe, e o
prompt para gerar aquele corte com o AVATAR DO DONO (blueprint): a pessoa do vídeo não aparece no prompt, quem
aparece é o Look. Por cima: o enredo em partes (hook, corpo, fecho) com um molde para trocar o tema, o visual
geral (câmera, luz, cor) para filmar igual. O relatório abre com "Gerar", em 4 passos: Looks (os quadros e o prompt
do quadro), hook (quando há `hook/hook.json`: o vídeo do hook num pedido só, e corte a corte como reserva), corpo (roteiro e movimentos para colar no Flow, também
em `takes.json`) e Juntar e Studio; o resto fica fechado em "Detalhes técnicos".

Tudo em pt-BR. Só os prompts ficam em inglês.

**Regra que não se quebra:** gesto de menos de 1 s que muda o sentido não pode passar (tirar uma peça de roupa, um
tapa, uma piscada, uma careta). Quadros espaçados escondem o gesto: o hook é lido a cada 0,1 s, e cada corte é
descrito como causa → efeito.

## 0. Pré-requisitos

```bash
rea-video --help >/dev/null && ffmpeg -version >/dev/null && echo ok
```
- `rea-video`: a skill irmã. Sem ela, instale com `bash ~/Code/tools/rea-video/scripts/install_skill.sh`
  (repo `github.com/JuneYaooo/rea-video`).
- Chave da AssemblyAI (a fala): `ASSEMBLYAI_API_KEY` no ambiente, ou a que o UGC Factory guardou neste Mac
  (Ajustes › Transcrição → Keychain, serviço `ugc-factory.assemblyai`). O `transcrever.py` acha sozinho. Custa
  US$ 0,21 por hora de áudio.
- Reserva sem rede ou sem chave: `whisper-cli` (whisper.cpp) com o `ggml-large-v3.bin` (`$WHISPER_MODEL`, senão
  `~/.cache/whisper.cpp/` ou `~/Code/apps/video-editor/models/`).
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
ffmpeg -v error -y -i "<video>" -vn -ar 16000 -ac 1 "$OUT/audio16k.wav"
python3 "$SKILL_DIR/scripts/transcrever.py" "$OUT/audio16k.wav" "$OUT/transcript"   # → transcript.json + .srt
```
- AssemblyAI (`assemblyai-stt-3-7`, o modelo do UGC Factory e do Copy Hub), idioma detectado. A transcrição é
  apagada na AssemblyAI logo depois de lida.
- Reserva: sem chave, ou com a AssemblyAI fora (rede, 5xx/429 depois de 3 tentativas, prazo, chave recusada), o
  script roda sozinho o comando da v0.7.2, `whisper-cli -m <ggml-large-v3.bin> -f audio16k.wav -l auto -dtw large.v3
  -nfa -ojf`, no MESMO áudio original, e grava os mesmos arquivos. A última linha diz qual motor rodou
  (`· AssemblyAI` ou `· Whisper (reserva)`, com o motivo antes): diga ao dono quando foi a reserva.
  `TRANSCREVER_MOTOR=whisper` força a reserva.
- Nunca o Whisper em `stems/vocals.wav`: medido em 2026-12-19, ele repete frases em loop na voz separada. A reserva
  sai sem pontuação e em minúsculas, e numa música errou o idioma (`nn`) e inventou a letra: confira a fala.
- `transcript.json` sai no formato do `whisper-cli -ojf` (um token por palavra, `t_dtw` = onde ela começa): é o que
  o `build.py` e o `cortes.py` leem.
- O áudio original basta: a AssemblyAI mantém as palavras sob música de fundo (o Whisper precisava de `stems/vocals.wav`).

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
python3 "$SKILL_DIR/scripts/build.py" relatorio "$OUT"   # → relatorio.html + takes.json + eventos.json; recusa decupagem incompleta
```
`eventos.json` (+ `eventos/evNN.png`, o recorte pela `caixa`) lista o que aparece por cima da pessoa, cada evento
preso na FRASE da fala em que entra (`frase` + `dt`) e na em que sai (`frase_fim` + `dt_fim`), não no segundo: o clone
fala em outro ritmo (medido: 1,6× mais devagar, e o segundo do original errou 8,4 s na mediana; a frase, 15 de 15). A
frase tem 2+ palavras e é a primeira vez que aquilo é dito; `frase_unica: false` = não achou uma frase única até 5
palavras, confira à mão. Sem `eventos_na_tela` na decupagem, só entram os stickers que o rea-video recortou.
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
- o caminho do relatório, do `takes.json` e do `eventos.json` (quantos eventos de tela, e os que não têm frase única);
- o que é inferido;
- os riscos de geração (ex.: nudez recusada no Flow, takes que não cabem em 10 s).

Não cole JSON nem tabelas enormes. Ofereça o próximo passo, sem fazer: criar os Looks com o avatar dele
(`flow_looks_criar_e_acompanhar` do MCP ugc-gen: blueprint = a foto do avatar, fotos = `cortes/cNNN_look.jpg` dos
cenários; 0 crédito). Os takes de vídeo são pagos: só com o pedido dele.

## 10. Gerar com o avatar (só quando o dono pedir)

O caminho provado em 2026-12-03 (vídeo de 137 s, 35 cortes, blueprint = uma ficha de personagem). Do relatório, a
geração usa só: os quadros (`cortes/`), `hook/hook.json` (+ `hook/original.mp4`) e `takes.json` (`roteiro_flow` + `movimentos`). O resto é
para conferir e para o Studio (textos, legendas, sons).

1. Coleção: `flow_colecao_gerir` `criar`, depois `definir_blueprint` com a foto do avatar.
2. Hook: os passos 3–8 de "Só o hook" abaixo (o vídeo do hook como ingrediente, num pedido só; corte a corte só
   como reserva). Look do corpo: `flow_looks_criar_e_acompanhar` com a foto `cortes/cNNN_look.jpg` do cenário (o
   `scenes[].shot` do `base.json`) e prompt = `prompt_quadro`.
3. Escolha os Looks olhando, ao lado do quadro original: a mesma pose e os mesmos objetos; o rosto do avatar, não o da
   pessoa do vídeo (1 de 14 puxou o rosto original); a luz do rosto igual à do quadro (um Look 44% mais claro fez o
   rosto "acender" no corte). Peça 2–4 por quadro (0 crédito) e aprove um.
4. Corpo: `flow_roteiro_gerar` em Âncora (`ancora` = o Look do corpo, `continuidade: anchor`, `ritmo: fast`,
   `duracao: 10`), `roteiro` = `roteiro_flow`, `direcao: {moves: movimentos}`. Primeiro `limite: 2` e confira a
   imagem e a fala, depois o roteiro inteiro. Se o hook foi feito à parte e tem fala, tire as falas dele do
   começo do roteiro e dos movimentos.
5. Recusa "bloqueado pela política": refaça uma vez (`flow_job_agir` `redo`). Recusou de novo é o texto da fala (sem a
   linha de movimento recusou igual): troque o mínimo de palavras e diga ao dono quais (ex.: "right now" saiu).
6. `flow_finalizar_video` `juntar` (corta os silêncios), junte o hook na frente com ffmpeg e rode
   `build.py comparar "$OUT" <final.mp4>`. Mostre ao dono o lado a lado, os créditos gastos e o que mudou no texto.

## Só o hook (o vídeo como ingrediente)

Quando o dono quer só o começo ("só o hook", "o começo desse vídeo"), ou para testar antes do vídeo inteiro.
**Padrão, quando há pessoa em cena e o hook tem 3–15 s:** o VÍDEO do hook vai ao Flow como ingrediente, num pedido
só, e o Flow o redesenha com o avatar. Tudo pelo MCP `ugc-gen`, na conta rheav7.

Medido em 2026-12-10 (rheav7, hook de 8,2 s com 4 cortes e texto queimado, avatar "Megan"):
- O Flow (Omni 1.2 Flash) aceita vídeo como ingrediente. A duração segue a origem (3–15 s). Custa 3 cr por segundo
  por tomada (8 s × 2 tomadas = 48 cr). A tomada sai MUDA.
- Vídeo de pessoa real COM faixa de áudio é recusado ("Our policies prevent editing or generating speech for people
  in uploaded videos"), com os créditos devolvidos, mesmo num trecho em silêncio. Sem a faixa passa. O app tira o
  áudio sozinho: mande o arquivo com áudio.
- O estilo do prompt decide. A receita de "edição" (o app escreve) manteve o movimento: cabeça lado a lado com
  correlação 0,89–0,98, cima-baixo 0,76–0,85, os 4 cortes no mesmo pedido, texto queimado removido. O estilo "só a
  performance / Hook Cloner" escorregou (0,30–0,75) e trocou os cortes por movimento contínuo.
- Sem 1º quadro a pele escorrega para a do criador (L* da bochecha caiu de ≈55 para 37–40). Com o 1º quadro do
  avatar já na cena como imagem 2, a pele ficou em L* 55–57 nos 4 cortes.

1. Passos 1 a 4 como acima (rea-video, `transcrever.py`, `cortes.py`). Olhe `medidas` e o storyboard e decida onde o hook
   acaba: o fim de um corte, em geral até a 1ª frase ou o 1º bloco visual (3–8 s).
2. `python3 "$SKILL_DIR/scripts/build.py" brief "$OUT" --ate <s>`: o brief só com os cortes do hook. Um agente só
   (`A`), com `--every 0.1` em todos os cortes e quadro a quadro (1/30 s) em cada salto.
3. `python3 "$SKILL_DIR/scripts/build.py" hook "$OUT" --ate <s>` corta `$OUT/hook/original.mp4` (o hook, COM áudio: o
   passo 7 tira a voz dele) e grava `$OUT/hook/hook.json`: `video_origem` (esse arquivo), `um_pedido` (true = 3–15 s)
   e, por corte, o 1º quadro (`quadro`), o prompt, a fala e a duração (os três últimos só para a reserva).
4. Um 1º quadro (0 cr): `flow_gerar_imagens({ colecao, referencias: [<blueprint da coleção>, <cortes[0].quadro>],
   prompts: [<🪄 Avatar na cena>], quantidade: 2 })` e escolha uma. O prompt é o 🪄 Avatar na cena do app; sem ele à
   mão, `prompt_quadro` do `hook.json` (imagem 1 = o avatar, imagem 2 = o quadro). Só blueprints e looks das coleções
   que já estão no app (`flow_contas_e_colecoes`); nunca uma imagem solta.
5. Um pedido: `flow_gerar_video({ colecao, video_origem: <hook/original.mp4>, primeiro_quadro: <id da imagem do
   passo 4>, quantidade: 2, nome })`. Sem `prompt` (o app escreve o prompt de edição; um `prompt` aqui é só uma
   instrução a mais) e sem `duracao` (segue a origem). A 1ª chamada é a cotação (3 cr/s por tomada): diga o custo ao
   dono antes de confirmar.
6. Conferir cada tomada: `flow_conferir_tomada({ tomada, video_origem, referencia_pele: <imagem do passo 4> })`.
   Movimento ok: lado a lado ≥ 0,85 e cima-baixo ≥ 0,70. Pele ok: até 8 pontos de L* da referência. Tomada que falha
   é refeita (uma vez) ou relatada; nunca entregue calada.
7. Fala (só se o original fala). A tomada sai muda e cobre só a parte VISUAL. Foi assim o clone que o dono aprovou
   (2026-12-10, hook 4 da Megan, 60 cr):
   a. Fim da parte visual: se nos últimos 0,6 s houver troca de cena ou flash
      (`ffmpeg -ss <fim−0,6> -t 0.65 -i <vídeo> -vf "select='gt(scene,0.25)',showinfo" -f null -` mostra `pts_time`),
      corte 0,05 s antes; senão o Flow redesenha o flash e o texto do plano seguinte. Com `hook_origem` o app já
      faz isso.
   b. Voz: `flow_colecao_gerir({ acao: "detalhar" })`; Bíblia sem Voz = `sugerir_voz` e `salvar_biblia` com
      `biblia_com_a_voz` (0 cr). Nunca a voz do criador nem ElevenLabs (`flow_voz_da_origem` é só do Low Priority).
   c. Âncora: a fala no MESMO plano = o último quadro da tomada (`ffmpeg -sseof -0.1 -i <tomada> -frames:v 1 <png>`).
      O original corta para OUTRO plano na fala (o comum) = o quadro 0,5 s depois do começo da fala vira um Look como
      no passo 4 (×4, 0 cr), com a MESMA roupa do Look do passo 4 escrita no prompt e nenhum texto.
   d. `flow_roteiro_gerar({ colecao, roteiro: <a fala, literal>, ancora, continuidade: "anchor", ritmo: "medium",
      duracao: 10, resolucao: "720p", conta })`: a cena sai do tamanho da fala (8 s = 24 cr).
   e. Confira as palavras (o app grava `<take>.mp4.words.*.json` ao lado do take). Faltou palavra = de novo. Anote o
      começo da 1ª (A) e o fim da última (B): o Flow deixa ~1 s mudo no começo.
   f. Junte a muda (0 → V, antes do flash, com silêncio) e a falada (A−0,15 → B+0,3), 30 fps, 720×1280:
      ```bash
      ffmpeg -i muda.mp4 -i falada.mp4 -f lavfi -t V -i anullsrc=r=48000:cl=stereo -filter_complex \
      "[0:v]trim=0:V,setpts=PTS-STARTPTS,fps=30,scale=720:1280,setsar=1[v0];\
      [1:v]trim=A0:B1,setpts=PTS-STARTPTS,fps=30,scale=720:1280,setsar=1[v1];\
      [1:a]atrim=A0:B1,asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo[a1];\
      [v0][2:a][v1][a1]concat=n=2:v=1:a=1[v][a]" \
      -map "[v]" -map "[a]" -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart final.mp4
      ```
   O que deu a qualidade: os dois planos e a emenda no mesmo lugar do original; lugar e roupa iguais no 1º quadro, com
   um toque só; a MESMA roupa nas duas partes; a fala ancorada no plano dela; o flash e o silêncio do começo aparados.
8. Entregar: o vídeo juntado e o lado a lado com o original
   (`python3 "$SKILL_DIR/scripts/build.py" comparar "$OUT" <tomada.mp4> --ate <s>`, ffmpeg hstack), com os números
   do passo 6 e os créditos gastos.

Regras:
- Tudo na conta rheav7.
- Se o Flow mostrar "Rights to use this video", aceite ("I agree, do not show again").
- Diga o custo antes de gastar (vídeo e voz).
- Hook com mais de 15 s: vai pela reserva, ou é dividido em trechos de até 15 s (um pedido por trecho).

### Reserva: corte a corte (um Look e um take por corte)

Só quando o vídeo é recusado, ninguém aparece no hook, ou ele passa de 15 s. Diga ao dono que foi pela reserva e por
quê. Depois dos passos 1–3 acima:

4. No Flow (0 crédito): `flow_looks_criar_e_acompanhar` com blueprint = a foto do avatar, fotos = o
   `quadro` de cada corte e **prompt = `prompt_quadro`**. O prompt padrão de Look refaz a pose para o HeyGen (uma mão
   só) e desmonta a cena. Escolha um Look por corte.
5. Um take por corte: `flow_gerar_video` com `primeiro_quadro` = o Look do corte, `prompt` = o do corte, `duracao` =
   `gerar_s` (pago: Omni 1.2 a 720p custa 3 cr/s).
6. `python3 "$SKILL_DIR/scripts/build.py" hook "$OUT" --montar take1.mp4 take2.mp4 …` (na ordem; com fala, o fim da
   fala sai da AssemblyAI, ou do Whisper na reserva): apara cada take (sem fala: a duração do corte original; com fala: até o fim da fala) e junta em
   `hook/hook.mp4`, com `hook/lado-a-lado.mp4` (original | reprodução) e `hook/quadros.jpg` (um quadro a cada 0,5 s
   dos dois). Mostre ao dono o lado a lado.

`build.py comparar "$OUT" <video> [--ate <s>]` faz o lado a lado (em `comparar/`) de qualquer reprodução, também do
vídeo inteiro.

## Não faça

- Descrever um corte só pelo 1º quadro ou pela folha de 4 quadros.
- Dar por medido o que é inferido (modelo usado, quem fala sem boca visível, intenção).
- Gerar vídeo pago para "testar o prompt" sem o dono pedir.
- Refazer o hook corte a corte quando o vídeo como ingrediente serve (pessoa em cena, 3–15 s).
- Escrever um prompt de "performance" para o vídeo de origem: o app escreve o de edição.
- Pôr vídeo, quadros ou `out/` no git: o repo é público.

## Arquivos

| Arquivo | Para quê |
|---|---|
| `scripts/build.py` | `medidas` (números + trechos), `brief` (brief dos agentes), `relatorio` (HTML + `takes.json`), `hook` (`hook.json` + `original.mp4`; `--montar` na reserva) e `comparar` (lado a lado) |
| `eventos.json` (saída) | Eventos de tela por frase da fala: o Studio do ugc-factory os importa como stickers ancorados |
| `scripts/transcrever.py` | A fala pela AssemblyAI (reserva: Whisper large-v3 local): `transcript.json` (tempo de cada palavra) e `transcript.srt` |
| `scripts/cortes.py` | Jump cuts que o rea-video não vê, divisão em takes, quadros e quadro do Look (Python do rea-video) |
| `scripts/template.html` | O relatório; os dados entram no lugar de `/*DATA*/null` |
| `references/brief-modelo.md` | Brief dos agentes de decupagem |
| `references/base-guia.md` | Campos do `base.json` e as ferramentas do dono (Flow, HeyGen, SnapGen, Studio) |
| `references/exemplo-base.json` | `base.json` real (paródia de reality, 45 cortes) |
| `tests/test_build.py` | `python3 tests/test_build.py` |
| `tests/test_cortes.py` | `"$PY" tests/test_cortes.py` (com o Python do rea-video) |
