# Relatório de validação — testes reais (etapa 2: refinamento)

Gerado por `tools/validate.py` + `tools/report.py` a partir de pesquisas reais (sem dados simulados). Janelas: recente = 08–14/12/2026; histórica = 07–09/11/2026. Nesta bateria **todos** os links exibidos são verificados (na interface, só os vindos de índices externos).

## Antes × depois

Antes = etapa 1 (limite de 40 notícias por categoria, 35% por fonte). Depois = sem truncamento.

| Pesquisa | Total antes | Total depois | Fontes com resultado antes | depois | Fora do intervalo (antes/depois) | Dup. URL (antes/depois) | Tempo antes | depois |
|---|---|---|---|---|---|---|---|---|
| BR:recente_7d | 166 | 892 | 9 | 9 | 0/0 | 0/0 | 15s | 55s |
| BR:historico_3d | 125 | 225 | 7 | 7 | 0/0 | 0/0 | 17s | 33s |
| US:recente_7d | 152 | 253 | 8 | 9 | 0/0 | 0/0 | 18s | 10s |
| US:historico_3d | 31 | 54 | 5 | 7 | 0/0 | 0/0 | 12s | 95s |
| AO:recente_7d | 77 | 116 | 6 | 6 | 0/0 | 0/0 | 14s | 25s |
| AO:historico_3d | 35 | 31 | 5 | 5 | 0/0 | 0/0 | 25s | 10s |
| ES:recente_7d | 145 | 245 | 8 | 9 | 0/0 | 0/0 | 30s | 17s |
| ES:historico_3d | 0 | 2 | 0 | 1 | 0/0 | 0/0 | 26s | 28s |

## Resultados por pesquisa

| Pesquisa | Corp. | RH | Econ. | Posit. | Pol. | Total | Fora do intervalo | Dup. URL | Dup. semântica entre veículos (≥0,93) | Acontecimentos com 2–3 veículos | Contadores consistentes | País identificado | Links OK | Links 403/não verif. | Tempo |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BR:recente_7d | 145 | 53 | 348 | 19 | 327 | 892 | 0 | 0 | 0 | 10 | sim | 659/892 (74%) | 730 | 162 | 55s |
| BR:historico_3d | 37 | 20 | 65 | 1 | 102 | 225 | 0 | 0 | 0 | 7 | sim | 159/225 (71%) | 224 | 1 | 33s |
| US:recente_7d | 28 | 28 | 120 | 9 | 68 | 253 | 0 | 0 | 0 | 5 | sim | 156/253 (62%) | 139 | 114 | 10s |
| US:historico_3d | 2 | 10 | 13 | 1 | 28 | 54 | 0 | 0 | 0 | 0 | sim | 32/54 (59%) | 53 | 1 | 95s |
| AO:recente_7d | 12 | 11 | 15 | 2 | 76 | 116 | 0 | 0 | 0 | 4 | sim | 97/116 (84%) | 114 | 2 | 25s |
| AO:historico_3d | 2 | 3 | 8 | 0 | 18 | 31 | 0 | 0 | 0 | 2 | sim | 18/31 (58%) | 31 | 0 | 10s |
| ES:recente_7d | 36 | 37 | 89 | 11 | 72 | 245 | 0 | 0 | 0 | 8 | sim | 166/245 (68%) | 245 | 0 | 17s |
| ES:historico_3d | 0 | 1 | 1 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | sim | 2/2 (100%) | 2 | 0 | 28s |
| ALL:recente_7d | 221 | 130 | 571 | 41 | 542 | 1505 | 0 | 0 | 0 | 24 | sim | 1076/1505 (71%) | 780 | 725 | 23s |

## Estado das fontes

Estados: **operacional** (todos os métodos próprios responderam); **parcial** (parte falhou); **sem notícias** (consultada com sucesso, nada publicado/relevante no período); **sem cobertura** (consultada, mas os métodos disponíveis — feeds/news sitemaps — não alcançam o período); **bloqueada** (robots.txt ou 401/403/WAF do veículo); **temporária** (5xx, tempo esgotado, limite de taxa); **sem método** (site acessível, mas sem feed/sitemap/API/data verificável; depende só de índice externo). A falha da GDELT (índice complementar) não rebaixa fontes que têm métodos próprios.

