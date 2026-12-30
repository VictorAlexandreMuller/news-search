# Novidades

Cada versão publicada usa a seção correspondente abaixo como texto de "Novidades" na janela de atualização.

## 1.0.9
- **Modo escuro**: um interruptor na barra do topo alterna entre claro e escuro. A escolha fica salva e, no aplicativo para Windows, vale também para o widget.
- O layout da tela inicial agora é escolhido por um único interruptor ("Tempo em destaque").
- A largura do widget, em Configurações, vai agora até 2000 px (limitada à do monitor). Quando largo, o widget mostra o tempo e as manchetes lado a lado.

## 1.0.8
- Nova editoria **Neurogestão**: neuroliderança, neurociência aplicada à gestão de pessoas e aos negócios, tomada de decisão e vieses cognitivos, inteligência emocional, segurança psicológica, estresse, motivação, desempenho e aprendizagem corporativa, em português, inglês e espanhol. Notícias médicas sem aplicação nas empresas e pseudociência ficam de fora.

## 1.0.7
- Limpeza automática do banco local (ao abrir e uma vez por dia): páginas, metadados e cálculos guardados que já passaram da validade são apagados e o arquivo é compactado quando sobra muito espaço livre. O histórico de notícias, as cotações e as traduções são preservados.
- O aplicativo para Windows guarda agora os 2 backups mais recentes de cada atualização (antes eram 3) e não acumula mais arquivos temporários de atualizações nem registros de erro sem limite.

## 1.0.6
- Novo layout "Tempo em destaque": previsão do tempo ocupando dois terços da tela, horários internacionais à direita e as cotações das moedas correndo na tarja do topo. O layout atual continua disponível como "Clássico"; a escolha fica na barra do topo e é lembrada.
- A barra do topo (data, status, layout e Configurações) fica fixa ao rolar a página.
- A área de trabalho pode se estender até 2000 px de largura em telas grandes.
- Ao clicar em "Pesquisar", a página vai direto ao título "Pauta da busca", onde aparece o andamento.
- Os Google Doodles foram retirados do painel, da linha de resumo e do widget.

## 1.0.5
- Calculadora de câmbio: a bandeira do Brasil agora aparece quando o real brasileiro é escolhido como moeda de origem ou de destino.
- Nova tela inicial: tarja com o resumo do sistema acima do título e três painéis lado a lado (horários internacionais, previsão do tempo e cotações), com agenda da semana e Google Doodles mais bem explicados ao lado da "Pauta da busca".
- Previsão do tempo com paisagem de fundo conforme a condição atual, diferenciando dia e noite pelo nascer e pôr do sol da cidade; os três dias da previsão podem ser escolhidos para ver a condição de cada um.
- Moedas e Calculadora viraram botões com ícone e dica explicativa.
- Pesquisa com acompanhamento real: os filtros recolhem, uma barra mostra o percentual e as fontes já processadas, e os resultados abrem numa tela própria quando a busca termina. É possível cancelar a pesquisa em andamento e editá-la depois sem perder as seleções.
- Aplicativo para Windows 10/11 (NewsSearch-Setup.exe): janela própria, sem terminal e sem endereço local à vista; Python, bibliotecas e modelos de IA incluídos; não exige Python, Node, Git nem permissão de administrador. Atalho no Menu Iniciar (e, se escolhido, na área de trabalho), desinstalador, instância única e ícone na bandeja com opção de sair por completo. O método por scripts continua disponível.
- Configurações (todas desligadas por padrão): iniciar com o Windows, iniciar minimizado, minimizar para a bandeja ao fechar, ativar widget, iniciar somente o widget e restaurar padrão.
- Widget leve e sem moldura com tempo, relógios, câmbio, manchetes e agenda/Doodles: posição, tamanho, transparência, monitor, travamento, sempre visível e frequência de atualização ajustáveis; o clique abre o aplicativo nas notícias, e o widget não carrega os modelos de IA.
- Atualização automática do aplicativo: verificação ao abrir, a cada 6 horas, na volta da internet e ao sair da suspensão; aviso com versão atual, nova versão e novidades ("Atualizar agora" ou "Mais tarde"); 10 etapas com progresso real, assinatura e SHA-256 conferidos, download retomável, backup, migração do banco, validação e restauração automática da versão anterior em caso de falha. NewsSearch-Repair.exe recupera uma instalação danificada mantendo os dados.
- Dados do usuário (banco, histórico, preferências e modelos) ficam fora da pasta do programa e são migrados com segurança da instalação por scripts.

