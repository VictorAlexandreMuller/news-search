# News Search — Projeto Piloto (motor "Global News Intelligence")

Motor local de inteligência jornalística: encontra notícias reais publicadas num intervalo de datas
em 40 veículos (BR, US, AO, ES) e as apresenta por categoria em quatro colunas: **Notícia** (título clicável) |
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
  src/App.jsx        layout editorial (jornal): faixa institucional, masthead, pesquisa (mesmo desenho do "Refinar
                     resultados": listas com caixas, todos/limpar), coluna esquerda fixa (status + filtros dinâmicos;
                     recolhível abaixo de 1024 px). Bandeiras sempre coloridas. "Fontes de Busca" agrupadas por país. Filtros pós-pesquisa
                     separados: "Origem do veículo" e "País do acontecimento". Câmbio (29 moedas em seções regionais,
                     precisão dinâmica ≥ 4 algarismos significativos) em coluna fixa à direita com rolagem própria
                     (≥1280 px; abaixo disso, grade compacta sob o título só com as prioritárias + "Todas as moedas"),
                     editorias (paginação de 50) com cabeçalho fixo por editoria (position: sticky, sem listener de
                     rolagem: título + contador + cabeçalho da tabela; cabeçalho e corpo são tabelas separadas com o
                     mesmo <colgroup> ⇒ colunas alinhadas; no celular, linhas empilhadas e a legenda fica no título).
                     Filtro "Acesso" e opção inicial "Somente notícias gratuitas" (`free_only`, filtrada no servidor).
                     Cantos sempre retos (regra global em index.css)
  src/Access.jsx     ícones de acesso (traço reto), tooltip por linha e legenda em popover (hover, clique/toque, Esc)
  src/index.css      tema: --font-display (Playfair: masthead, seções, manchetes) · --font-sans (Montserrat: interface)
  src/filters.js     filtros pós-pesquisa (funções puras: facetas, união/interseção, ordenação)
  API: GET /api/catalog · POST /api/search → job_id · GET /api/search/{id}?rev=N (resultado só quando muda) · GET /api/fx
backend/
  config/  settings.yaml countries.yaml categories.yaml sources.yaml glossary.yaml   ← TUDO orientado a configuração
  app/net.py       HTTP seguro: allowlist + bloqueio de IP não público (anti-SSRF, a cada redirecionamento), robots.txt,
                   timeout, retry/backoff, semáforos global/por host, limite de bytes, cache; erros tipados por natureza
                   (robots | acesso | temporária | política | não encontrado | conteúdo)
  app/robots.py    RFC 9309 completo (ver Decisões)
  app/store.py     SQLite (data/cache.sqlite3): HTTP, robots, metadados de página, traduções, embeddings, pesquisas e
                   **article** (arquivo local de notícias = histórico próprio)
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
  app/main.py             FastAPI; serve frontend/dist em / (assets com cache imutável)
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
4. Categoria: bloco em `config/categories.yaml` (protótipos multilíngues, léxico, `lexicon_gate` opcional) e rótulos
   em `tests/gold_classify.yaml`.

## Limitações conhecidas
Detalhes e números em `docs/RELATORIO_VALIDACAO.md`.
- Google News RSS: `news.google.com/robots.txt` proíbe `/rss/` → coletor implementado, desativado. Não ativar enquanto
  houver restrição expressa (decisão registrada pelo usuário).
- GDELT: neste IP responde 429 mesmo respeitando 1 req/5 s; a própria GDELT recomenda a usuários de alto volume os
  datasets em lote (Web NGrams/GKG), que não trazem título utilizável (NGrams) ou exigem GBs/dia (GKG). Cobre ~3 meses.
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
- País do acontecimento: só por título/URL/seção; notícias sem citação geográfica ficam "Não identificado".