| País | Fonte | Estado 7d | Candidatos → no período → relevantes → exibidos (7d) | Estado histórico | Exibidos hist. | Métodos (itens ou erro, 7d) |
|---|---|---|---|---|---|---|
| BR | G1 | operacional | 5266 → 663 → 117 → 101 | operacional | 21 | rss: 400; sitemap_archive: 4682 |
| BR | Valor Econômico | operacional | 2789 → 1290 → 282 → 265 | operacional | 37 | news_sitemap: 720; sitemap_archive: 1445 |
| BR | Exame | operacional | 1856 → 767 → 182 → 166 | operacional | 57 | wp_api: 962 |
| BR | CNN Brasil | operacional | 3193 → 369 → 108 → 101 | operacional | 19 | gdelt: ERRO: GDELT (limite de taxa) HTTP 429; news_sitemap#1: 276; news_sitemap#2: 2566 |
| BR | Estadão | operacional | 1591 → 1169 → 40 → 38 | operacional | 37 | sitemap_archive: 1591 |
| BR | Folha de S.Paulo | operacional | 1785 → 220 → 35 → 33 | operacional | 1 | gdelt: ERRO: GDELT (limite de taxa) HTTP 429; rss: 300; news_sitemap: 1256 |
| BR | Poder360 | operacional | 1458 → 607 → 202 → 174 | operacional | 53 | wp_api: 749 |
| BR | Você RH | operacional | 21 → 16 → 2 → 2 | sem cobertura | 0 | news_sitemap: 3; sitemap_archive: 15 |
| BR | RH Pra Você | bloqueada | 0 → 0 → 0 → 0 | bloqueada | 0 | gdelt: ERRO: GDELT (limite de taxa) HTTP 429 |
| BR | Só Notícia Boa | operacional | 109 → 50 → 12 → 12 | sem cobertura | 0 | gdelt: ERRO: GDELT (limite de taxa) HTTP 429; rss: 50; news_sitemap: 9 |
| US | CNN | operacional | 554 → 224 → 29 → 29 | operacional | 12 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 531 s); news_sitemap: 110; sitemap_archive: 385 |
| US | Bloomberg | operacional | 3492 → 1311 → 80 → 80 | operacional | 11 | news_sitemap: 212; rss: 80; sitemap_archive: 3013 |
| US | The Wall Street Journal | operacional | 510 → 200 → 51 → 44 | operacional | 1 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 531 s); rss: 294 |
| US | The New York Times | operacional | 914 → 240 → 35 → 34 | sem cobertura | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 531 s); rss: 186; news_sitemap: 478 |
| US | Associated Press | bloqueada | 0 → 0 → 0 → 0 | bloqueada | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 531 s) |
| US | CNBC | operacional | 300 → 85 → 32 → 31 | operacional | 22 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 531 s); rss: 120; news_sitemap#1: 93; news_sitemap#2: 0 |
| US | Harvard Business Review | operacional | 10 → 5 → 5 → 5 | sem notícias | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 531 s); html_links: 5 |
| US | SHRM | operacional | 8216 → 9 → 9 → 9 | operacional | 2 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 531 s); news_sitemap: 8216 |
| US | HR Dive | operacional | 59 → 14 → 13 → 13 | operacional | 5 | rss: 10; sitemap_archive: 39 |
| US | Good News Network | operacional | 1955 → 27 → 8 → 8 | operacional | 1 | rss: 50; news_sitemap: 1866 |
| AO | Jornal de Angola | sem método | 0 → 0 → 0 → 0 | sem método | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 425 s) |
| AO | ANGOP | temporária | 0 → 0 → 0 → 0 | temporária | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 425 s); news_sitemap: ERRO: todos os sitemaps falharam: ReadError: https://angop.ao/sitemap_news.xml/ |
| AO | Novo Jornal | operacional | 190 → 76 → 24 → 24 | sem cobertura | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 425 s); news_sitemap: 100 |
| AO | O País | operacional | 499 → 202 → 39 → 35 | operacional | 11 | wp_api: 252 |
| AO | Expansão | operacional | 82 → 31 → 11 → 11 | operacional | 3 | rss: 30; news_sitemap: 0; sitemap_archive: 23 |
| AO | Valor Económico | sem método | 0 → 0 → 0 → 0 | sem método | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 425 s) |
| AO | Mercado | operacional | 122 → 50 → 13 → 11 | operacional | 3 | wp_api: 61 |
| AO | VerAngola | bloqueada | 0 → 0 → 0 → 0 | bloqueada | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 425 s) |
| AO | Correio da Kianda | operacional | 330 → 146 → 31 → 29 | operacional | 12 | wp_api: 165 |
| AO | Hold On Angola | operacional | 90 → 36 → 6 → 6 | operacional | 2 | wp_api: 45 |
| ES | El País | operacional | 347 → 125 → 14 → 13 | sem cobertura | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); rss: 218 |
| ES | El Mundo | operacional | 609 → 246 → 23 → 21 | sem notícias | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); rss: 25; news_sitemap: 335 |
| ES | ABC | operacional | 1231 → 510 → 47 → 47 | sem cobertura | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); rss: 25; news_sitemap: 677 |
| ES | La Vanguardia | operacional | 631 → 241 → 32 → 29 | sem notícias | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); rss: 358 |
| ES | Expansión | operacional | 148 → 68 → 20 → 19 | sem notícias | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); rss: 80 |
| ES | Cinco Días | operacional | 137 → 53 → 12 → 12 | sem cobertura | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); rss: 84 |
| ES | elEconomista | operacional | 1856 → 282 → 83 → 82 | sem cobertura | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); news_sitemap: 1593; rss: 20 |
| ES | RTVE | operacional | 162 → 66 → 9 → 8 | sem cobertura | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); news_sitemap: 96 |
| ES | Equipos & Talento | bloqueada | 0 → 0 → 0 → 0 | bloqueada | 0 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s) |
| ES | Corresponsables | operacional | 1928 → 22 → 16 → 14 | operacional | 2 | gdelt: ERRO: GDELT em pausa por limite de taxa (retoma em 391 s); news_sitemap: 1928 |

