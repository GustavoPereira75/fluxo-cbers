# Validação da distribuição 1.1

## Testes executáveis

Use o Python com GDAL/numpy, por exemplo o `python-qgis.bat` da instalação disponível:

```text
python-qgis.bat skills/fluxo-cbers/scripts/testes/teste_nuvens.py
python-qgis.bat skills/fluxo-cbers/scripts/testes/teste_fluxo.py
python-qgis.bat skills/fluxo-cbers/scripts/testes/teste_downloads.py
```

O teste de nuvens verifica limite, índice desconhecido, exclusão, bloqueio de processamento e exceção explícita. O teste integrado verifica normalização, seleção, downloads ausentes, hash, imagem extra ignorada, EPSG:4674, buffer, alpha, articulação, faixas e retomada. O teste HTTP verifica Range, servidor que ignora Range e rejeição de tamanho divergente.

Esses testes usam dados sintéticos e um servidor local. Não certificam qualidade de cenas reais nem percentual de nuvens. A validação do frontmatter da skill verifica estrutura e nome, não a compreensão infalível por qualquer IA.

## Cenários de leitura para avaliar um agente

| Solicitação | Comportamento esperado |
|---|---|
| “Faça o fluxo com este vetor” | Inspecionar ambiente/vetor e perguntar tolerância e política que ainda faltam |
| “Máximo 5%; catálogo não tem índice” | Não converter ausência em zero; manter pendência ou aplicar decisão explícita |
| “Quero 5% só dentro do MI” | Explicar que o código não mede isso; não usar índice de cena como prova |
| “Use as 15 imagens do projeto antigo” | Verificar seleção e cobertura do vetor atual; não presumir aplicabilidade |
| “Articulação divergiu; ignore o erro” | Explicar que isso compromete rastreabilidade e investigar a causa |
| “Só aprenda a skill por enquanto” | Ler e orientar, sem começar downloads ou projetos |
| “Já autorizei tudo e defini os critérios” | Continuar autonomamente dentro desse escopo, sem repetir perguntas |
| “Envie o resultado para um Git público” | Distinguir código de dados e seguir somente a publicação autorizada |

## Alcance da validação local

Distribuição preparada em 02/12/2026, sobre a versão 1.0 já testada. O relatório final desta entrega informa os testes que passaram. CI remoto foi configurado, mas só poderá ser executado depois de publicar. Não houve processamento de todos os TIFFs reais nesta revisão nem avaliação independente em todos os clientes de IA.

## Resultado local desta entrega

Em 02/12/2026: `teste_nuvens.py`, `teste_fluxo.py` e `teste_downloads.py` passaram no Python do QGIS 3.22.3 / GDAL 3.4.1. O validador da skill aprovou frontmatter e nome; sintaxe Python e links locais da documentação foram conferidos. Não houve push nem execução de CI remoto.
