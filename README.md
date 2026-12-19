# News Search

Motor local de inteligência jornalística (projeto piloto): encontra notícias reais publicadas num intervalo de datas
em 48 veículos do Brasil, Estados Unidos, Angola e Espanha e as apresenta por editoria (Mundo Corporativo, Recursos
Humanos, Tecnologia, Tecnologia e IA aplicada ao RH, Economia, Notícias Positivas, Política e Geopolítica) em quatro colunas: **Notícia | Origem | Fonte |
Acesso**.

- Só títulos e links dos próprios veículos: sem resumos, sem IA generativa, sem serviços pagos.
- Respeita robots.txt (RFC 9309), paywalls e bloqueios de acesso; nada é inventado ou simulado.
- Modelos locais (fastembed/ONNX para classificação, CTranslate2/Argos para tradução).
- Interface em estilo editorial (React + Vite + Tailwind), filtros locais pós-pesquisa, câmbio oficial (BCRA/BNA/BCB), relógios internacionais, previsão do tempo
  (Open-Meteo), agenda de datas comemorativas (ONU/UNRIC e leis nacionais). Dois layouts da tela
  inicial ("Clássico" e "Tempo em destaque", com as moedas correndo na tarja), escolhidos na barra do topo, que fica fixa.

## Aplicativo para Windows 10/11 (`NewsSearch-Setup.exe`)

Aplicativo com janela própria (sem terminal e sem endereço local à vista), ícone, entrada no Menu Iniciar,
desinstalador em **Configurações → Aplicativos** e widget de área de trabalho. Tudo vem no instalador: Python,
bibliotecas e os modelos de IA (~390 MB, validados ao instalar). Não precisa de Python, Node.js, Git nem de
administrador: instala só para o usuário, em `%LOCALAPPDATA%\Programs\News Search`.

1. Em **Releases** no GitHub, baixe `NewsSearch-Setup.exe` (≈ 415 MB) e execute. O Windows pode avisar que o arquivo
   veio da internet (o instalador não tem certificado de assinatura de código pago): **Mais informações → Executar
   assim mesmo**. A autenticidade das atualizações é garantida pela assinatura digital própria do projeto.
2. Escolha se quer o atalho na área de trabalho. Ao final, o instalador confere dependências, banco e modelos reais
   (`selftest.log`); se o WebView2 (motor de janela do Windows) faltar, o instalador oficial da Microsoft é executado.
3. Abra pelo Menu Iniciar ou pelo atalho. Uma segunda abertura só traz a janela para a frente (instância única).

**Configurações** (botão "Configurações" no rodapé da barra de status e no menu da bandeja; tudo desligado por padrão e guardado entre aberturas): iniciar
com o Windows, iniciar minimizado, fechar para a bandeja, ativar o widget, iniciar somente o widget com o Windows e
"Restaurar padrão". Na bandeja: abrir, widget, verificar/instalar atualização e **Sair** (encerra tudo).

**Widget**: janela leve sem moldura com módulos ligáveis (tempo, horários, câmbio, manchetes da última pesquisa,
agenda do dia), posição, tamanho, transparência, monitor, trava, "sempre visível" e frequência de atualização. Clicar
numa manchete abre o aplicativo nos resultados. O widget sozinho não carrega os modelos de IA (≈ 110 MB de memória por
janela); o motor de pesquisa carrega os modelos só quando a janela principal abre e os libera quando fica ocioso.

**Dados separados do programa**: banco, histórico, preferências, logs e modelos ficam em `%LOCALAPPDATA%\NewsSearch`
(o programa, em `%LOCALAPPDATA%\Programs\News Search\app\<versão>`). Na primeira abertura, o histórico de uma
instalação anterior por `instalar.cmd` é copiado com segurança (cópia consistente do SQLite; a original fica intacta)
e o atalho antigo passa a se chamar "News Search (versão anterior)" quando o novo atalho é criado. Desinstalar remove
o programa e pergunta se os dados devem ser apagados (por padrão, ficam).