Resumo: recente_7d: bloqueada 4, operacional 33, sem método 2, temporária 1 · historico_3d: bloqueada 4, operacional 20, sem cobertura 9, sem método 2, sem notícias 4, temporária 1

## Localização do acontecimento

- **BR:recente_7d**: {'country': 623, 'nd': 233, 'intl': 36} · base: {'seção do site': 326, 'URL': 9, '—': 233, 'título': 324}
- **US:recente_7d**: {'country': 137, 'nd': 97, 'intl': 19} · base: {'título': 143, '—': 97, 'URL': 6, 'seção do site': 7}
- **AO:recente_7d**: {'country': 92, 'nd': 19, 'intl': 5} · base: {'seção do site': 16, 'título': 81, '—': 19}
- **ES:recente_7d**: {'country': 154, 'nd': 79, 'intl': 12} · base: {'título': 86, 'seção do site': 75, '—': 79, 'URL': 5}
- **ALL:recente_7d**: {'country': 1004, 'nd': 429, 'intl': 72} · base: {'seção do site': 423, 'URL': 20, '—': 429, 'título': 633}

Exemplos (pesquisa com os 4 países):

- Agenda de empresas: Cemig atualiza plano de investimentos; ISA Energia realiza evento com  (Valor Econômico) → country BR [seção do site]
- Empresas de sondas de perfuração Constellation e Foresea anunciam fusão (Valor Econômico) → country BR [URL]
- De olho em novos negócios, BTG Pactual intensifica aproximação com startups e fundos (Exame) → country BR [seção do site]
- Fusão entre médias cria negócio para disputar liderança no segmento de frete fracionado (Valor Econômico) → country BR [seção do site]
- Startup que nasceu numa garagem vira unicórnio com aporte de R$ 709 milhões liderado pela  (Exame) → country BR [seção do site]
- AstraZeneca negocia compra de empresa de biotecnologia por US$ 10 bilhões (Exame) → country BR [seção do site]
- As maiores empresas da Espanha em 2026: quais são, quanto faturam e quem os dirige (El Mundo) → country ES [título]
- Emissoras francesas TF1 e M6 retomam plano de fusão em negócio de US$ 2,1 bi (Valor Econômico) → country BR [seção do site]

## Deduplicação semântica entre veículos

