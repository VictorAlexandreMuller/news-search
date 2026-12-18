// Filtros dinâmicos pós-pesquisa: funções puras sobre as linhas já recebidas (nenhuma requisição externa,
// nenhum reprocessamento). União entre opções do mesmo filtro, interseção entre filtros diferentes.
// Seleção de cada filtro: null = sem restrição; "ALL" = todos marcados (inclui opções que chegarem depois);
// Set = opções marcadas.

export const SPECIAL = { INTL: "Internacional", ND: "Não identificado" };
// origin = país de origem do veículo (cadastro da fonte, sempre um); event = país(es) do acontecimento (metadado)
// access = indicador de acesso da matéria (gratuita | cadastro | limitado | assinatura | indeterminado)
export const DIMS = ["origin", "event", "source", "category", "access"];
export const ACCESS_ORDER = ["gratuita", "cadastro", "limitado", "assinatura", "indeterminado"];

export function eventKeys(row) {
  if (row.event_label === "intl") return ["INTL"];
  if (row.event_label === "nd" || !row.event_countries?.length) return ["ND"];
  return row.event_countries;
}

function keysOf(row, dim) {
  if (dim === "origin") return [row.source_country];
  if (dim === "event") return eventKeys(row);
  if (dim === "source") return [row.source_id];
  if (dim === "access") return [row.access || "indeterminado"];
  return [row.cat];
}

function pass(sel, keys) {
  if (sel === null || sel === "ALL") return true;
  return keys.some((k) => sel.has(k));
}

export function matches(row, f, skip) {
  for (const dim of DIMS) {
    if (dim !== skip && !pass(f[dim], keysOf(row, dim))) return false;
  }
  return true;
}

// Contagem por opção de uma dimensão, considerando os DEMAIS filtros (facetas dinâmicas)
export function facet(rows, f, dim) {
  const counts = new Map();
  for (const r of rows) {
    if (!matches(r, f, dim)) continue;
    for (const k of keysOf(r, dim)) counts.set(k, (counts.get(k) || 0) + 1);
  }
  return counts;
}

export function applyFilters(rows, f) {
  return rows.filter((r) => matches(r, f, null));
}

export function toggle(sel, key, options) {
  let next;
  if (sel === null) next = new Set([key]);
  else if (sel === "ALL") next = new Set(options.filter((o) => o !== key));
  else {
    next = new Set(sel);
    next.has(key) ? next.delete(key) : next.add(key);
  }
  return next.size ? next : null; // nada marcado = sem restrição
}

export function isActive(sel, key) {
  return sel === "ALL" || (sel instanceof Set && sel.has(key));
}

export function sortRows(rows, sort) {
  const out = rows.slice();
  if (sort === "date") out.sort((a, b) => (b.published || "").localeCompare(a.published || ""));
  else out.sort((a, b) => (b.rank ?? b.relevance) - (a.rank ?? a.relevance));
  return out;
}

export const EMPTY_FILTERS = { origin: null, event: null, source: null, category: null, access: null };
export const isFiltered = (f) => DIMS.some((d) => f[d] !== null);
