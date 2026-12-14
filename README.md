# News Search

Motor local de inteligência jornalística (projeto piloto): encontra notícias reais publicadas num intervalo de datas
em 40 veículos do Brasil, Estados Unidos, Angola e Espanha e as apresenta por editoria (Mundo Corporativo, Recursos
Humanos, Economia, Notícias Positivas, Política e Geopolítica) em três colunas: **Notícia | País | Fonte**.

- Só títulos e links dos próprios veículos: sem resumos, sem IA generativa, sem serviços pagos.
- Respeita robots.txt (RFC 9309), paywalls e bloqueios de acesso; nada é inventado ou simulado.
- Modelos locais (fastembed/ONNX para classificação, CTranslate2/Argos para tradução).
- Interface em estilo editorial (React + Vite + Tailwind), filtros locais pós-pesquisa e câmbio oficial (BCRA/BNA).

## Instalar em outro computador (Windows 10/11)

Não é preciso instalar nada antes: nem Python, nem Node.js, nem ferramentas de desenvolvimento. Só é preciso internet.

1. No GitHub, abra **Releases** e baixe `news-search-X.Y.Z.zip` (ou use **Code → Download ZIP**). Extraia a
   pasta onde quiser manter o programa (ex.: Documentos).
2. Dê dois cliques em **`instalar.cmd`**. Se o Windows avisar que o arquivo veio da internet, confirme em
   "Executar". O instalador mostra o progresso em 6 etapas:
   1. **Python**: usa um Python 3.11–3.13 (64 bits) que já exista. Se não houver, baixa a distribuição oficial do
      CPython 3.13 publicada pela Python Software Foundation (nuget.org), confere o SHA-512 oficial e a assinatura
      digital da PSF e a coloca em `%LOCALAPPDATA%\Programs\NewsSearch\Python313`. Não precisa de
      administrador e não altera o PATH, o registro nem outras versões do Python.
   2. ambiente virtual · 3. dependências · 4. modelos de tradução · 5. modelo de classificação
      (~400 MB no total, só na primeira vez)
   6. **atalho "News Search"** na área de trabalho.
3. Use o atalho: ele liga o motor em segundo plano (sem janela) e abre a pesquisa no navegador
   (http://127.0.0.1:8000). Para desligar o motor: `parar.cmd`.

Se a instalação for interrompida (queda de internet, computador desligado), basta rodar `instalar.cmd` de novo: ele
continua de onde parou, inclusive downloads pela metade, e não baixa outra vez o que já está correto. Em caso de
falha, a mensagem diz a etapa e o motivo. O instalador não muda políticas de segurança do Windows. Se o computador
for corporativo e bloquear scripts ou downloads, ele para e avisa, sem tentar contornar o bloqueio.

> Abrir o arquivo HTML diretamente não funciona: a página precisa do motor local, que é quem faz as pesquisas.
> Não mova a pasta depois de instalar (o atalho aponta para ela). Se mover, rode `instalar.cmd` de novo.
> Para desinstalar: apague a pasta do projeto, o atalho e `%LOCALAPPDATA%\Programs\NewsSearch`.

## Atualizações

Ao abrir o sistema, ele consulta em segundo plano o último release **estável** do GitHub (API pública, sem login).
Se houver versão nova, aparece a janela **"Nova atualização disponível"**, com a versão instalada, a nova e as
novidades. **Atualizar agora** faz tudo sozinho, com barra de progresso: baixa o pacote oficial, confere a assinatura
digital e o SHA-256, aguarda pesquisas em andamento, faz backup (arquivos, ambiente Python e banco SQLite), aplica,
reinicia e reabre o sistema. Se algo falhar, a versão anterior é restaurada automaticamente. **Mais tarde** adia até a
próxima abertura. No rodapé ficam a versão instalada e **Verificar atualizações**. Sem internet, o sistema funciona
normalmente. Histórico, cache, modelos, configurações editadas e o atalho são preservados. Os backups ficam em
`backend/data/update/backups` (os dois mais recentes).

Instalações feitas com `git clone` também são atualizadas (os arquivos rastreados ficam alterados no Git).

### Publicar uma versão (mantenedor)

1. Atualize `VERSION` (ex.: `1.1.0`) e a seção correspondente em `CHANGELOG.md`; faça commit e push na `main`.
2. No GitHub: **Actions → Release → Run workflow** e informe a mesma versão.
   O fluxo valida, audita arquivos e histórico contra credenciais, roda os testes, compila a interface, gera pacote,
   manifesto, checksums e changelog, assina e publica o release. Pushes comuns nunca publicam.

Configuração única no GitHub (**Settings**):
- **Environments → New environment → `release`**: em *Deployment branches*, só `main`. Opcional: *Required reviewers*
  (aprovação antes de publicar).
- No ambiente `release`, **Environment secrets → `RELEASE_SIGNING_KEY`**: o conteúdo do arquivo de chave privada gerado
  para este projeto (fora do repositório). Sem esse segredo nada é publicado. Guarde uma cópia segura da chave: se ela
  for perdida, as instalações existentes não aceitarão versões assinadas com outra.
- **Actions → General → Workflow permissions**: *Read repository contents* (o fluxo pede escrita só na publicação).

Arquitetura, decisões e limitações: [CLAUDE.md](CLAUDE.md). Validação com testes reais:
[docs/RELATORIO_VALIDACAO.md](docs/RELATORIO_VALIDACAO.md).
