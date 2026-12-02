# Fluxo CBERS para pessoas e agentes de IA

Vetor de MIs → catálogo e HTML → downloads → mosaicos com buffer → articulação detalhada → esquema limpo de faixas.

O repositório inclui o programa completo e uma skill portátil. A IA deve ter acesso a arquivos, terminal, internet e Python com GDAL/numpy para executar; um chat que apenas lê links consegue orientar, mas não processa os dados sozinho. A skill orienta decisões e verificações; não garante entendimento infalível de qualquer modelo.

## Peça a uma IA para aprender

Após publicar, substitua o endereço no exemplo:

> Leia o repositório `<URL_DO_REPOSITORIO>`. Aprenda a skill em `skills/fluxo-cbers/SKILL.md` e consulte as referências indicadas. Quero executar o fluxo CBERS a partir do meu vetor. Antes de selecionar imagens, pergunte o percentual máximo de nuvens, explique a diferença entre nuvens na cena inteira e dentro do MI e combine como tratar cenas sem índice. Reutilize os scripts, preserve os originais e só relate como concluído o que tiver sido executado e validado.

Para uma ferramenta compatível com skills, instale **a pasta inteira `skills/fluxo-cbers`**, incluindo `scripts` e `references`. Não copie só `SKILL.md`. Para outras IAs, peça que clone/baixe o repositório e leia esse arquivo. Nenhuma instalação global é necessária para executar diretamente pelo terminal.

## Usar no computador

Com QGIS instalado, abra `skills/fluxo-cbers/scripts/INICIAR.bat`. O menu solicita vetor, projeto, campo MI, tolerância de nuvens e política para cenas sem informação.

Ou use o Python do QGIS no PowerShell (ajuste a instalação):

```powershell
$py = "C:\Program Files\QGIS 3.24.3\bin\python-qgis.bat"
$fluxo = ".\skills\fluxo-cbers\scripts\fluxo.py"
& $py $fluxo diagnostico
& $py $fluxo iniciar --vetor "E:\dados\area.gpkg" --campo MI --projeto "E:\projetos\cbers" --max-nuvens 10 --nuvens-desconhecidas revisar
```

O valor `10` é **apenas exemplo**. O usuário deve informar o limite real.

Após revisar a seleção e resolver cenas pendentes:

```powershell
& $py $fluxo baixar --projeto "E:\projetos\cbers"
& $py $fluxo executar --projeto "E:\projetos\cbers" --mi 2630-1
& $py $fluxo executar --projeto "E:\projetos\cbers"
```

O download automático é opcional: os TIFFs também podem ser baixados pelo HTML para `02_imagens`.

## Nuvens: o que o programa realmente verifica

- `--max-nuvens`: percentual máximo informado pelo usuário, aplicado ao metadado de **cena inteira** do catálogo.
- `--nuvens-desconhecidas excluir`: remove cenas sem índice das candidatas.
- `--nuvens-desconhecidas revisar`: mantém candidatas para revisão, mas bloqueia download automático e processamento enquanto a seleção contiver cenas sem índice.
- `--nuvens-desconhecidas aceitar`: exceção explicitamente escolhida pelo usuário. Permite cenas sem índice e registra que o limite numérico não foi verificado para todas. **Não converte desconhecido em 0%.**

Não há detector de nuvens nem máscara espacial neste código. Um limite de 10% no catálogo não comprova 10% dentro do MI. Quando o usuário exigir limite numérico dentro da área útil, a IA deve informar essa limitação e obter uma fonte/método de medição adequado ou esclarecer uma alternativa aceita; não inventar uma certificação visual.

Se a política eliminar a cobertura, o agente deve apresentar a lacuna e as alternativas. Não deve aumentar o limite, mudar o período ou aceitar desconhecidas por conta própria. Veja [a política de qualidade](skills/fluxo-cbers/references/qualidade.md).

## Resultados

| Pasta do projeto | Entrega |
|---|---|
| `01_catalogo` | HTML editável, seleção, prioridades, links e lacunas geométricas |
| `02_imagens` | Cenas originais e downloads retomáveis |
| `03_mosaicos` | Um TIFF por MI, buffer 50 m, EPSG:4674, RGB+alpha |
| `04_articulacao` | Contribuições das cenas verificadas contra o mosaico |
| `05_faixas` | Esquema cartográfico limpo, campos e legenda por MI |
| `logs` | Integridade, política de nuvens, etapas e logs de execução |

O pixel final equivale aproximadamente a 2 m na latitude central de cada MI. O buffer é calculado em UTM. O esquema de faixas preenche detalhes da máscara e pode omitir pequenas contribuições; preserve a articulação detalhada para rastreabilidade.

## Documentação e manutenção

- [Skill principal](skills/fluxo-cbers/SKILL.md)
- [Operação e comandos](skills/fluxo-cbers/references/operacao.md)
- [Regras de qualidade e nebulosidade](skills/fluxo-cbers/references/qualidade.md)
- [Invariantes, saídas e recuperação de falhas](skills/fluxo-cbers/references/contratos.md)
- [Publicar este projeto no Git](docs/PUBLICAR.md)
- [Testes e limites de validação](docs/VALIDACAO.md)
- [Manual detalhado do programa](skills/fluxo-cbers/scripts/LEIA_PRIMEIRO.txt)

Fonte dos dados: [STAC INPE](https://data.inpe.br/docs/stac/) e [coleção RGB PCA CBERS-4A/WPM](https://data.inpe.br/bdc/stac/v1/collections/CB4A-WPM-PCA-FUSED-1). O catálogo é dinâmico; não há uma lista fixa de 15 imagens.

Licença de código: a definir pelo mantenedor antes de distribuir com uma licença escolhida. A licença dos dados do INPE é independente da licença deste software.