**BR:recente_7d** — acontecimentos mantidos com mais de um veículo (perspectivas): 10; pares quase idênticos entre veículos que escaparam: 0
  - Poder360: CEO da Anthropic é eleito Pessoa do Ano de 2026 pela “Time” ‖ Valor Econômico: Dario Amodei, CEO da Anthropic, é eleito a pessoa do ano de 2026 pela revista Time ‖ Poder360: Fed sinaliza avanço de 0,50 p.p. nos juros dos EUA em 2027 ‖ Exame: Fed vira a chave e passa a sinalizar duas altas de juros nos EUA em 2027 ‖ CNN Brasil: PEC do ajuste: Câmara retira teto de doação de empresas para campanhas | BASTIDORES CNN ‖ Poder360: Congresso promulga emenda do governo Lula com limite de gastos ‖ Estadão: Congresso deve desidratar pacote de ajuste fiscal do governo Lula com corte menor em emend ‖ Exame: Lula diz que enviará projeto contra supersalários ao Congresso na segunda-feira ‖ Poder360: Senado aprova regulação do streaming; entenda ‖ Poder360: Na diplomação, Lula afirma que fará uma reforma política “profunda” ‖ Poder360: Lula diz que enviará na 2ª ao Congresso projeto sobre supersalários ‖ G1: Senado aprova regulação do streaming com cota de conteúdo nacional e contribuição de até 3 ‖ Poder360: EUA: Republicanos vencem na Louisiana, mas não terão maioria na Câmara ‖ Poder360: Câmara retira trava e libera doações de empresas a campanhas eleitorais ‖ CNN Brasil: Comissão do Senado aprova alíquota de 10,5% para CBS em 2027 | BASTIDORES CNN ‖ G1: Lula fala em 'reforma política' e 'reforma do Judiciário' e diz que enviará projeto contra ‖ Valor Econômico: Lula defende reformas políticas e fala em fim de ciclo ao ser diplomado no TSE ‖ G1: Republicanos vencem na Louisiana e definem Câmara dos EUA ‖ Poder360: Aval a embaixador dos EUA pode depender de reunião Lula-Trump no G20 ‖ Valor Econômico: Trump pressiona Zelensky e o incentiva a ir a Moscou para negociar com Putin ‖ Poder360: Senado aprova CBS em 10,5% para 2027, abaixo do cálculo do TCU ‖ G1: Lula e Trump: as arestas entre os presidentes que irão se encontrar no G20 ‖ Poder360: Trump eleva a voz com Zelensky e pede negociação em Moscou, diz jornal
  - Valor Econômico: Ministério do Trabalho regulamenta escala 5X2 e pagamento por hora, dia ou tarefa ‖ Exame: Escala 5x2: Ministério regulamenta compensação de jornada e pagamento por hora, dia ou tar ‖ Valor Econômico: Economia cresce 0,1% em outubro ante setembro, mostra Monitor do PIB-FGV ‖ Poder360: Prévia do PIB cresce 0,1% em outubro de 2026, diz BC ‖ G1: IPCA: inflação acelera a 0,36% em novembro, pressionada pela alta dos alimentos ‖ Poder360: Dólar cai a R$ 5,686 e Bolsa sobe 0,23% em dia de Super 4ª ‖ Poder360: Fed eleva juros dos EUA para intervalo de 4,00% a 4,25% ao ano ‖ Exame: Fed eleva juros nos EUA pela segunda vez no ano, na última reunião de 2026 ‖ Valor Econômico: Inflação: IPC-S sobe 0,66% na primeira quadrissemana de dezembro ‖ Estadão: Fed contraria pressão de Trump por juros menores e Treasuries reagem com volatilidade ‖ Valor Econômico: Exportações brasileiras aos EUA sobem, mas vendas de itens sujeitos às sobretaxas mais ele ‖ Estadão: O desafio ignorado da reforma tributária ‖ Valor Econômico: Bolsa cai e dólar vai a R$ 5,78 com pacote e exterior ‖ CNN Brasil: Fed pode precisar ser mais agressivo se inflação piorar, diz Goolsbee ‖ Valor Econômico: Fed eleva juros para 4% a 4,25% e indica mais duas altas em 2027 ‖ Exame: Exportações do Brasil aos EUA sobem 3,8% no ano, mas produtos com maiores sobretaxas caem  ‖ Valor Econômico: Fed escancara a ineficácia da pressão de Trump por juros mais baixos ‖ Valor Econômico: O que ainda falta ser definido na reforma tributária. Entenda ‖ Valor Econômico: Goolsbee vê risco de que Fed esteja ficando para trás no controle da inflação ‖ Poder360: Presidente da Fiemg alerta para risco de recessão em 2027 ‖ Poder360: Inflação anual da França cai para 2,8% em novembro ‖ Exame: IPCA acelera para 0,36% em novembro, pressionado pela alta dos alimentos ‖ Valor Econômico: Inflação anual na França desacelera para 2,8% em novembro ‖ Poder360: Inflação anual da Alemanha cai para 2,6% em novembro ‖ Valor Econômico: Inflação anual da Alemanha desacelera para 2,6% em novembro ‖ Valor Econômico: IPCA acelera para 0,36% em novembro e acumula alta de 4,82% em 12 meses ‖ Valor Econômico: Fiemg vê risco de recessão técnica no país ainda em 2026 ‖ Valor Econômico: Senado dos EUA aprova projeto de lei para evitar paralisação do governo e o encaminha a Tr ‖ Valor Econômico: Câmara aprova PL fiscal e rejeita mudanças do Senado sobre bancos e big techs ‖ Estadão: Senado aprova projeto que taxa big techs, bancos e títulos hoje isentos; texto volta à Câm ‖ Estadão: Senado dos EUA aprova projeto para evitar paralisação do governo federal ‖ Valor Econômico: Pacote fiscal do governo deve sofrer resistência do agro no Congresso ‖ G1: Câmara aprova projeto que taxa big techs e aumenta imposto sobre bancos: como votaram os d ‖ Poder360: Senado aprova projeto que especifica punição para falsificação de bebidas ‖ CNN Brasil: Congresso promulga PEC do ajuste fiscal nesta sexta-feira (11) | CNN 360° ‖ Valor Econômico: Entidades do setor de bebidas apoiam aprovação no Senado de projeto que endurece punições  ‖ Valor Econômico: Congresso Nacional promulga emenda constitucional do ajuste fiscal; veja o saldo das negoc ‖ G1: Senado dos EUA rejeita pacote que evitaria paralisação do governo ‖ G1: Desidratada em relação ao texto original, PEC do ajuste fiscal é promulgada pelo Congresso ‖ Valor Econômico: Trump sanciona projeto para evitar a paralisação do governo dos EUA ‖ CNN Brasil: Trump sanciona projeto de financiamento para evitar "shutdown" do governo ‖ Exame: Lula embarca para o G20 e busca diálogo com Trump, Xi Jinping e Putin ‖ G1: Congresso enfraquece ajuste fiscal e aumenta desafio de Trabuco na Fazenda ‖ Valor Econômico: Governo prorroga desoneração da gasolina e do etanol até 31 de dezembro de 2026 ‖ Valor Econômico: Lula e Alckmin são diplomados pelo TSE; presidente prega reforma política e revisão de sup ‖ G1: Após reeleição, Lula e Geraldo Alckmin são diplomados pelo TSE; presidente defende reforma ‖ Poder360: Governo federal prorroga desoneração de gasolina e etanol para o fim do ano ‖ Poder360: Trump sanciona projeto de financiamento e evita paralisação nos EUA ‖ Valor Econômico: Lula e Trump vão ao G20 sem perspectiva de diálogo bilateral