## 1.0.4
- Novas editorias "Tecnologia" e "Tecnologia e IA aplicada ao RH", com fontes especializadas gratuitas (Tecnoblog, Olhar Digital, MIT Technology Review Brasil, TechCrunch, HR Executive, Menos Fios, Xataka e RRHHDigital) e classificação revisada para que cada notícia apareça em uma única editoria.
- Painéis editoriais: previsão do tempo (padrão Itu - SP), agenda de datas da ONU e feriados nacionais, e Google Doodles recentes.
- Relógios por fuso: um quadro por horário (do mais cedo ao mais tarde), todos do mesmo tamanho, com os estados do Brasil em cada fuso; botão "Fusos" com todos os países e territórios, para fixar ou remover relógios da faixa e escolher quais fusos ficam em destaque.
- Câmbio em faixa logo abaixo dos relógios: um quadro por moeda, e o botão "Moedas" mostra as 29 moedas para escolher quais aparecem e quais ficam em destaque.
- Calculadora de câmbio: converte qualquer valor entre duas moedas (inclusive o real) pelas cotações oficiais do dia.
- Correção da atualização automática: em computadores com Windows recém-instalado o download do manifesto falhava com "CERTIFICATE_VERIFY_FAILED". A conexão segura agora usa o verificador de certificados do próprio Windows e, se necessário, as raízes públicas do certifi; a validação TLS continua sempre ativa.
- Antes de substituir a instalação, o atualizador confere Python, ambiente, dependências e modelos de IA e instala apenas o que é novo, ausente ou incompatível; a nova versão é testada com o ambiente escolhido.
- Caminhos com acentos (ex.: C:\Users\João) não impedem mais o carregamento dos modelos de tradução; o instalador avisa quando a pasta é longa demais para o Windows.
- Mensagens de falha com etapa, componente, causa e como resolver, e registro detalhado em backend/data/update/update.log.
- Novo reparar.cmd: atualiza ou recupera uma instalação sem depender do atualizador instalado (mantém dados, histórico, configurações, modelos e atalho).
- Coluna "Acesso" (gratuita, cadastro, limitado, assinatura, indeterminado), filtro por acesso, opção "Somente notícias gratuitas" e cabeçalhos fixos por editoria.

## 1.0.2
- Câmbio ampliado para 29 moedas em seções regionais (prioritárias, América do Sul, Europa, Ásia e outras), com bandeira, código ISO, valor de 1 unidade em reais e variação diária; precisão dinâmica (nada aparece como R$ 0,00).
- Nova fonte oficial: Banco Central do Brasil (fechamento diário), para won, zlóti, dirham e riyal e como reserva das demais. Cotações indisponíveis ou desatualizadas são sinalizadas.
- Coluna "Origem" (país cadastrado do veículo) no lugar de "País"; todas as notícias de um veículo têm a mesma origem.
- Filtros separados: "Origem do veículo" e "País do acontecimento".
- Edições e subsidiárias com domínio próprio (ex.: Cinco Días) atribuídas ao veículo correto, inclusive no histórico local.
- "Fontes de Busca" agrupadas por país e bandeiras coloridas em todo o sistema.

## 1.0.0
- Primeira versão estável: pesquisa em 40 veículos (BR, US, AO, ES), câmbio oficial e interface editorial.
- Instalador de um clique (sem pré-requisitos) e atalho na área de trabalho.
- Atualização automática pelo GitHub Releases, com verificação de assinatura, backup e restauração automática.
