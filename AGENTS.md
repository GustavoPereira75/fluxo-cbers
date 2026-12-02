# Instruções para agentes neste repositório

Para executar o fluxo de imagens, leia `skills/fluxo-cbers/SKILL.md` e as referências que ele indicar. Essa é a fonte das decisões de operação. Não reimplemente o processamento sem necessidade demonstrada.

O código distribuível está em `skills/fluxo-cbers/scripts`. Guarde projetos e dados em uma pasta externa ao repositório. Não versione vetores de usuários, TIFFs, credenciais, caches ou downloads.

Antes da seleção, obtenha a tolerância de nuvens e a política para índice desconhecido. Não trate metadado ausente como céu limpo. Respeite escolhas e autorizações já fornecidas; não peça novamente o que já estiver definido. Não relaxe critérios nem substitua resultados válidos para fazer uma etapa passar.

Ao modificar código, execute testes pertinentes em `scripts/testes`. Preserve EPSG:4674, buffer métrico, RGB+alpha, conferência estrita da articulação e distinção entre dados detalhados e esquema de apresentação. Registre limitações da validação. A configuração de CI não é prova de que CI já executou.

Publicação, push e criação de repositório remoto só fazem parte do trabalho quando solicitados. Uma solicitação para preparar arquivos não autoriza publicar dados ou instalar dependências globalmente.
