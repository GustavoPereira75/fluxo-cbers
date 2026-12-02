# Publicar no Git

Este diretório é a raiz do repositório que você deve subir. Ele não depende do projeto anterior nem contém as imagens ou o vetor do usuário. O pacote inclui código, documentação, skill, testes e configuração de CI.

1. Extraia a pasta inteira.
2. Escolha um nome para o repositório remoto, por exemplo `cbers-workflow`.
3. Defina a licença de código desejada e acrescente `LICENSE` antes de anunciar uma licença de uso. Nenhuma foi escolhida automaticamente em seu nome.
4. Crie um repositório vazio no seu provedor Git e execute os comandos abaixo na raiz da pasta. Use o endereço real retornado pelo provedor.

```bash
git init -b main
git add .
git diff --cached --stat
git commit -m "Adiciona fluxo CBERS e skill para agentes"
git remote add origin <URL_GIT_DO_SEU_REPOSITORIO>
git push -u origin main
```

Revise a lista antes do commit: não deve conter dados de projetos, TIFFs, GeoPackages, credenciais ou caches. O `.gitignore` ajuda a evitar isso. Para um repositório já existente, não reinicialize nem troque o remote automaticamente: copie os arquivos para o checkout e siga o fluxo desse repositório.

Depois de publicar, compartilhe o link e o prompt do `README.md`. Uma IA com ferramentas pode clonar o projeto e ler `skills/fluxo-cbers/SKILL.md`. A pasta dessa skill pode ser instalada inteira em um cliente compatível. Em clientes que não suportam skills, as instruções continuam legíveis, mas a execução depende das ferramentas e permissões disponíveis.

O workflow em `.github/workflows/testes.yml` executa testes sintéticos e servidor HTTP local quando hospedado no GitHub. Não baixa cenas reais nem usa suas credenciais. Em outros provedores Git, adapte o CI ou rode os mesmos testes localmente.

O pacote foi preparado localmente; nenhum repositório remoto foi criado e nenhum push foi realizado nesta entrega.