**BR:historico_3d** — acontecimentos mantidos com mais de um veículo (perspectivas): 7; pares quase idênticos entre veículos que escaparam: 0
  - G1: Mercado eleva estimativa de inflação para 2027 e passa a prever corte de juros só em março ‖ Poder360: Mercado eleva projeção de inflação de 2027 para 4,90%
  - Estadão: Discurso de Lula deixa dúvidas sobre ajuste fiscal; veja como o mercado financeiro pode re ‖ Exame: O que o mercado financeiro achou do discurso de Lula sobre dívida pública e juros
**US:recente_7d** — acontecimentos mantidos com mais de um veículo (perspectivas): 5; pares quase idênticos entre veículos que escaparam: 0
  - Bloomberg: Key Takeaways de Fed decisão de aumentar as taxas de juros ‖ The New York Times: Retiradas da reunião do Fed e decisão de aumentar as taxas. ‖ CNN: Trump aumenta a pressão para reduzir a taxa de e-mail para oficiais federais ‖ The Wall Street Journal: Deficiência comercial dos EUA em outubro ‖ Bloomberg: Déficit comercial dos EUA Alarga-se com o aumento da importação de tecnologia ‖ Bloomberg: Trump exige redução de taxa em apelação por e-mail para governadores federais
  - The Wall Street Journal: O Fed aumentou as taxas de juros em um quarto de ponto, ignorando um apelo de Trump para r ‖ The New York Times: O Fed aumenta as taxas enquanto os oficiais sinalizam mais aumentos à frente
**AO:recente_7d** — acontecimentos mantidos com mais de um veículo (perspectivas): 4; pares quase idênticos entre veículos que escaparam: 0
  - Correio da Kianda: Inflação volta a desacelerar e fica abaixo dos 9% em Angola ‖ Mercado: Inflação em Angola recua para 8,05% em Novembro e atinge nível mais baixo em 28 meses
  - O País: IX Congresso do MPLA reserva segundo dia à eleição dos órgãos e escolha do cabeça de lista ‖ Novo Jornal: MPLA/Congresso: Cabeça de lista do MPLA às eleições será escolhido na quinta-feira ‖ O País: MPLA define hoje candidato à liderança para corrida eleitoral de 2027 ‖ Correio da Kianda: MPLA prepara hoje decisão sobre candidato de 2027