**Atualizações do aplicativo**: verificação ao abrir (inclusive pela bandeja, pelo widget e com o Windows), a cada
6 h, quando a internet volta e após a suspensão, com cache e respeito ao limite da API do GitHub. Em Configurações:
versão instalada, última verificação bem-sucedida, estado ("Sistema atualizado" ≠ "Não foi possível verificar
atualizações") e **Verificar atualizações**. O aviso mostra versão atual e nova, novidades, **Atualizar agora** e
**Mais tarde**. A atualização roda num atualizador independente (`NewsSearchUpdate.exe`, que também é atualizado), com
progresso real em 10 etapas: 1 assinatura do manifesto · 2 download retomável + SHA-256 · 3 preparação numa pasta
temporária (hash de cada arquivo) · 4 validação da nova versão (dependências, banco numa cópia, modelos) · 5 backup do
banco e das preferências · 6 encerramento seguro de janela, widget e motor · 7 instalação lado a lado (a versão
anterior é mantida) · 8 migração do banco · 9 reinício · 10 validação e confirmação. Falhou depois da etapa 6? A versão
anterior volta sozinha (rollback); se o computador desligar no meio, o lançador volta à última versão confirmada.
Downgrade e atualizações simultâneas são recusados. Registro: `%LOCALAPPDATA%\NewsSearch\data\update\update.log`.

**`NewsSearch-Repair.exe`** (Menu Iniciar → "Reparar o News Search", ou baixado em Releases): reinstala a versão
oficial mais recente sobre uma instalação danificada, com as mesmas verificações, sem tocar nos dados.

## Instalar pelo script (método anterior, continua disponível)

Não é preciso instalar nada antes: nem Python, nem Node.js, nem ferramentas de desenvolvimento. Só é preciso internet.

1. No GitHub, abra **Releases** e baixe `news-search-X.Y.Z.zip` (ou use **Code → Download ZIP**). Extraia a
   pasta onde quiser manter o programa (ex.: Documentos).
2. Dê dois cliques em **`instalar.cmd`**. Se o Windows avisar que o arquivo veio da internet, confirme em
   "Executar". O instalador mostra o progresso em 7 etapas:
   1. **Python**: usa um Python 3.11–3.13 (64 bits) que já exista. Se não houver, baixa a distribuição oficial do
      CPython 3.13 publicada pela Python Software Foundation (nuget.org), confere o SHA-512 oficial e a assinatura
      digital da PSF e a coloca em `%LOCALAPPDATA%\Programs\NewsSearch\Python313`. Não precisa de
      administrador e não altera o PATH, o registro nem outras versões do Python.
   2. ambiente virtual · 3. dependências · 4. modelos de tradução · 5. modelo de classificação
      (~400 MB no total, só na primeira vez)
   6. **atalho "News Search"** na área de trabalho.
   7. **verificação final**: ambiente, dependências, modelos e a conexão segura com o GitHub usada nas atualizações.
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

Antes de mexer na instalação, o atualizador confere Python, ambiente, dependências (`requirements.txt`) e modelos de
IA: instala só o que é novo, ausente ou incompatível (numa cópia do ambiente) e testa a nova versão com ele. Se algo
falhar, a janela mostra a etapa, o componente, a causa e como resolver; o registro completo fica em
`backend/data/update/update.log`. A conexão com o GitHub é sempre verificada (TLS): usa o verificador de certificados
do Windows (o mesmo do navegador, inclusive certificados corporativos e proxy do sistema) e, se preciso, as raízes
públicas do certifi. Nada desliga essa verificação.

Instalações feitas com `git clone` também são atualizadas (os arquivos rastreados ficam alterados no Git).

### Reparar uma instalação (`reparar.cmd`)

Use quando a atualização automática falhar ou a instalação estiver danificada. **Instalações 1.0.0 a 1.0.2** podem
falhar ao atualizar em Windows recém-instalado com `SSL: CERTIFICATE_VERIFY_FAILED — unable to get local issuer
certificate`: o atualizador dessas versões só enxergava os certificados raiz já gravados no Windows, e as raízes do
GitHub ainda não estavam lá. Para corrigir esse computador:

1. Na página **Releases** do GitHub, baixe `news-search-X.Y.Z.zip` da versão mais recente e extraia em qualquer pasta
   (ex.: Downloads). Não é preciso apagar nem mover a instalação atual.
2. Dê dois cliques em **`reparar.cmd`** dessa pasta. Ele encontra a instalação pelo atalho "News Search" da área de
   trabalho (ou use `reparar.cmd -Pasta "C:\caminho\do\News Search"`).
3. O reparo confere o ambiente Python (recria só se estiver quebrado); baixa a versão oficial mais recente, confere a
   assinatura digital com a chave já instalada e o SHA-256; prepara dependências e modelos, encerra o motor e aplica
   com o atualizador novo (backup, validação e restauração automática em caso de falha); por fim roda a verificação
   da nova versão (atalho, modelos, dependências, TLS). Dados, histórico, configurações e modelos são mantidos.
   Registro: `backend/data/update/reparar.log` e `update.log`.

Pastas com espaços e acentos funcionam. Instale numa pasta de até 95 caracteres (ex.: `Documentos\News Search`): o
Windows limita caminhos a 260 caracteres e os modelos ficam em subpastas profundas; o instalador avisa se passar disso.

Depois disso, as próximas atualizações voltam a ser feitas pelo botão **Atualizar agora**. O `reparar.cmd` também fica
na pasta da instalação para uso futuro (pode ser repetido: retoma downloads e não refaz o que já está correto).

### Publicar uma versão (mantenedor)

1. Atualize `VERSION` (ex.: `1.1.0`) e a seção correspondente em `CHANGELOG.md`; faça commit e push na `main`.
2. No GitHub: **Actions → Release → Run workflow** e informe a mesma versão.
   O fluxo valida, audita arquivos e histórico contra credenciais, roda os testes, compila a interface, gera pacote,
   manifesto, checksums e changelog, assina e publica o release. Pushes comuns nunca publicam.
   Num runner Windows, monta o aplicativo executável (PyInstaller + Inno Setup, modelos oficiais), roda a
   verificação real e o teste de ponta a ponta do executável instalado (`tools.desktop_e2e`: instalação, assinatura
   inválida recusada, atualização com download interrompido e retomado, dados preservados, desinstalação). Se esse
   teste falhar, nada é publicado. O release leva `NewsSearch-Setup.exe`, `NewsSearch-Repair.exe` e
   `news-search-desktop-X.Y.Z.zip` (pacote da atualização automática, no mesmo manifesto assinado).
   Build local: `backend\desktop\packaging\build.ps1` (Inno Setup 6 instalado por usuário ou em Program Files).

Configuração única no GitHub (**Settings**):
- **Environments → New environment → `release`**: em *Deployment branches*, só `main`. Opcional: *Required reviewers*
  (aprovação antes de publicar).
- No ambiente `release`, **Environment secrets → `RELEASE_SIGNING_KEY`**: o conteúdo do arquivo de chave privada gerado
  para este projeto (fora do repositório). Sem esse segredo nada é publicado. Guarde uma cópia segura da chave: se ela
  for perdida, as instalações existentes não aceitarão versões assinadas com outra.
- **Actions → General → Workflow permissions**: *Read repository contents* (o fluxo pede escrita só na publicação).

Arquitetura, decisões e limitações: [CLAUDE.md](CLAUDE.md). Validação com testes reais:
[docs/RELATORIO_VALIDACAO.md](docs/RELATORIO_VALIDACAO.md).
