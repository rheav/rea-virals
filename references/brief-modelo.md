# Modelo do brief dos agentes de decupagem

Copie para `<out>/decup/brief.md` e troque tudo que está entre `{{ }}`. Os agentes leem só este arquivo:
tudo o que eles precisam saber tem de estar aqui.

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
Os quadros inteiros de cada corte também estão em `{{OUT}}/shots/` (`shot_NNN.jpg` = 4 quadros do corte).
Não edite nada fora de `{{OUT}}/decup/`. Não abra navegador. Não gere nada pago.

## Cortes (início do corte N; o fim é o início do N+1; fim do vídeo {{DURACAO}})
{{LISTA_DE_CORTES}}

## Elenco (nomes do vídeo)
{{ELENCO: nome, aparência, papel. Personagens sem nome: descreva pela aparência. Cenários fixos (ex.: confessionário).}}

## Falas (Whisper + legenda queimada; o tempo da legenda na tela é o mais confiável)
{{FALAS: "tempo texto" em ordem}}
Quem fala cada linha: confirme pela boca que se mexe. Se não der para saber, diga.

## Saída
Grave `{{OUT}}/decup/<id>.json` = lista, um objeto por corte do seu trecho, em pt-BR (só `prompt_en` em inglês):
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
  "sfx": "efeitos sonoros percebidos/ancorados neste corte (whoosh, pop, ding, impacto…), se houver",
  "funcao": "uma frase: por que este corte existe na história (provocação, reação, piada, informação, respiro…)",
  "ligacao": "como emenda com o corte anterior/seguinte (corte seco, jump cut, fusão, ação contínua, contraplano, reação a…)",
  "gerar": "Flow Ingredientes (quais personagens) / Flow Quadros / HeyGen / só texto",
  "prompt_en": "Prompt em inglês para gerar ESTE corte: ação completa em ordem, câmera, lente, expressão, fala entre aspas com quem diz. Sem texto na tela.",
  "corrige": "o que as notas acima (elenco/falas/SFX) erram neste corte, se algo"
}
```
- `momentos`: um item por gesto ou mudança, com o segundo. É o que o relatório mostra primeiro.
- `quem` nas falas: só o nome (detalhes da prova vão em `corrige`).
- `texto_na_tela` e `sfx`: aproveite as pistas de `medidas` (embalagem e candidatos de SFX), confirmando pela imagem/fala. Se houver texto queimado no 1º quadro e o corte sugerir Flow Quadros/referência, sinalize para limpar o texto antes.
- Uma pessoa sozinha falando para a câmera, câmera parada → `gerar` = HeyGen. Duas ou mais pessoas, ou ação → Flow.

Na resposta final, só: caminho do JSON + lista curta do que você achou que muda o sentido de algum corte
(gestos, quem fala, erros nas notas). Não cole o JSON na resposta.