**AO:historico_3d** — acontecimentos mantidos com mais de um veículo (perspectivas): 2; pares quase idênticos entre veículos que escaparam: 0
  - Hold On Angola: Angola prevê gastar 16,21 biliões de kwanzas com a dívida pública em 2027 ‖ Correio da Kianda: Executivo prevê gastar 16,21 biliões de kwanzas com serviço da dívida em 2027
  - Correio da Kianda: Angola leva experiência constitucional ao congresso internacional de Justiça no Brasil ‖ O País: Laurinda Prazeres leva experiência da Justiça constitucional angolana a congresso internac
**ES:recente_7d** — acontecimentos mantidos com mais de um veículo (perspectivas): 8; pares quase idênticos entre veículos que escaparam: 0
  - El Mundo: As maiores empresas da Espanha em 2026: quais são, quanto faturam e quem os dirige ‖ Cinco Días: Espanha, perante a disciplina pendente das empresas com propósito
  - Expansión: A sustentabilidade se aproxima mais da estratégia de negócio ‖ Corresponsables: O sector empresarial acelera a sua transição para modelos sustentáveis
**ALL:recente_7d** — acontecimentos mantidos com mais de um veículo (perspectivas): 24; pares quase idênticos entre veículos que escaparam: 0
  - El Mundo: As maiores empresas da Espanha em 2026: quais são, quanto faturam e quem os dirige ‖ Cinco Días: Espanha, perante a disciplina pendente das empresas com propósito
  - elEconomista: A inteligência artificial revoluciona as carreiras laborais e obriga a reinventar o modelo ‖ Exame: A inteligência artificial começa a redesenhar cargos e profissões dentro das empresas ‖ elEconomista: A inflação dos EUA manteve-se em 3,7% em novembro graças ao colapso da gasolina, mas o IPC ‖ ABC: O Governo aprovará amanhã o aumento das pensões para 2027, coincidindo com o dado definiti ‖ elEconomista: O governo aumentará as pensões máximas acima do IPC a partir de janeiro de 2027 ‖ RTVE: O Governo em funções prevê a aprovação desta terça-feira do aumento das pensões de 3,5% pa ‖ Valor Econômico: Inflação nos EUA se mantém em 3,7% em novembro com alta generalizada de preços ‖ elEconomista: O país da inflação inexistente está sendo atingido por uma "todoflação" que quebra todos o ‖ Valor Econômico: Japão agora luta contra uma ‘inflação onipresente’

## Amostras

### BR — 7 dias

- **corporativo**: Agenda de empresas: Cemig atualiza plano de investimentos; ISA Energia realiza evento com investidores (Valor Econômico, 2026-12-14) · Empresas de sondas de perfuração Constellation e Foresea anunciam fusão (Valor Econômico, 2026-12-10) · De olho em novos negócios, BTG Pactual intensifica aproximação com startups e fundos (Exame, 2026-12-09)
- **rh**: Insatisfação leva mais da metade dos profissionais de RH a considerarem mudança de área (Valor Econômico, 2026-12-12) · A IA pode salvar a avaliação de desempenho? (Você RH, 2026-12-13) · As competências profissionais que devem impulsionar os salários em 2027 (Valor Econômico, 2026-12-09)
- **economia**: Economia cresce 0,1% em outubro ante setembro, mostra Monitor do PIB-FGV (Valor Econômico, 2026-12-14) · Analistas elevam projeção de inflação em 2026; estimativa de crescimento do PIB se mantém (G1, 2026-12-14) · IBC-Br: prévia do PIB do Banco Central sobe 0,12% em outubro (Estadão, 2026-12-11)
- **positivas**: Vacina contra bronquiolite chega a 2 milhões de gestantes no SUS: ‘É um grande marco’, diz Pfizer (Exame, 2026-12-08) · Naufrágio no RS: sobreviventes foram resgatados após mais de 24h à deriva (CNN Brasil, 2026-12-11) · Retorno de doação empresarial é retrocesso, avaliam especialistas (Valor Econômico, 2026-12-11)
- **politica**: Firjan critica pacote de ajuste fiscal do governo aprovado pelo Congresso (Valor Econômico, 2026-12-11) · Congresso promulga emenda do governo Lula com limite de gastos (Poder360, 2026-12-11) · Senado dos EUA aprova projeto de lei para evitar paralisação do governo e o encaminha a Trump (Valor Econômico, 2026-12-12)

### US — 7 dias

