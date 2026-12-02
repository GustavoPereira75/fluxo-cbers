# Operação

## Localizar e diagnosticar

Resolva `scripts/fluxo.py` a partir da pasta da skill, não do diretório atual. O conjunto `scripts` inteiro deve permanecer junto. Python precisa de GDAL/OGR/OSR e numpy. QGIS normalmente já fornece esse ambiente; não instale `gdal` por pip indiscriminadamente sobre outra instalação.

PowerShell, exemplo de caminho a adaptar:

```powershell
$py = "C:\Program Files\QGIS 3.24.3\bin\python-qgis.bat"
$f = "C:\repos\cbers-workflow\skills\fluxo-cbers\scripts\fluxo.py"
& $py $f diagnostico
```

Em Linux, use `/usr/bin/python3` se esse for o ambiente com GDAL/numpy. Execute comandos com argumentos estruturados; não interpole caminhos de usuário em código de shell sem proteção.

## Novo projeto

```powershell
& $py $f iniciar --vetor "E:\dados\area.gpkg" --camada folhas --campo MI --projeto "E:\projetos\cbers" --max-nuvens 10 --nuvens-desconhecidas revisar
```

`10` é exemplo, substitua pelo valor do usuário. `--inicio AAAA-MM-DD` e `--fim AAAA-MM-DD` são opcionais; sem datas, o período inteiro da coleção é consultado. O vetor original permanece intacto. Polígonos com MI repetido são unidos; campo, geometria e CRS são conferidos. `--sem-busca` permite separar criação e consulta, mas a política deve estar definida.

O programa filtra candidatas conhecidas acima do limite. Candidatas com índice desconhecido ficam disponíveis quando a política for `revisar` ou `aceitar`. O filtro é aplicado novamente ao JSON de seleção: marcar uma cena rejeitada não contorna o limite.

## Selecionar e mudar política

O HTML exporta um JSON equivalente a:

```json
{"versao": 1, "ids": ["CBERS4A_WPM_PCA_RGB321_20261110_209_140"]}
```

O identificador é apenas um exemplo. Use os IDs reais do catálogo do projeto. A primeira cena tem maior prioridade nas sobreposições.

```powershell
& $py $f selecionar --projeto "E:\projetos\cbers" --arquivo "E:\downloads\selecao_usuario.json"
```

Se o usuário decidir aceitar índices desconhecidos, registre a decisão e aplique:

```powershell
& $py $f politica-nuvens --projeto "E:\projetos\cbers" --max-nuvens 10 --nuvens-desconhecidas aceitar
& $py $f buscar --projeto "E:\projetos\cbers" --catalogo-json "E:\projetos\cbers\01_catalogo\catalogo_stac.json"
```

A nova busca invalida a seleção anterior, recalcula elegibilidade/cobertura e propõe outra seleção. Reaplique a seleção revista se necessário. O catálogo salvo evita consulta de rede, mas não traz imagens recém-publicadas. Para atualizar o catálogo, omita `--catalogo-json`.

Não altere política apenas para remover um erro. Um projeto antigo sem `politica_nuvens` exige a definição explícita pelo comando acima e uma nova busca.

## Downloads e produção

```powershell
& $py $f baixar --projeto "E:\projetos\cbers"
& $py $f conferir --projeto "E:\projetos\cbers"
& $py $f executar --projeto "E:\projetos\cbers" --mi 2630-1
& $py $f executar --projeto "E:\projetos\cbers"
```

Use um MI existente. O teste individual e a execução global geram GeoPackages com sufixos diferentes. TIFFs extras em `02_imagens` são ignorados. Arquivos faltantes, tamanhos divergentes e hashes inválidos bloqueiam o processamento.

`executar` encadeia `mosaicos`, `articulacao` e `faixas`. Esses três comandos também podem ser usados individualmente. `status` mostra o andamento. `--refazer` recria os resultados das etapas solicitadas; não é a opção padrão de retomada. `--permitir-lacunas` autoriza lacuna **geométrica** do catálogo, não relaxa a política de nuvens e não cria pixels ausentes.

## Inspeção antes de escalar

- TIFF: CRS 4674, quatro bandas RGB+alpha, buffer registrado 50 m ou valor solicitado, nenhum NoData por banda, resolução nominal registrada. Verifique visualmente bordas, pontos transparentes, nuvens e diferenças entre datas.
- Articulação: zero divergências no JSON, `n_imagens` coerente, presença de todos os MIs com pixels válidos e IDs/datas rastreáveis.
- Faixas: geometrias válidas, molduras corretas, sem pequenos furos da máscara, IDs e legenda correspondentes. Relate cenas omitidas pelo modo esquemático.
- Se a inspeção visual não for possível no ambiente, informe o que foi verificado numericamente e o que permanece pendente. Não declare revisão visual fictícia.

Não execute 32 MIs só porque um exemplo antigo tinha 32. A quantidade vem do vetor atual. Não reutilize uma lista histórica de 15 cenas sem que ela pertença à seleção atual.
