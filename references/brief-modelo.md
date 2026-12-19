# Modelo do brief dos agentes de decupagem

`python3 scripts/build.py brief <out>` grava `<out>/decup/brief.md` com vídeo, cortes e falas preenchidos. Troque à
mão o que sobrar entre `{{ }}` (a frase sobre o vídeo e o elenco). Os agentes leem só este arquivo: tudo o que eles
precisam saber tem de estar aqui.

---

# Decupagem corte a corte — brief

## Objetivo
O dono quer REPRODUZIR este vídeo no Flow (Omni / Veo), HeyGen ou SnapGen. Precisa de cada corte descrito no
nível de quem vai gerar de novo: o que acontece do primeiro ao último quadro, quem faz o quê, por quê (causa →
efeito), câmera, expressão, fala. Um gesto de menos de 1 s que muda o sentido (tirar uma peça de roupa, um tapa,
um olhar, uma piscada, uma careta, um objeto que cai) NÃO pode passar.
Erro que já aconteceu: o corte foi descrito como "ele escorrega", quando na verdade ela tira o top do biquíni de
costas para a câmera e é por isso que ele cai. Quadros espaçados escondem o gesto.

## Vídeo
- `{{VIDEO}}` — {{DURACAO}} s, {{LARGURA}}×{{ALTURA}}, {{FPS}} fps.
- {{UMA_FRASE_SOBRE_O_VIDEO}}

## Como ver os quadros
```bash
rea-video tiles {{VIDEO}} --start <s> --end <e> --every 0.2 -o {{OUT}}/decup/<id>_shotNN.jpg
```
Gera `<id>_shotNN_1.jpg`, `_2.jpg`… (6 quadros por imagem, com o tempo no canto). Leia todas com o Read.
`--every 0.2` em cada corte; onde houver gesto rápido, refaça o trecho com `--every 0.1`.
Os 4 quadros de cada corte estão no caminho indicado na lista de cortes (`quadros:`).

**O rosto se lê em recorte, não na folha do quadro inteiro** (ali ele fica com ~45 px de largura). Em cada corte com
rosto, olhe também o rosto recortado a cada 0,1 s (ajuste o `crop` ao rosto: largura:altura:x:y em frações do quadro):
```bash
ffmpeg -v error -y -ss <s> -t <duração> -i {{VIDEO}} -vf "fps=10,crop=iw*0.5:ih*0.35:iw*0.25:ih*0.12,scale=-2:260,tile=6x6" -frames:v 1 {{OUT}}/decup/<id>_rostoNN.jpg
```
Diga o que a boca faz e quando: sorriso de boca fechada, sorriso com dentes, riso curto (os lábios abrem, os dentes
aparecem, as bochechas sobem, a cabeça desce). Um riso num corte sem fala NÃO é fala: escreva no `prompt_en` e no
`prompt_blueprint_en` com o tempo. Nunca escreva "boca fechada" sem ter visto todos os quadros do rosto.
Erro que já aconteceu: um riso de 0,3 s com os dentes à mostra foi lido como "sorriso suave, boca fechada", e o vídeo
gerado saiu sem o riso.
Não edite nada fora de `{{OUT}}/decup/`. Não abra navegador. Não gere nada pago.

## Cortes (início e fim de cada um; fim do vídeo {{DURACAO}})
"jump cut (achado)" = salto que o rea-virals achou dentro de uma tomada contínua (a pessoa pula de posição). Confira
nos quadros em volta do tempo; se não houver salto nenhum, diga em `corrige`. "divisão (take)" = não há corte ali: a
tomada foi dividida para caber num vídeo do Flow (até 10 s), na pausa ou fim de frase mais perto.
{{LISTA_DE_CORTES}}

## Elenco (nomes do vídeo)
{{ELENCO: nome, aparência, papel. Personagens sem nome: descreva pela aparência. Cenários fixos (ex.: confessionário).}}

## Falas (AssemblyAI, com o tempo de cada palavra; a legenda queimada confirma o texto)
{{FALAS: "tempo texto" em ordem}}
Quem fala cada linha: confirme pela boca que se mexe. Se não der para saber, diga.
A transcrição erra palavras (nomes, gírias, números). Em `falas`, escreva o texto CERTO de cada corte, conferindo com a
legenda queimada: é dele que sai o roteiro para gerar.