- **corporativo**: Costco maior lucro impulsionado pelo crescimento das vendas EUA (The Wall Street Journal, 2026-12-10) · Como os CEOs podem dizer que estão perdendo a confiança do Conselho (Harvard Business Review, 2026-12-14) · Wall Street Eyes OpenAI IPO depois de EUA Listagens atingirem o recorde de $258 bilhões (Bloomberg, 2026-12-14)
- **rh**: Planejamento da força de trabalho, sucessão de prioridades de gerenciamento de talentos (SHRM, 2026-12-08) · Construir o seu próprio talento para a força de trabalho hoje (SHRM, 2026-12-11) · Análise de talentos e lacunas de habilidades: um ponto de partida prático (SHRM, 2026-12-09)
- **economia**: A Reserva Federal sinalizou na quarta-feira que vai precisar aumentar as taxas de juros mais do que esperava para esfriar uma economia em expansão enquanto aposta que pode evitar causar muita dor no mercado de trabalho (The Wall Street Journal, 2026-12-09) · Trump pode influenciar a reserva federal e as taxas de juros? (Bloomberg, 2026-12-09) · Fed, BCE, BoE considere a taxa de subidas para contra inflação, fornecimento de choques (Bloomberg, 2026-12-10)
- **positivas**: Rangers resgatam bezerros elefantes de Crevice Elefante, reunindo-os com mamãe (Good News Network, 2026-12-10) · Resgates passam 3 horas tirando Bison Herd da lama afundando: 'O bem-estar dos animais é sempre prioridade' (Good News Network, 2026-12-11) · 4 erros para evitar ao lançar um produto inovador (Harvard Business Review, 2026-12-10)
- **politica**: Supremo Tribunal para decidir se os principais promotores de Trump podem servir sem confirmação do Senado (CNN, 2026-12-11) · Dois republicanos derrotam desafiantes democráticos nas eleições de Louisiana (The New York Times, 2026-12-13) · Senado aprova projeto de lei de financiamento, evitando desligamento do governo com horas de sobra (CNBC, 2026-12-11)

Tradução (original → pt-BR):

- Costco Higher Profit Driven by U.S. Sales Growth → Costco maior lucro impulsionado pelo crescimento das vendas EUA
- How CEOs Can Tell They’re Losing the Board’s Confidence → Como os CEOs podem dizer que estão perdendo a confiança do Conselho
- Wall Street Eyes OpenAI IPO After US Listings Hit $258 Billion Record → Wall Street Eyes OpenAI IPO depois de EUA Listagens atingirem o recorde de $258 bilhões
- Carlsberg’s India Business Seeks $2.65 Billion Valuation in IPO → O negócio da Índia de Carlsberg busca uma avaliação de US$ 2,65 bilhões em IPO

### AO — 7 dias

- **corporativo**: Sustentabilidade entra nas contas das grandes empresas e ganha peso nas decisões de financiamento (Expansão, 2026-12-10) · Multas às empresas pela falta de tacógrafo podem chegar aos 15 milhões de kwanzas (Expansão, 2026-12-14) · IRPC de "olho" nos negócios digitais e prevê período de adaptação até 2 anos (Expansão, 2026-12-11)
- **rh**: Carisma sem liderança vale zero (O País, 2026-12-14) · No mercado de trabalho, não basta ter valor. É preciso ter utilidade! (Correio da Kianda, 2026-12-13) · Ferrovia do Huambo paralisa trabalhos por atraso salarial (O País, 2026-12-10)
- **economia**: Fed ignora pressão de Trump e volta a subir os juros (Mercado, 2026-12-10) · FMI avisa que adiar reformas vai custar mais dívida e menos reservas (Expansão, 2026-12-14) · BNA prevê inflação de 7% no final de 2026 (Mercado, 2026-12-08)
- **positivas**: Pelo menos 15 bancos angolanos aderem a compromisso de financiamento sustentável (Mercado, 2026-12-14) · Ministra da Saúde inaugura novos serviços de Trauma e Neurocirurgia do Hospital do Prenda (O País, 2026-12-08)
- **politica**: MPLA/Congresso: Eleição do vice-presidente, secretário-geral e cabeça de lista do partido para as eleições de 2027 dominam o segundo dia (Novo Jornal, 2026-12-10) · IX Congresso do MPLA reserva segundo dia à eleição dos órgãos e escolha do cabeça de lista (O País, 2026-12-10) · MPLA/Congresso: João Lourenço foi reeleito com 98,5% dos votos (Novo Jornal, 2026-12-09)

### ES — 7 dias

