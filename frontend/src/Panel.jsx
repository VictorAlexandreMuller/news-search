/* Tela inicial, logo abaixo do título: três colunas alinhadas (horários | tempo, mais largo e com paisagem | câmbio);
   abaixo delas, agenda e Google Doodles ao lado da Pauta da busca. Na tela de resultados, tudo vira uma linha. */
import { Agenda, AlmanacTicker, Doodles, Weather } from "./Almanac.jsx";
import { ClockTicker, Clocks } from "./Clocks.jsx";
import { Currencies, FxTicker } from "./Currencies.jsx";

function Column({ kicker, title, children, className = "" }) {
  return (
    <section aria-label={title} className={"flex min-w-0 flex-col " + className}>
      <div className="mb-2.5 flex items-baseline gap-2.5 border-t-[3px] border-ink pt-1.5">
        <span className="text-[9.5px] font-semibold uppercase tracking-[0.24em] text-gold">{kicker}</span>
        <h2 className="font-display text-[1.3rem] font-bold italic leading-tight">{title}</h2>
      </div>
      {children}
    </section>
  );
}

/** Horários (esquerda) · Tempo (centro, maior) · Câmbio (direita). Entre 768 e 1279 px o tempo ocupa a linha de cima. */
export function PanelTop() {
  return (
    <div className="grid grid-cols-1 gap-x-6 gap-y-8 md:grid-cols-2 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.42fr)_minmax(0,1fr)]" aria-label="Painel do dia">
      <Column kicker="Agora" title="Horários internacionais">
        <Clocks />
      </Column>
      <Column kicker="Clima" title="Previsão do tempo" className="order-first md:col-span-2 xl:order-none xl:col-span-1">
        <Weather />
      </Column>
      <Column kicker="Mercado" title="Cotações monetárias">
        <Currencies />
      </Column>
    </div>
  );
}

function PanelSection({ rubric, title, desc, children }) {
  return (
    <section aria-label={title} className="grid min-w-0 grid-cols-[1.6rem_minmax(0,1fr)] gap-x-3 sm:grid-cols-[2rem_minmax(0,1fr)] sm:gap-x-4">
      <div className="flex flex-col items-center border-t-[3px] border-ink pt-2" aria-hidden="true">
        <span className="h-2 w-2 bg-gold" />
        <span className="mt-3 rotate-180 text-[9px] font-semibold uppercase tracking-[0.32em] text-ink/40 [writing-mode:vertical-rl]">
          {rubric}
        </span>
      </div>
      <div className="min-w-0 border-t border-ink pt-1.5">
        <div className="mb-3 flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <h2 className="font-display text-[1.45rem] font-bold italic leading-tight">{title}</h2>
          {desc && <p className="text-[11.5px] leading-snug text-ink/50">{desc}</p>}
        </div>
        {children}
      </div>
    </section>
  );
}

/** Agenda e Doodles, lado a lado a partir de 1280 px (larguras diferentes). */
export function PanelExtras() {
  return (
    <div className="grid grid-cols-1 gap-x-10 gap-y-10 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
      <PanelSection rubric="Calendário" title="Agenda da semana" desc="O que o mundo e os países cobertos celebram ou param">
        <Agenda />
      </PanelSection>
      <PanelSection rubric="Cultura" title="Google Doodles" desc="O que o Google comemorou na página de busca">
        <Doodles />
      </PanelSection>
    </div>
  );
}

/** Tela de resultados: o painel inteiro reduzido a uma linha (fusos, câmbio, tempo, data do dia e Doodle). */
export function PanelStrip() {
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-1.5 border-b border-ink/15 py-2 text-[11px] text-ink/75" aria-label="Resumo do painel do dia">
      <ClockTicker />
      <FxTicker />
      <AlmanacTicker />
    </div>
  );
}