## Saída
Grave `{{OUT}}/decup/<id>.json` = lista, um objeto por corte do seu trecho, em pt-BR (só os prompts em inglês):
```json
{
  "shot": 2, "t0": 0.77, "t1": 2.50,
  "acao": "Do primeiro ao último quadro, em ordem, com tempos: quem faz o quê e por quê. Causa → efeito.",
  "momentos": [{"t": 1.25, "o_que": "ele dá um passo e o pé escorrega"}],
  "falas": [{"t": 1.85, "quem": "Grant", "fala": "Oh!"}],
  "quem_no_quadro": "Georgia (de costas, primeiro plano), Grant (fundo)",
  "plano": "aberto / médio / close / detalhe; ângulo",
  "camera": "parada / acompanha / aproxima / flutua de mão; foco que muda",
  "expressao": "emoções e caretas que importam",
  "objetos": "props que importam",
  "texto_na_tela": "legenda/título/nome/sticker por cima, estilo e se cobre o 1º quadro (risco p/ referência no Flow)",
  "eventos_na_tela": [{"t0": 13.6, "t1": 16.9, "tipo": "print", "rotulo": "print do roteiro no chat", "caixa": [0.05, 0.08, 0.6, 0.55]}],
  "sfx": "efeitos sonoros percebidos/ancorados neste corte (whoosh, pop, ding, impacto…), se houver",
  "funcao": "uma frase: por que este corte existe na história (provocação, reação, piada, informação, respiro…)",
  "ligacao": "como emenda com o corte anterior/seguinte (corte seco, jump cut, fusão, ação contínua, contraplano, reação a…)",
  "gerar": "Flow Ingredientes (quais personagens) / Flow Quadros / HeyGen / só texto",
  "prompt_en": "Prompt em inglês para gerar ESTE corte: ação completa em ordem, câmera, lente, expressão, fala entre aspas com quem diz. Sem texto na tela.",
  "prompt_blueprint_en": "O mesmo corte para o AVATAR DO DONO (regras abaixo).",
  "movimento_en": "Uma linha em inglês com o gesto principal do corte, para o campo Movimentos do Roteiro (ex.: 'points at the camera with the free hand on \"you\", then lowers it'). Vazio se ela só fala parada.",
  "corrige": "o que as notas acima (elenco/falas/SFX) erram neste corte, se algo"
}
```
- `eventos_na_tela`: tudo o que aparece POR CIMA da pessoa ou corta para fora dela: print, personagem, etiqueta de
  texto, logo, b-roll, emoji, seta (`tipo` = print | personagem | texto | logo | b-roll | emoji | seta | outro). A
  legenda da fala NÃO entra. `t0` = o quadro em que aparece e `t1` = o quadro em que some, com ±0,05 s: confira com
  `rea-video tiles <video> --start <t-0.3> --end <t+0.3> --every 0.05`. `caixa` = [x, y, largura, altura] em frações
  do quadro (0 a 1), justa no elemento, para recortar; tela inteira = [0, 0, 1, 1]. Um evento que passa do corte vai
  no corte em que entra. Lista vazia se nada aparece. O app prende cada um na FRASE da fala (não no segundo), então o
  tempo de entrada é o que mais importa.
- `prompt_blueprint_en` é o que o dono cola no Flow para refazer o corte com o avatar dele: a imagem de referência
  (o Look) já traz a pessoa, a roupa e o cenário. Então: NUNCA descreva a protagonista (rosto, cabelo, etnia, idade,
  corpo, roupa, nome); chame-a de "the person from the reference image". Descreva só o que muda no tempo: ação em
  ordem com tempos relativos ("at 0.5s…"), gestos, olhar, expressão, câmera, lente, ritmo da fala. Objetos e cenário
  só quando a ação usa (o pote, o arroz). Sem texto na tela, sem legenda. A ÚLTIMA linha é a fala, exatamente assim:
  `SPOKEN DIALOGUE (English, lip-synced, speaking directly to the camera): "<a fala certa do corte>"`
  ou, sem fala, `NO DIALOGUE: nobody speaks in this clip.` Outras pessoas no corte: descreva-as normalmente.
- `momentos`: um item por gesto ou mudança, com o segundo. É o que o relatório mostra primeiro.
- `quem` nas falas: só o nome (detalhes da prova vão em `corrige`).
- `texto_na_tela` e `sfx`: aproveite as pistas de `medidas` (embalagem e candidatos de SFX), confirmando pela imagem/fala. Se houver texto queimado no 1º quadro e o corte sugerir Flow Quadros/referência, sinalize para limpar o texto antes.
- Uma pessoa sozinha falando para a câmera, câmera parada → `gerar` = "Flow Âncora (avatar)" ou HeyGen. Duas ou
  mais pessoas, ou ação com objetos → Flow Ingredientes / Quadros.

Na resposta final, só: caminho do JSON + lista curta do que você achou que muda o sentido de algum corte
(gestos, quem fala, erros nas notas). Não cole o JSON na resposta.
