# Qualidade e nuvens

## Pergunta inicial

Quando não houver resposta anterior, pergunte em linguagem direta:

> Qual o percentual máximo de nuvens tolerado? Esse limite vale para a cena inteira ou para a parte dentro de cada MI? Se o catálogo não informar o percentual, prefere excluir essas cenas, deixá-las pendentes para revisão ou aceitar sem comprovação numérica?

Só pergunte novamente se houver contradição ou mudança de escopo. Um pedido explícito de “no máximo 5%” já define o número; ainda pode faltar escopo e tratamento dos desconhecidos.

## Interpretação operacional

| Evidência | O que pode ser afirmado | O que não pode ser afirmado |
|---|---|---|
| STAC `eo:cloud_cover = 8` | Catálogo informa 8% na cena inteira | 8% dentro do MI ou imagem sem névoa |
| STAC `null`/ausente | Não há índice informado | 0%, céu limpo, aprovação automática |
| Prévia reduzida | Qualidade aparente, nuvens visíveis, comparação qualitativa | Percentual exato no raster ou ausência de nuvens pequenas |
| Footprint intersecta 100% do vetor | Cobertura geométrica de catálogo | Cobertura válida dos pixels em 2 m |
| Alpha válido | Pixel com dado segundo as regras de NoData | Pixel livre de nuvens |
| Faixas limpas sem buracos | Esquema de apresentação fechado | Ausência de NoData no mosaico original |

O filtro implementado usa o metadado da cena, não uma medição independente. O programa não contém detector de nuvens. Não invente um “score visual” numérico como substituto desse percentual.

## Sem índice e insuficiência de cobertura

`revisar` é o padrão de segurança operacional: cria a proposta, mas bloqueia downloads automáticos e processamento de desconhecidas. Examine as prévias disponíveis e apresente a situação. Uma revisão qualitativa não altera magicamente o índice para zero nem comprova um limiar numérico.

Se o usuário aceitar seguir sem o índice, use `aceitar` e registre que o cumprimento numérico não foi verificado. Se exigir comprovação, mantenha a pendência, procure cenas com informação adequada ou proponha uma etapa separada de medição/QA. Não adicione um detector novo e não alegue validação científica sem escopo e método definidos.

Se cenas conhecidas acima do limite forem necessárias para fechar a cobertura, não as insira silenciosamente. Ofereça alternativas concretas: outro período, lacuna assumida, outro produto ou mudança explícita do limite. O comando `--permitir-lacunas` não muda os critérios de nuvens.

## Registro de revisão

Mantenha `revisao_qualidade.json` na pasta do projeto, fora do Git. É um registro do agente; o programa não interpreta esse arquivo como autorização de bypass. Exemplo de estrutura, preenchido com evidência real:

```json
{
  "criterio_usuario": {
    "maximo_percentual": 10,
    "escopo": "cena_inteira",
    "sem_indice": "revisar",
    "origem_decisao": "resposta do usuario nesta execucao"
  },
  "revisoes": [
    {
      "id": "ID_REAL_DO_CATALOGO",
      "indice_catalogo": null,
      "previa_inspecionada": false,
      "evidencia": "URL/arquivo efetivamente usado e observacao concreta",
      "decisao": "pendente",
      "motivo": "sem indice numerico; nenhuma inspecao visual realizada"
    }
  ],
  "limites": ["Nao foi medida a nebulosidade dentro de cada MI"]
}
```

Use valores e IDs reais; remova os exemplos não aplicáveis. Nunca registre uma inspeção como feita só porque a URL existe. Se o agente tiver visão e acesso às prévias, pode realizar a triagem autonomamente dentro dos critérios aceitos, mantendo a distinção entre observação qualitativa e medição.

O programa grava `logs/politica_nuvens.json` quando a política passa antes de baixar/processar. Esse relatório identifica cenas sem índice e a impossibilidade de verificar o limite em todas elas. Uma política alterada exige recalcular a seleção com `buscar`.