- **corporativo**: As maiores empresas da Espanha em 2026: quais são, quanto faturam e quem os dirige (El Mundo, 2026-12-13) · Santander acelera em seguros de saúde para as empresas (Expansión, 2026-12-13) · A inteligência artificial revoluciona as carreiras laborais e obriga a reinventar o modelo de liderança empresarial (elEconomista, 2026-12-10)
- **rh**: O choque de Vox e CEOE ressuscita o debate sobre as vagas de emprego: faltam trabalhadores ou melhores salários? (El País, 2026-12-12) · Absentismo em PME, o verdadeiro desafio das assinaturas de menor tamanho (elEconomista, 2026-12-14) · 21,6% de trabalhadores da indústria de Castela-La Mancha pede formação e 3% medidas de conciliação (ABC, 2026-12-14)
- **economia**: Andaluzia bate recorde na Ásia: as exportações crescem 19% até rozar os 3.450 milhões e se afiança como segunda potência exportadora (elEconomista, 2026-12-09) · O horizonte tributário do novo governo (Expansión, 2026-12-14) · O aumento da pressão fiscal em Espanha triplica o da OCDE e atinge o recorde de 37,6% do PIB (elEconomista, 2026-12-10)
- **positivas**: A reflorestação de Arucas soma 300 exemplares autóctonos para conservar a biodiversidade canaria (Corresponsables, 2026-12-14) · Rescatam 68 cães em condições insalubres em Tarragona e ativam a ajuda social para seu proprietário vulnerável (ABC, 2026-12-13) · Rescatados 68 cães em Amposta (Tarragona) onde seu proprietário encontrava-se numa situação de extrema vulnerabilidade (El Mundo, 2026-12-13)
- **politica**: Alarme no PSOE pelo espejismo do voto útil: uma sangria de 800.000 eleitores (ABC, 2026-12-13) · O Tribunal Europeu dos Direitos do Homem apoia que o Supremo exija interesse em casacional para rever sanções fiscais (elEconomista, 2026-12-10) · O PSOE balear muda para sua candidata às autonômicas a cinco meses das eleições (La Vanguardia, 2026-12-11)

Tradução (original → pt-BR):

- Las mayores empresas de España en 2026: cuáles son, cuánto facturan y quién las dirige → As maiores empresas da Espanha em 2026: quais são, quanto faturam e quem os dirige
- Santander acelera en seguros de salud para las empresas → Santander acelera em seguros de saúde para as empresas
- La inteligencia artificial revoluciona las carreras laborales y obliga a reinventar el modelo de liderazgo empresarial → A inteligência artificial revoluciona as carreiras laborais e obriga a reinventar o modelo de liderança empresarial
- El 78% de las empresas de gran consumo intensificará sus promociones en 2027 → 78% das empresas de grande consumo intensificará suas promoções em 2027

## Histórico: alternativas externas avaliadas (nenhuma contratada)

| Opção | O que acrescentaria | Limitações | Custo |
|---|---|---|---|
| NYT Archive API (developer.nytimes.com) | Todos os títulos/URLs/datas do NYT por mês, desde 1851 | Exige chave (cadastro); termos de uso não comercial; só NYT | Gratuita |
| GDELT GKG / Web NGrams (arquivos em lote) | Histórico mundial de ~2015 em diante, sem o limite de taxa da API DOC | GKG não traz título (só URL e entidades), arquivos de 15 min somam GBs/dia; NGrams traz trechos, não títulos | Gratuito (custo é armazenamento/CPU local) |
| GDELT no Google BigQuery | Consultas SQL sobre o histórico GDELT | Exige conta Google Cloud; mesmas lacunas de título | Cota gratuita mensal de consultas; acima dela, pago |
| Common Crawl CC-NEWS | Páginas de notícias rastreadas desde 2016, com HTML (título e data extraíveis) | Arquivos WARC de ~1 GB, cobertura irregular por veículo; processamento pesado | Gratuito |
| APIs comerciais de notícias (ex.: NewsAPI.ai/Event Registry, NewsAPI.org, Mediastack) | Busca histórica multi-veículo pronta, com filtros de data/fonte | Planos gratuitos com histórico curto (dias/semanas) e uso não comercial; histórico longo só pago | Pagas (planos mensais; preços a confirmar com cada fornecedor) |

Testados e não adotados: Wayback CDX (503/tempo esgotado, sem títulos) e sitemaps mensais do NYT (sem título; páginas
403 a robôs). Recomendação técnica sem custo: manter a **coleta incremental** (`collect.ps1` agendado), que constrói
o histórico próprio a partir de hoje para todas as fontes, inclusive as espanholas.

