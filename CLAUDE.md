# News Search — Projeto Piloto (motor "Global News Intelligence")

Motor local de inteligência jornalística: encontra notícias reais publicadas num intervalo de datas
em 48 veículos (BR, US, AO, ES) e as apresenta por categoria (8 editorias) em quatro colunas: **Notícia** (título clicável) |
**Origem** (país cadastrado do veículo) | **Fonte** | **Acesso** (gratuita, cadastro, limitado, assinatura, indeterminado). Sem resumos, sem IA generativa, sem serviços pagos. Fuso: `America/Sao_Paulo`.

## Executar

```powershell
# 1ª vez (backend)
cd backend; python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
# 1ª vez (frontend; o npm do nvm4w desta máquina está quebrado: use o do Program Files)
cd ..\frontend; & "C:\Program Files\nodejs\npm.cmd" install; & "C:\Program Files\nodejs\npm.cmd" run build
# Rodar (serve API + interface compilada): http://127.0.0.1:8000
cd ..; .\start.ps1
# Opcional: coleta incremental (alimenta o arquivo local de histórico); pode ir para o Agendador de Tarefas
.\collect.ps1
```

Outro computador (sem pré-requisitos): `instalar.cmd` → `instalar.ps1`, 7 etapas idempotentes e retomáveis (downloads
`.part` com HTTP Range em `%LOCALAPPDATA%\NewsSearch\downloads`). Python: reutiliza 3.11–3.13 x64 (venv, PEP 514,
`py`, PATH); senão, CPython oficial da PSF no nuget.org (versão e SHA-512 fixados em `instalar.ps1`; Authenticode PSF
em python.exe/dlls) extraído em `%LOCALAPPDATA%\Programs\NewsSearch\Python313`: sem MSI, PATH ou registro (o
instalador .exe por usuário sobrescreveria a chave PEP 514 `HKCU\…\PythonCore\3.13` de outro Python, como o da
Microsoft Store). Depois: venv, pip, modelos Argos (extração em pasta temporária e troca atômica), fastembed, atalho e verificação
final (`updater.py --diagnose`: ambiente, dependências, modelos, TLS com o GitHub; TLS só avisa).
Ao atualizar o Python: trocar `$PyVersion` e `$PySha512` (campo `packageHash` do catálogo nuget.org). O atalho e
`abrir.cmd` sobem o servidor oculto se `/api/health` não responde (log/PID em `backend/data/`) e abrem o navegador;
`parar.cmd` encerra. `-ExecutionPolicy Bypass` só no processo (políticas por GPO prevalecem). `frontend/dist` é
versionado: após mudar a interface, `npm run build` e commitar o `dist`.

Atualização (GitHub Releases): versão em `VERSION` (semver; rodapé e `/api/health`). `app/updates.py` consulta
`/releases/latest` (sem token; cache 15 min + ETag; 403/429 respeitam `x-ratelimit-reset`; falha nunca bloqueia) e, no
clique, inicia `backend/updater.py` (só biblioteca padrão, cópia em `data/update/run` + `vendor/` com truststore e
`cacert.pem` do certifi, Python base do venv com `-I`, processo destacado). **TLS** (`updater.ssl_context`, usado também
na consulta via httpx): verificação sempre obrigatória; truststore (cadeia do Windows: raízes baixadas sob demanda,
certificados corporativos) + raízes do certifi; proxy do sistema via urllib. Causa da falha das versões ≤ 1.0.2: `ssl`
padrão só lê raízes já gravadas no Windows; em PC novo faltam Sectigo E46/ISRG (GitHub) ⇒ `unable to get local issuer
certificate`. O atualizador: manifesto assinado (Ed25519; chave pública em `updater.PUBLIC_KEY`, privada só no segredo
`RELEASE_SIGNING_KEY` do ambiente `release`) → download retomável + SHA-256 → extração validada (Zip Slip, áreas
protegidas, hash por arquivo) → dependências ANTES de parar o motor (`probe_env` compara `requirements.txt` com o venv:
atende ⇒ mantém; falta/diverge ⇒ copia o venv para `.venv.new` e `pip install -r` instala só o necessário; venv
quebrado ⇒ recria; valida com nova sondagem + `pip check` + `import app.main` da nova versão) → modelos ausentes
(pares Argos de `settings.yaml`, fastembed) → drain (`/api/update/drain`, token) →
shutdown → serve o progresso na mesma porta → backup (arquivos, venv, SQLite via API de backup) → aplica → reinicia e
valida versão + `/api/catalog`; falha ⇒ rollback. Falhas viram `StepError` (etapa, componente, causa, como resolver) em
`progress.json` (`failed_step`, `component`, `cause`, `hint`, `log_file`) e em `data/update/update.log` (com traceback
e saída do pip). `reparar.cmd` → `reparar.ps1` (não depende do atualizador instalado): acha a instalação (pasta, atalho
ou `-Pasta`), recria o venv com `instalar.ps1` só se quebrado, baixa a última release com .NET (TLS do Windows), confere assinatura com o
`updater.py` JÁ instalado e extrai o novo, para o motor, roda `updater.py --repair` (mesmo fluxo, pacote local) e por fim o `instalar.ps1` NOVO
(atalho, modelos, `--diagnose`). Caminhos: sentencepiece não abre caminho com acento no Windows ⇒ `model_proto` (bytes);
`instalar.ps1` recusa pasta > 95 caracteres (MAX_PATH, arquivo mais profundo do fastembed); `updater.py` força UTF-8 na
saída (`-I` ignora PYTHONIOENCODING). Downgrade recusado; trava `data/update/update.lock`. POSTs exigem
Host/Origin locais + `X-News-Search: 1` (anti-CSRF). Migrações de banco: acrescentar em `store._MIGRATIONS` (user_version).
Release: `.github/workflows/release.yml` (workflow_dispatch, só dono + main) usa `tools/release.py`
(validate/audit/package/sign/verify). Testes: `python -m unittest discover -s tests`. Para testar o fluxo localmente,
`NEWS_SEARCH_UPDATE_API`/`NEWS_SEARCH_UPDATE_PUBKEY` aceitam só 127.0.0.1.

