# Como escrever `decup/base.json`

`base.json` é a análise geral do vídeo. O relatório junta isto com a decupagem corte a corte (`decup/A.json`…)
e com as medições do rea-video. Exemplo completo, de um vídeo real: `references/exemplo-base.json`.
Texto em pt-BR; prompts (`prompt`, `look`, `bible`, `camblock`) em inglês.

## Campos

| Campo | O que é |
|---|---|
| `title`, `file` | Nome curto do vídeo e nome do arquivo |
| `one` | Uma frase: o que é e qual é a história |
| `how` | Como foi feito, marcando o que é **inferido** e o que é **medido** |
| `stats` | Pílulas: duração, formato, nº de cortes, s por corte, cortes/min, música |
| `parts` | As partes da história, em ordem (ver abaixo) |
| `molde` | O molde inteiro em uma frase, com `<b>` nas peças que fazem funcionar (opcional) |
| `camera` | Visual e câmera (ver abaixo) |
| `bible` | Bíblia visual em inglês: o que entra igual em todo prompt (lugar, paleta, luz, elenco, 9:16, sem texto) |
| `scenes` | Cenários: `name`, `shot` (corte de exemplo: o quadro dele vira a foto do Look, escolha um de frente e nítido), `parts`, `look` (pt), `prompt` (en) |
| `cast` | Personagens: `name`, `shot`, `role` (pt), `look` (en, para gerar a imagem de referência) |
| `tools` | Linhas `[o quê, ferramenta, modo, prateleira do Studio]` |
| `tools_note` | O que não foi testado nas ferramentas (opcional) |
| `edit` | Linhas `[tema, texto]`: ritmo (cortes/min, batida, pausas, jump cuts/punch-ins), corte/transições, áudio por corte (`per_clip_audio`), música (BPM, tom, trechos), SFX, legenda (cor hex, borda/caixa, animação), textos/títulos, stickers/PiP, âncoras na fala, voz |

### `parts`
`{"id","g","name","t":[início,fim],"shots":[…],"func","molde"}`
- `g` = `hook`, `body` ou `fecho`. Os ids costumam ser H1, H2…, B1…, F1….
- As partes cobrem **cada corte exatamente uma vez** (o build confere).
- `func`: o que acontece nesta parte, com os gestos que a decupagem achou.
- `molde`: a regra para trocar pelo tema do dono, com `<b>` no que é essencial. Ex.: "<b>uma provocação</b> e logo
  em seguida <b>a reação física do protagonista</b>, cortando no meio da ação".

### `camera`
- `intro`: uma frase sobre que câmera o vídeo imita.
- `numbers`: linhas `[tema, texto]` com os números de `build.py medidas` traduzidos para gente: altura da câmera,
  tamanho do plano, suporte de câmera, tremor, cadência (24→30), imagem (ruído/grão — avisando se houve recompressão de
  plataforma!), cor (look, calor, saturação, contraste, brancos, split-toning), luz (setup medido, contraste de luz,
  direção, dureza, profundidade de campo `bg_blur` e separação sujeito/fundo).
- `regimes`: SEMPRE os 4 ids `travada`, `deriva`, `acao`, `imagem` (o build confere; as cores do relatório
  dependem deles). Para cada um: `name`, `where` (onde aparece neste vídeo), `how` (com os px/s medidos),
  `prompt` (en). Um regime sem cortes pode ficar com texto genérico; a barra o esconde.
- `camblock`: bloco de câmera (en) para colar no fim de todo prompt.
- `avoid`: linhas `[faça, evite]`.

### Observações sobre medições novas
- **Áudio por corte (`per_clip_audio`)**: use o resultado medido em `build.py medidas` (se reseta nos cortes ou corre
  contínuo em dB) no `how` e no `edit` em vez de tratar como inferido.
- **Recompressão (`transcoded`)**: se `build.py medidas` acusar recompressão de plataforma, não use `noise_sigma` baixo
  como prova de IA.
- **Referências com texto queimado (`overlays_in_frames`)**: ao gerar no Flow (Quadros/Ingredientes), nunca use um
  quadro com legenda/título queimado sem limpar antes — o modelo copia o texto borrado. O relatório já marca esses
  cortes. O Looks em massa é a exceção: o prompt do Look manda ignorar o texto da foto 2.
- **Cortes = unidades do `cortes.py`** quando existe `cortes.json`: os números de corte de `parts`, `scenes` e `cast`
  são os da lista de `build.py medidas`, não os do rea-video.
- **Âncoras na fala (`packaging.anchors`)**: textos de destaque e stickers entram vinculados a frases da fala; ao adaptar
  o molde para outra copy no Studio, mantenha o elemento na frase equivalente, não no segundo original.

Regimes, pelo que o build mede:
- `travada`: o rea-video viu câmera parada (com ou sem o sujeito se mexendo).
- `acao`: pan > 20 px/s, zoom > 0,03/s ou tremor de mão.
- `deriva`: câmera que se move pouco (operador segurando, cabeça solta).
- `imagem`: a imagem inteira se aproxima ou desliza (foto com zoom, quase sem movimento interno).

## O que o dono usa para gerar (medido no app ugc-factory, nov/2026)

- **Flow** (Google): vídeo Omni 1.2 Flash (3–15 s; em Âncora até 10 s; 3 palavras/s + 1,7 s sem fala por take) e
  Veo 3.1 Lite (8 s); imagem Nano Banana. Modo **Ingredientes** = imagens de referência + Personagem / voz fixa (voz
  só funciona aqui). Modo **Quadros** = 1º (e último) quadro; não aceita voz. **Looks em massa** = o avatar do dono
  (blueprint) vestido e no cenário de uma foto. **Roteiro** em Âncora = uma fala por take (`---`), o Look como
  âncora, e o Juntar corta o silêncio. Pedidos com lingerie ou nudez são recusados com frequência (~3 de 5 nos
  testes) — avise o risco no corte.
- **HeyGen** Avatar IV: uma pessoa falando para a câmera, câmera parada. Ideal para confessionário, depoimento,
  talking head. O look pode ser gerado no Flow já no cenário.
- **SnapGen**: Omni 1.2 e Muse, com modo Roteiro (cenas encadeadas ou com âncora).
- **Studio** (montagem): prateleiras **Hook pré-corpo** (Flow/SnapGen) e **Corpo** (HeyGen); legenda palavra a
  palavra, nomes, títulos, música.

Regra de bolso para `gerar`: 1 pessoa falando para a lente, câmera parada → Flow Roteiro em Âncora (com o Look) ou
HeyGen. 2+ pessoas, ação, reação, plano aberto → Flow Ingredientes. Logo/vinheta/plano sem gente → imagem no Flow +
Omni em Quadros.
