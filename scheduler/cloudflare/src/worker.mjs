const WORKFLOW = "https://api.github.com/repos/emanuelzw/radar-pc-2027/actions/workflows/radar.yml";
// A margem abaixo de cinco minutos evita perder o próximo tick por alguns segundos de atraso.
const STALE_MS = 4 * 60 * 1000;

function headers(env) {
  if (!env.GITHUB_RADAR_TOKEN) throw new Error("Falta o segredo GITHUB_RADAR_TOKEN");
  return {
    Authorization: "Bearer " + env.GITHUB_RADAR_TOKEN,
    Accept: "application/vnd.github+json",
    "Content-Type": "application/json",
    "User-Agent": "radar-pc-scheduler",
    "X-GitHub-Api-Version": "2022-11-28",
  };
}

// Watchdog: do not dispatch if production is already queued/running or succeeded recently.
// GET is read-only; never automatically retry an ambiguous POST dispatch.
export async function dispatch(env, fetcher = fetch, now = Date.now()) {
  const live = env.SEND_LIVE === "true";
  const requestHeaders = headers(env);
  const title = live ? "Radar PC - produção" : "Radar PC - teste offline";
  const listing = await fetcher(WORKFLOW + "/runs?branch=main&per_page=20", {
    headers: requestHeaders, redirect: "error", signal: AbortSignal.timeout(10000),
  });
  if (!listing.ok) throw new Error("Falha ao consultar GitHub (HTTP " + listing.status + ")");
  const data = await listing.json();
  if (!Array.isArray(data.workflow_runs)) throw new Error("Resposta GitHub inválida");
  for (const run of data.workflow_runs) {
    if (run.display_title !== title && !(live && run.event === "schedule")) continue;
    if (run.status !== "completed") {
      console.log("Radar já está pendente ou em execução");
      return "busy";
    }
    const started = Date.parse(run.run_started_at || run.created_at);
    if (run.conclusion === "success" && Number.isFinite(started) && now - started < STALE_MS) {
      console.log("Radar executou recentemente");
      return "recent";
    }
  }
  const response = await fetcher(WORKFLOW + "/dispatches", {
    method: "POST",
    redirect: "error",
    headers: requestHeaders,
    signal: AbortSignal.timeout(10000),
    body: JSON.stringify({ref: "main", inputs: {send_live: live}}),
  });
  if (!response.ok) throw new Error("GitHub recusou o disparo (HTTP " + response.status + ")");
  console.log("GitHub aceitou disparo", response.status, "envio real:", live);
  return "dispatched";
}

export default {
  async scheduled(_controller, env) {
    try {
      await dispatch(env);
    } catch {
      // Never expose request headers or URLs containing credentials in logs.
      throw new Error("Falha no agendador Radar PC; verifique permissões e disponibilidade do GitHub");
    }
  },
};