Desenvolvimento da interface: `npm run dev` em `frontend/` (http://localhost:5173, proxy `/api` → :8000).

**Aplicativo executável (Windows)** — `backend/desktop/` (o método por script continua valendo; não remover):
- Build: `backend\desktop\packaging\build.ps1 [-SkipDeps] [-WebView2Bootstrapper exe]` → `build\desktop\`
  (`stage\`, `NewsSearch-Setup.exe`). Etapas: deps de `packaging/requirements-desktop.txt` no `.venv` → lançador C#
  (`launcher/Launcher.cs`, `csc.exe` do .NET 4 do Windows) → PyInstaller (`newssearch.spec`: NewsSearchApp em pasta +
  NewsSearchUpdate.exe arquivo único, que é também o `NewsSearch-Repair.exe`) → montagem → selftest congelado com os
  modelos reais → Inno Setup 6 (`installer.iss`: por usuário, `lzma2/max` + processo separado; `ultra64` estoura memória).
- Instalação: `%LOCALAPPDATA%\Programs\News Search\{NewsSearch.exe (lançador), NewsSearch-Repair.exe, current.json,
  pending.txt, app\<versão>\{NewsSearchApp.exe, _internal\, NewsSearchUpdate.exe}}`. Dados (HOME do app congelado):
  `%LOCALAPPDATA%\NewsSearch\{data, models}`. Lançador lê `current.json` (versão ativa + anterior); `pending.txt` conta
  aberturas sem confirmação: no 2º início sem confirmar volta à anterior (queda de energia no meio da troca);
  `current.json` inválido ⇒ maior versão válida em `app\`. Desinstalação: `--quit`, remove Run e pergunta pelos dados.
- `host.py`: instância única (mutex + IPC por HTTP com token em `data/desktop-runtime.json`), uvicorn em porta livre
  (47800–47809), janela principal e widget em processos pywebview separados (`window.py`; WebView2 via pythonnet),
  bandeja (pystray), preferências `data/desktop.json` (`prefs.py`, tudo desligado por padrão), autostart em
  HKCU\…\Run (`--autostart`), agendador (verificação a cada 6 h, volta da internet/suspensão, backoff; libera modelos
  ociosos). Modelos só carregam com a janela principal aberta. `migrate.py`: cópia consistente do SQLite da instalação
  por script e renomeia o atalho antigo. `selftest.py` (`--selftest [--ensure-models] [--json] [--log]`), `--migrate`
  (etapa 8 do atualizador). API própria em `app/desktop_api.py` (`/api/desktop*`).
- Atualizador do executável (`updater_app.py`, só biblioteca padrão + `updater.py`; janela Win32 em `progress_win.py`,
  sem tkinter: o Python embarcado não tem Tcl/Tk). `app/updates.py` copia o NewsSearchUpdate.exe da versão atual para
  `data/update/run/NewsSearchUpdate-<id>.exe` e o inicia destacado. 10 etapas (manifesto assinado → download retomável →
  extração verificada → selftest da nova versão com cópia do banco → backup → drain/shutdown → instala lado a lado →
  `--migrate` no banco real → reinício → validação e remoção de `pending.txt`); falha após parar ⇒ rollback. Trava
  liberada assim que o trabalho termina (a janela de resultado pode ficar aberta). Pacote no release:
  `news-search-desktop-<v>.zip` (seção `desktop` do manifesto, `tools.release desktop`; `min_from` opcional).
- Teste real: `python -m tools.desktop_e2e --setup … --app-dir …` (instala, recusa assinatura inválida, atualiza com
  queda de conexão + Range, confere dados, desinstala; versões de teste com chave efêmera e API imitada em 127.0.0.1).
  Roda no workflow de release e bloqueia a publicação. Recusa rodar sobre uma instalação existente.

Modelos locais (não versionados, ~400 MB):
- `backend/models/argos/en_pb-1_9`, `es_pt-1_0`: baixados do índice oficial Argos
  (`https://argos-net.com/v1/translate-{par}.argosmodel`, extrair o zip na pasta do par).
- `backend/models/fastembed/`: baixado automaticamente pelo fastembed no 1º uso.

Ferramentas (em `backend/`, com `PYTHONPATH=.`):
- `python -m tools.run_search 2026-12-08 2026-12-14 --countries BR,US --categories rh,economia` — pesquisa real pela CLI
  (funil por fonte: candidatos → no período → relevantes → exibidos, estado e país do acontecimento).
- `python -m tools.validate AAAA-MM-DD --out ../docs/validacao.json` + `python -m tools.report ../docs/validacao.json
  --before ../docs/validacao_v1.json > ../docs/RELATORIO_VALIDACAO.md` — bateria real e relatório.
- `python -m tools.eval_classify -v` — acurácia da classificação contra `tests/gold_classify.yaml` (títulos reais rotulados).
- `python -m tools.collect [--days 2] [--stats]` — coleta incremental / conteúdo do arquivo local.
- `python -m tools.source_status ...`, `python tools/probe_sources.py dominio...`, `python tools/check_urls.py url...` —
  sondagem de fontes (check_urls usa o mesmo analisador RFC 9309 do motor).

## Arquitetura

```
frontend/ (React 19 + Vite 7 + Tailwind 4; bandeiras: flag-icons; fontes Playfair Display/Montserrat via @fontsource —
          tudo local, sem CDN)
  src/App.jsx        duas telas (hash `#/resultados`, history.pushState; `scrollRestoration` manual). Inicial: tarja
                     deslizante (CSS, duas cópias, pausa no hover/foco; contagens do /api/catalog) + título "News Search"
                     centralizado (Playfair) + PanelTop + PanelExtras ao lado da "Pauta da busca" (coluna fixa,
                     grupos 01–05). Pesquisar: grupos recolhem (`.fold-y`, seleções preservadas, `inert`), rola até a
                     área de carregamento: barra com % real (fontes processadas ÷ total) só na etapa "pesquisando
                     fontes", indeterminada nas demais; mensagens "Aproveite!" 2 s / aviso 6 s com fade; "Cancelar
                     pesquisa" (POST /api/search/{id}/cancel; respostas antigas ignoradas por `jobId`). Parciais não são
                     exibidas: só no fim abre #/resultados e rola até o início dos resultados. Erro ou zero notícias ⇒
                     mensagem + "Editar pesquisa". Resultados: cabeçalho compacto, PanelStrip, coluna esquerda fixa
                     (status + filtros dinâmicos; recolhível abaixo de 1024 px). Bandeiras sempre coloridas. Filtros
                     pós-pesquisa: "Origem do veículo" e "País do acontecimento". Editorias (paginação de 50) com
                     cabeçalho fixo por editoria (position: sticky, sem listener de rolagem: título + contador + cabeçalho
                     da tabela; cabeçalho e corpo são tabelas separadas com o mesmo <colgroup> ⇒ colunas alinhadas; no
                     celular, linhas empilhadas e a legenda fica no título). Filtro "Acesso" e opção "Somente notícias
                     gratuitas" (`free_only`, filtrada no servidor). Cantos sempre retos (regra global em index.css);
                     prefers-reduced-motion desliga tarja, fades e rolagem suave. Barra do topo (data, status, interruptores
                     `Switch.jsx` "Tempo em destaque" e "Modo escuro", Configurações) fixa: altura medida vira `--nav-h` (tops dos sticky e `scroll-padding-top`). Largura
                     máxima 2000 px. Pesquisar rola até o título "Pauta da busca". Layout em `ns.layout.v1`
  src/Panel.jsx      PanelTop por layout: "classico" = três colunas (≥ 1280 px; 768–1279: tempo na linha de cima)
                     Horários | Tempo (mais largo) | Câmbio; "tempo" = Tempo (2/3) | Horários (1/3) e moedas na tarja
                     (`FxMarquee`, mesmas preferências do modal Moedas; `Marquee.jsx`) · PanelExtras: Agenda ·
                     PanelStrip: linha de resumo
  src/Clocks.jsx     faixa de relógios: um quadrado por deslocamento UTC atual (mais cedo → mais tarde), todos do tamanho do
                     maior (grid auto-fit + auto-rows-fr); "UTC±0 (Marco Zero)"; Brasil = título + estados do fuso
                     (`BR_REGIONS`; no fuso de Brasília, resumo "DF e n estados"). Botão "Fusos" (sempre visível) abre modal
                     com todos os países/territórios por fuso (país repetido em cada fuso que tem; filtro; foco preso, Esc):
                     caixa = fixar na faixa (`cc|fuso IANA`, segue o horário de verão), "Destaque" = borda dourada por
                     deslocamento; preferências em localStorage `ns.clocks.v1`, "Restaurar padrão". Intl, 1 s, sem serviço
                     externo. `src/tzcountries.js` é gerado do `zone.tab` do tzdata do venv (Antártida excluída): ao
                     atualizar o tzdata, regerar (script em Python de poucas linhas: código, fuso, comentário).
  src/Currencies.jsx faixa de câmbio logo abaixo dos relógios, mesmo funcionamento: botão "Moedas" (sempre visível) abre modal
                     com as 29 moedas de /api/fx por região; caixa = um quadrado por moeda na faixa (sem agrupar, na ordem
                     em que foi marcada), "Destaque" por moeda; localStorage `ns.fx.v1` (padrão USD, EUR, GBP, AOA).
                     Botões só com ícone, empilhados à direita (Moedas em cima, Calculadora embaixo; `IconButton` com
                     dica no hover/foco). Precisão dinâmica (≥ 4 algarismos significativos). Sob a faixa: frase curta + "i" (balão com as fontes, link
                     para o site oficial, moedas e datas de referência); avisos de falha/desatualização sempre visíveis.
                     Botão "Calculadora" no lado oposto (modal): valor × reais/unidade da origem ÷ reais/unidade do
                     destino (real incluído; cotação cruzada, sem spread/IOF, procedência de cada cotação); aceita
                     "1.500" (milhar) e "250,75"; última escolha em `ns.fxcalc.v1`.
  src/Dialog.jsx     modal compartilhado (Fusos, Moedas, Calculadora): Esc, clique fora, foco preso; barra opcional com
                     filtro e "Restaurar padrão";
                     botão da faixa e preferências {pins, highlight} em localStorage
  src/Almanac.jsx    Weather · Agenda · AlmanacTicker; cada painel busca sozinho, com atualização periódica, e
                     falha vira "indisponível". Tempo (padrão Itu - SP; `ns.weatherCity.v2`): paisagem de fundo
                     (`public/clima/*.webp` + manifest.json → `/clima/`, servido pelo FastAPI com cache de 1 dia; entra no
                     build e no pacote de release) escolhida por `weatherArt(código WMO, noite, now|day)`: condição atual
                     por padrão, os três dias são clicáveis ("Ver agora" volta). Noite = hora local da cidade fora de
                     nascer/pôr do sol (senão `is_day`). Só há paisagens noturnas de chuva/tempestade: noite com céu
                     limpo/nuvens/nevoeiro, neve, código ausente ou imagem que falha ⇒ fundo neutro (nunca "céu aberto").
                     Resumo diário: nublado ⇒ muitas-nuvens, trovoada ⇒ sol-temporal; atual: encoberto/tempestade.
                     Troca em 800 ms (camada nova só depois de `img.decode()`), gradiente escuro e texto branco; fonte
                     (CC BY 4.0) e hora da atualização no balão do "i" ao lado de "Tempo agora"
  src/flags.jsx      Flag/Globe compartilhados (flag-icons local)
  src/Access.jsx     ícones de acesso (traço reto), tooltip por linha e legenda em popover (hover, clique/toque, Esc)
  src/theme.js       claro/escuro: `data-theme` no <html>; `ns.theme.v1` (aplicado em index.html antes da 1ª pintura) e, no
                     executável, `theme` em desktop.json (o widget acompanha). Cores só pelas variáveis de index.css
                     (paper, ink, gold, up, down, warn, `--ns-shade-*`, `--ns-scrim`); nunca cor fixa no componente,
                     exceto sobre as paisagens do tempo. Fundo da janela: `PAPER` em desktop/window.py
  src/index.css      tema: --font-display (Playfair: masthead, seções, manchetes) · --font-sans (Montserrat: interface)
  src/filters.js     filtros pós-pesquisa (funções puras: facetas, união/interseção, ordenação)
  API: GET /api/catalog · POST /api/search → job_id · GET /api/search/{id}?rev=N (resultado só quando muda) ·
       POST /api/search/{id}/cancel (anti-CSRF; status "cancelled", nada vai ao cache) · GET /api/fx
       · GET /api/weather?city=ID · GET /api/agenda
backend/
  config/  settings.yaml countries.yaml categories.yaml sources.yaml glossary.yaml almanac.yaml ← TUDO por configuração
  app/net.py       HTTP seguro: allowlist + bloqueio de IP não público (anti-SSRF, a cada redirecionamento), robots.txt,
                   timeout, retry/backoff, semáforos global/por host, limite de bytes, cache; erros tipados por natureza
                   (robots | acesso | temporária | política | não encontrado | conteúdo)
  app/robots.py    RFC 9309 completo (ver Decisões)
  app/store.py     SQLite (data/cache.sqlite3): HTTP, robots, metadados de página, traduções, embeddings, pesquisas e
                   **article** (arquivo local de notícias = histórico próprio)
                   Faxina (`Store.housekeeping`, 2 min após abrir e a cada 24 h; prazos em `store.RETENTION`): apaga
                   http_cache > 31 d, page_meta/article_access/robots > 30 d, pesquisas > 30 d (a mais recente fica) e
                   embeddings sem uso há 60 d (`used_at`, migração 3); VACUUM se o livre passar de 25% e 8 MB.
                   Nunca apaga `article`, `fx` nem traduções. Backups do atualizador: 2 (script e executável); job-*.json
                   de `data/update/run` > 1 dia apagados; `desktop-stderr.log` gira em 1 MB
  app/collectors/  coletores GENÉRICOS (nenhum código por veículo)
    feeds.py rss · wordpress.py wp_api · sitemaps.py news_sitemap/sitemap_archive · pages.py html_links (listagem
    pública do veículo → links → JSON-LD de cada artigo) · indexes.py gdelt/google_news · metadata.py JSON-LD/OG
  app/engine/search.py    job assíncrono: fontes em paralelo e isoladas, publicação parcial a cada 1,2 s, fase GDELT
                          complementar, estados das fontes, dedup/ranking sem truncamento, tradução, links
  app/engine/classify.py  categorias, ruído, anúncios, clickbait, **localização do acontecimento**
  app/engine/access.py    acesso por matéria: detect(html) lê só metadados públicos (JSON-LD isAccessibleForFree, também em
                          hasPart; meta content_tier) → resolve(policy, sinal): evidência da matéria > padrão do veículo
  app/engine/nlp.py       embeddings (fastembed ONNX) e tradução (CTranslate2/Argos) com proteção de entidades
  app/fx.py               câmbio em BRL (1 unidade em reais) de fontes oficiais gratuitas, por moeda em ordem de
                          preferência: BCRA (25 moedas, cruzadas via ARS; variação contra o dia útil anterior), BNA/Angola
                          (AOA; variação pelo histórico local, tabela fx) e BCB (arquivo diário de fechamento, venda: KRW
                          PLN AED SAR e reserva das demais). Sem valor ⇒ "indisponível" (nunca estimado); data com mais de
                          4 dias ⇒ "desatualizada". Cache de 30 min; falha total mantém a última cotação, sinalizada
  app/almanac.py          painéis editoriais (config/almanac.yaml), sob demanda, cache em memória por painel (`_Panel`:
                          falha mantém o último dado bom com `stale`; sem dado ⇒ erro isolado) + cache HTTP do Fetcher;
                          hosts entram na allowlist por `almanac.hosts()`. Tempo: Open-Meteo (atual: temperatura, código
                          WMO, is_day; hoje + 2 dias: código WMO, mín/máx, probabilidade máx. de chuva, nascer/pôr do
                          sol em hora local; 60 min).
                          Agenda (hoje + 6, refaz na virada do dia): lista da ONU (data de referência por linha; regras
                          `movable`/`year_only` para datas móveis; semanas = 7 dias; organismo pelo sufixo [WHO]…) com nome
                          em português da UNRIC ligado pelo link oficial (ou pela data, se único) e ajustes `pt_br`; sem
                          nome oficial em pt ⇒ nome oficial em inglês (itálico), nunca tradução automática. Nacionais
                          calculados de regras legais (fixas, Páscoa ± n, n-ésimo/último dia da semana; ponte de Angola,
                          folga federal observada dos EUA)
  app/main.py             FastAPI; serve frontend/dist em / (assets com cache imutável)
  app/desktop_api.py      endpoints do aplicativo executável (configurações, widget, IPC, diagnóstico, migração)
desktop/ (backend/desktop)  aplicativo Windows: host, janelas, bandeja, widget, atualizador e empacotamento (ver acima)
frontend/src/Settings.jsx  Configurações do aplicativo (só no executável) · Widget.jsx widget (260–2000 px; ≥ 768 px: tempo e
                          manchetes lado a lado) · desktop.js ponte
```

Pipeline por fonte: coletores próprios + arquivo local em paralelo → fusão por URL canônica (gravação no arquivo local)
→ validação de datas → filtros → classificação → leitura de metadados das páginas mais promissoras → resultado parcial
publicado. Em paralelo, GDELT (1 consulta por país) entra como fase complementar só com URLs ainda não vistas.
Global: deduplicação por URL e por acontecimento → ranking → tradução (parcial durante a pesquisa) → validação de links.

### Decisões essenciais
- **Datas**: só valem como publicação `published` (RSS pubDate, WP `date_gmt`, `news:publication_date`, JSON-LD
  `datePublished`), `url` (data no caminho), `bucket` (sitemap diário) e `gn`. `lastmod`/`updated`/`indexed` (GDELT)
  nunca são exibidos: o item só entra se a página confirmar a data.
- **Títulos**: sempre os do veículo (feed, sitemap, WP, JSON-LD/OG); slug só pré-classifica.
- **robots.txt (RFC 9309)**: grupos combinados por agente, curingas `*`/`$`, regra mais longa vence (empate → allow),
  ≥500 KiB lidos. 2xx = regras; 4xx = sem restrições; 5xx/rede/429 = inacessível → proibição completa, exceto se houver
  cópia anterior (até 30 dias, tabela `robots`); cópia reutilizada por 24 h.
- **Estados das fontes**: operacional · parcial · sem notícias no período · sem cobertura para o período (feeds só
  alcançam dias recentes) · bloqueada (robots ou 401/403/WAF; `access_check` diagnostica fontes sem método próprio) ·
  temporária · sem método (site acessível sem feed/sitemap/API/data verificável). Falha da GDELT não rebaixa fonte
  com métodos próprios. Contadores por fonte: candidatos → no período → relevantes → exibidos (os mesmos da interface).
- **Sem truncamento**: nenhuma cota por categoria/fonte/país. Ordenação por relevância com penalidade leve à n-ésima
  notícia da mesma fonte (diversidade, `source_diversity_penalty`); a interface pagina. Tetos restantes são de CPU/rede
  e configuráveis (`max_candidates_embed_per_source` 5000, `metadata.max_pages_per_source` 40, `wp_api.max_pages`,
  `sitemap.max_urls_per_source`).
- **Classificação**: 0,6 × semântica (protótipos multilíngues) + 0,4 × léxico + priors da fonte; `lexicon_gate` por
  categoria (sem termo característico no título o escore cai: RH, Corporativo, Positivas); ruído descarta;
  `negative_terms` derrubam Positivas (inclui guias/explicadores). Avaliar mudanças com `tools.eval_classify`.
  **Uma editoria por notícia** (argmax ≥ `min_category_score`) ⇒ nenhuma notícia aparece em duas editorias.
  Fronteiras: **Tecnologia** (IA, software, ciber, nuvem, dados, hardware/chips, robótica, Big Techs, startups;
  `lexicon_gate` 1,0) × **Tecnologia e IA aplicada ao RH** (`rh_tech`, `gate_all`: interseção obrigatória de dois grupos
  léxicos, tecnologia E trabalho/RH; com ambos +0,06, sem um deles × 0,55, exceto fonte com prior) × **RH** (gestão de
  pessoas sem tecnologia) × **Corporativo** (sem termos de IA/tecnologia desde a criação de Tecnologia). `negative_terms`:
  `rh_tech` exclui ciberataques, chips, bolsa (dados de funcionários vazados = Tecnologia); `rh` exclui "treinamento de
  IA" (treinar modelos ≠ capacitação). Ofertas de loja ("% off", "em promoção na", "chollo"…) são anúncio
  (`filters.ad_title_patterns`). Consequência: só "RH" selecionado não traz mais as notícias de IA no RH.
  **Neurogestão** (`neurogestao`, 1.0.8; `gate_all`: termo de neurociência/cognição/emoção/estresse/decisão E termo de
  gestão/trabalho; `negative_terms` excluem doenças, tratamentos, implantes e pseudociência como PNL e "cérebro
  direito"; "comportamento" genérico não basta, só expressões como "comportamento organizacional").
  Avaliação (dez/2026): 232/247 = 93,9% (base anterior 176/187 = 94,1% sem as editorias novas).
- **Deduplicação**: URL canônica; mesmo acontecimento (cosseno ≥ 0,80, entre idiomas): mesma fonte = duplicata; entre
  fontes até 3 perspectivas, exceto cópias quase idênticas (≥ 0,93). `cluster` na resposta identifica o acontecimento.
- **Origem** (coluna Origem, filtro "Origem do veículo") = `country` cadastrado da fonte em `sources.yaml`, por
  `source_id`: determinística, sem IA/título; todas as notícias de um veículo têm a mesma origem. Link → veículo pelo
  domínio cadastrado mais específico (`Source.owns_host`/`Config.source_for_url`): edição/subsidiária com domínio
  próprio sob o de outro veículo (Cinco Días em elpais.com) pertence a ela; domínio repetido entre fontes é erro de
  carga. Na inicialização, `store.archive_reassign` corrige a fonte de artigos antigos do arquivo (resto intacto).
- **Acesso** (coluna/filtro Acesso): `sources.yaml > access` = padrão do veículo `{model: free|paid|hybrid,
  paywall: registration|metered|hard, marks_paywall}`; a evidência da própria matéria prevalece. A página é lida
  junto com os metadados (`fetch_meta`, robots respeitado) e, após a seleção, `_verify_access` lê as exibidas de
  veículos não gratuitos ainda sem evidência (`settings.access.verify_max*`). Sinal guardado no SQLite
  (`article_access`: 30 dias; falha de leitura 3 dias). 403/CAPTCHA/robots/página sem dados de artigo = sem evidência,
  nunca paywall; sem marcação só é "gratuita" se o veículo é gratuito ou `marks_paywall` (marcação confirmada em
  páginas reais); senão, veículo híbrido ⇒ indeterminado. Nunca contorna paywall/login. Mesmo acontecimento: cópia
  quase idêntica gratuita substitui a paga se a relevância é equivalente (≤ 0,05; qualquer uma com `free_only`), e a
  paga aponta `free_alt` (link "Alternativa gratuita"), que passa à frente quando equivalente.
- **País do acontecimento** (metadado `event_countries`; filtro próprio e dica ao passar o mouse na Origem) ≠ origem: países/regiões citados no título →
  na URL → seção nacional do site (`domestic_sections`); 3+ países ou região/organismo multilateral = Internacional;
  sem evidência = Não identificado. Base da inferência em `event_basis`. Gazetteer de outros países só para isso.
- **Tradução**: direta (mais fluente); se perder sigla/nome/termo do `glossary.yaml`, retraduz com esses trechos
  protegidos por marcadores `[n]`; siglas do glossário viram a forma pt-BR (AI→IA, HR→RH).
- **GDELT DOC 2.0**: limite oficial 1 req/5 s por IP; bloqueio global com intervalo de 5,5 s, divisão do período ao meio
  quando satura (250), orçamento de 10 consultas/pesquisa, 429/conexão derrubada ⇒ pausa de 10 min (não insiste).
- **Links**: na interface valida só os vindos de índices externos (`validate_links_scope: external`); os obtidos do
  próprio veículo já foram verificados na origem. A bateria de testes valida todos.
- **Modelos locais**: fastembed/ONNX (~3 ms/título em lote) e CTranslate2 int8 (~0,03 s/título em lote); sem PyTorch.
  XML/HTML lidos por regex sobre texto (sem entidades externas → imune a XXE); só campos estruturados e `href`.
- **Painéis editoriais** (tempo, agenda): nunca bloqueiam a abertura nem a pesquisa (nada na inicialização;
  cada painel tem endpoint, cache e falha próprios). Climatempo descartada: API (Advisor) é produto B2B contratado com
  token, sem plano gratuito público. Open-Meteo: gratuita só para uso **não comercial** (< 10 000 chamadas/dia),
  atribuição CC BY 4.0 obrigatória (exibida); uso comercial exige plano pago. O robots.txt de api.open-meteo.com é
  `Disallow: /` para rastreadores em geral; a chamada à API documentada usa `robots=False` (única exceção do sistema),
  amparada nos termos de uso da API. Google Doodles removidos na 1.0.6 (decisão do usuário).
  Agenda: só ONU/UNRIC (inclui dias de UNESCO, OMS, FAO…) e leis nacionais citadas em `almanac.yaml` (BR: Lei
  662/1949, 6.802/1980, 14.759/2023 e portaria anual do MGI para pontos facultativos; AO: Lei 11/18; ES: BOE; US:
  5 U.S.C. 6103). Feriados regionais/municipais não entram.
- **Conteúdo externo = dado não confiável**: texto plano limitado; nada externo é executado; links com
  `rel="noopener noreferrer nofollow"`. A interface só fala com o próprio servidor local.

## Adicionar país / fonte / categoria
1. País: bloco em `config/countries.yaml` (código — entre aspas se for `NO`/`ON`/`YES`, que o YAML lê como booleano —,
   nome, fuso, termos do gazetteer e `domestic_sections`). Idioma novo: par em `settings.yaml > models.translation_pairs`,
   termos em `categories.yaml` e entradas em `glossary.yaml`.
2. Fonte: sondar com `tools/probe_sources.py` e `tools/check_urls.py`; cadastrar em `config/sources.yaml` escolhendo
   coletores (preferência: `wp_api` → `sitemap_archive` → `news_sitemap` → `rss` → `html_links` → `gdelt`). Nunca inventar
   endpoints: só URLs que responderam 200 e são permitidas pelo robots.txt. Opções: `exclude_url_patterns`, `priors`,
   `max_concurrency` (WAF sensível a rajadas), `meta_date_regex` (data exibida fora do JSON-LD, ex.: SHRM),
   `access_check` (diagnóstico de bloqueio para fontes só com índice externo), `child_ttl` em `news_sitemap`
   (filhos volumosos e estáveis, ex.: arquivo da CNBC). Páginas sem data de publicação declarada ⇒ não usar sitemaps
   só com `lastmod` (ex.: Valor Económico/AO).
3. Novo tipo de coletor: `async (ctx, params) -> list[Candidate]` em `app/collectors/__init__.py` + `COLLECTOR_TYPES`.
4. Categoria: bloco em `config/categories.yaml` (protótipos multilíngues, léxico, `lexicon_gate` e `gate_all`
   opcionais, `negative_terms`) e rótulos em `tests/gold_classify.yaml` (aceita várias editorias: `a/b`). A interface
   (filtros, contadores, cabeçalhos fixos) lê as editorias de `/api/catalog`: não precisa de mudança.
   Testes: `tests/test_categories.py` (fronteiras sem carregar modelos).

## Limitações conhecidas
Detalhes e números em `docs/RELATORIO_VALIDACAO.md`.
- Google News RSS: `news.google.com/robots.txt` proíbe `/rss/` → coletor implementado, desativado. Não ativar enquanto
  houver restrição expressa (decisão registrada pelo usuário).
- GDELT: neste IP responde 429 mesmo respeitando 1 req/5 s; a própria GDELT recomenda a usuários de alto volume os
  datasets em lote (Web NGrams/GKG), que não trazem título utilizável (NGrams) ou exigem GBs/dia (GKG). Cobre ~3 meses.
- Fontes especializadas (dez/2026, endpoints 200 + robots): Tecnoblog, Olhar Digital, MIT Technology Review Brasil
  (BR); TechCrunch, HR Executive (US); Menos Fios (AO); Xataka, RRHHDigital (ES). WP API de Tecnoblog e TechCrunch é
  proibida pelo robots ⇒ feed/sitemap. HR Executive: Cloudflare (`max_concurrency: 1`; falha ocasional = temporária),
  sitemap só com lastmod (data confirmada na página, `datePublished` sem fuso ⇒ fuso do país do veículo,
  `Config.source_tz`) e `isAccessibleForFree=false` ⇒ `marks_paywall`. MIT TR Brasil e TechCrunch: híbridos sem
  marcação confirmada ⇒ indeterminado quando não há evidência.
- Bloqueadas (403/WAF): AP, RH Pra Você, VerAngola, Equipos & Talento. Sem método: Jornal de Angola (SPA sem
  feed/sitemap), Valor Económico/AO (páginas sem data). ANGOP: sitemaps declarados, servidor instável (503/erro de leitura).
  Recuperadas nesta etapa: HBR (listagem "The Latest" + JSON-LD) e Expansión (feed Google News da própria home).
- Histórico: longo para fontes com WP API/sitemaps de arquivo (BR forte; US: Bloomberg, CNN, CNBC, HR Dive, SHRM, HBR;
  AO: WP + Expansão). Espanha não publica arquivos acessíveis (hemerotecas bloqueadas/robots); a cobertura histórica
  espanhola passa a vir do **arquivo local** (coleta incremental) a partir de agora. Wayback CDX foi testado:
  lento/503 e sem títulos → não adotado.
- Links de WSJ/NYT/Bloomberg respondem 403 a robôs (abrem no navegador).
- Tradução local: boa na maioria; títulos em Maiúsculas Iniciais ainda geram construções literais. O original aparece
  ao passar o mouse.
- Painéis: Open-Meteo só para uso não comercial (rever se o Belon for comercial); dias da ONU recém-criados podem aparecer em inglês até a UNRIC
  publicar o nome em português; pontos facultativos federais do Brasil mudam por portaria anual (conferir `almanac.yaml`).
- País do acontecimento: só por título/URL/seção; notícias sem citação geográfica ficam "Não identificado".
- Aplicativo executável: sem certificado de assinatura de código (pago) ⇒ o SmartScreen avisa na 1ª execução ("Mais
  informações → Executar assim mesmo"); a integridade das atualizações vem da assinatura Ed25519 própria. WebView2 Runtime
  é exigido (já vem no Windows 11; o instalador leva o bootstrapper oficial, que precisa de internet). Instalador ~414 MB,
  instalado ~241 MB + modelos ~390 MB; RAM: motor com modelos ~845 MB, cada janela/widget ~110 MB + WebView2.
- Estado do aplicativo executável (1.0.5, dez/2026): validado em instalação real nesta máquina (instalar/desinstalar,
  atualização entre versões, pulo de versões, retomada de download, assinatura inválida, pacote corrompido, GitHub
  fora/lento/limite, sem internet, rollback, queda de energia, Repair, autostart, escala 125%; `desktop_e2e` 20/20).
  **Pendências** (não testadas): VM/Windows limpo, vários monitores, suspensão/retomada e volta da internet de forma
  física, clique no X com "minimizar para a bandeja" e na pergunta de dados da desinstalação, atualização do executável
  baixada do GitHub real (só possível a partir da 1ª release com o pacote desktop: testar ao publicar a seguinte).
  Otimização de memória (WebView2 por janela) ficou para depois.
