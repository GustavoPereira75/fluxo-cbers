# Contratos de processamento e recuperação

## Entradas e saídas

Entrada: vetor poligonal com CRS e identificador por produto. O programa normaliza para `entrada.gpkg`, camada `mi`, campo `MI`, EPSG:4674. MIs repetidos são reunidos; nomes conflitantes são rejeitados. Os originais são preservados.

Fontes: coleção `CB4A-WPM-PCA-FUSED-1` do STAC INPE, asset `tci` ou `rgb`, Byte, três bandas. IDs e nomes são os do catálogo. RGB PCA já está composto e fusionado; não aplicar pansharpening de novo. Não usar como substituto das bandas DN para índices espectrais.

Mosaicos:

- Uma saída por MI, maior prioridade por último no warp.
- Buffer externo padrão 50 m em sistema métrico local; nunca 50 graus.
- Saída geográfica EPSG:4674, pixel angular calculado para aproximadamente 2 m no centro do MI. Não escrever resolução de 2 graus.
- Vizinho mais próximo, RGB+alpha, LZW/BigTIFF e pirâmides.
- RGB conjunto 0/0/0 define ausência; zeros isolados são cores válidas. A transparência final depende do alpha, sem NoData RGB separado.

Articulação detalhada:

- Reconstrói as contribuições com a ordem registrada nos TIFFs.
- Usa TIFFs temporários, mesmos parâmetros e GDAL do mosaico. WarpedVRT lido em blocos pode divergir por aproximação da reprojeção.
- Publica somente com zero divergências RGB e alpha. Falha não se resolve afrouxando a comparação.
- Camadas `edicao_articulacao_imagem_a`, `molduras_mi`, `legenda_imagens` e `lacunas_sem_imagem`.
- Campos do produto: `id`, `nome_sensor`, `nome_abrev_sensor`, `data`, `tipo`, `plataforma`, `resolucao`, `bandas`, `nivel_produto`, `observacao`, `area_otf`; adicionais `MI`, `num_art`, `cena_id`, `orbita`, `ponto`, `arquivo`, `epsg_orto`, `area_m2`, `pct_mi`, `rotulo`.
- Datas são de aquisição. Áreas são calculadas em sistema métrico. Textos descritivos não são códigos de domínios de uma norma cartográfica.

Faixas limpas:

- Envoltória convexa do maior componente por cena, recortada pelo MI original.
- Omitidos furos/fragmentos e, por padrão, cenas cujo maior componente tenha menos de 1000 m²; conserva a maior se todas forem menores.
- Resolve prioridade e fecha a região restante com a última cena. Verifica validade, cobertura e sobreposição; recalcula áreas/legenda.
- Cenas omitidas aparecem no relatório. Pode haver intervalos na numeração. As faixas não incluem o buffer externo e não representam precisamente os pixels reais.

## Estado e falhas

| Situação | Ação |
|---|---|
| Política não definida | Perguntar o que falta, registrar pelo comando; não presumir |
| Metadado de nuvens ausente | Aplicar a política acordada; desconhecido continua desconhecido |
| Cobertura insuficiente | Mostrar lacuna e pedir a decisão necessária, sem relaxar critérios |
| Falha de rede | Usar tentativas limitadas e retomada `.part`; relatar se persistir |
| TIFF incompleto ou SHA-256 divergente | Não processar; identificar arquivo e refazer o download necessário |
| Mosaico de outro parâmetro | Escolher nova saída ou `--refazer` autorizado; não reutilizar silenciosamente |
| Divergência na articulação | Conferir fontes, GDAL, memória, threads e cópias antigas; nunca remover a validação |
| Arquivo bloqueado pelo QGIS | Fechar a camada/handle e repetir a etapa, preservando originais |
| Interrupção | Repetir o mesmo comando; resultados concluídos iguais são reutilizados |

Os logs ficam em `logs/`. Não rode duas instâncias no mesmo projeto. O limite de nuvens é independente da autorização de lacunas geométricas. Evite regenerar tudo quando só o esquema final precisa mudar: execute `faixas --refazer` quando apropriado.

## Relato de conclusão

Informe quais MIs foram produzidos, onde estão TIFFs/GeoPackages, a política de nuvens, cenas desconhecidas aceitas, lacunas e cenas omitidas do esquema. Cite testes efetivamente executados e inspeções visuais efetivamente realizadas. “Pacote preparado”, “teste sintético passou” e “produto real concluído” são estados diferentes.
