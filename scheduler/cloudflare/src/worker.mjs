const WORKFLOW = "https://api.github.com/repos/emanuelzw/radar-pc-2027/actions/workflows/radar.yml";
// A margem de um minuto evita perder o próximo tick de dez minutos por atraso.
const STALE_MS = 9 * 60 * 1000;

// Apenas mensagens criadas aqui podem ser exibidas em logs; nunca o erro bruto de fetch.
class SchedulerError extends Error {}
async function githubRequest(fetcher, url, options, stage) {
  let response;
  try {
    response = await fetcher(url, options);
  } catch (error) {
    // Classificação por categorias fixas; nunca registrar a mensagem original.
    const message = typeof error?.message === "string" ? error.message : "";
    const reason = /illegal invocation|incorrect this|incompatible receiver/i.test(message) ? "invocação inválida" :
      /header|invalid character|invalid value|ByteString/i.test(message) ? "cabeçalho inválido" :
      /redirect/i.test(message) ? "redirecionamento recusado" :
      error?.name === "TimeoutError" || error?.name === "AbortError" || /timeout|timed out/i.test(message) ? "timeout" :
      /dns|resolve/i.test(message) ? "DNS" : /tls|ssl|certificate/i.test(message) ? "TLS" : "rede/erro de transporte";
    throw new SchedulerError("GitHub: " + reason + " em " + stage);
  }
  if (!response.ok) {
    const status = Number.isInteger(response.status) ? response.status : "desconhecido";
    throw new SchedulerError("GitHub: " + stage + " recusado (HTTP " + status + ")");
  }
  return response;
}

function headers(env) {
  const token = (env.GITHUB_RADAR_TOKEN || "").trim();
  if (!token) throw new SchedulerError("Falta o segredo GITHUB_RADAR_TOKEN");
  if (/[^\x21-\x7e]/.test(token)) throw new SchedulerError("Formato inválido do segredo GITHUB_RADAR_TOKEN");
  return {
    Authorization: "Bearer " + token,
    Accept: "application/vnd.github+json",
    "Content-Type": "application/json",
    "User-Agent": "radar-pc-scheduler",
    "X-GitHub-Api-Version": "2022-11-28",
  };
}

// Watchdog: do not dispatch if production is already queued/running or succeeded recently.
// GET is read-only; never automatically retry an ambiguous POST dispatch.
export async function dispatch(env, fetcher = (url, options) => globalThis.fetch(url, options), now = Date.now()) {
  const live = env.SEND_LIVE === "true";
  const requestHeaders = headers(env);
  const title = live ? "Radar PC - produção" : "Radar PC - teste offline";
  const listing = await githubRequest(fetcher, WORKFLOW + "/runs?branch=main&per_page=20", {
    headers: requestHeaders, redirect: "error", signal: AbortSignal.timeout(10000),
  }, "GET runs");
  let data;
  try { data = await listing.json(); } catch {
    throw new SchedulerError("Resposta GitHub inválida (GET runs)");
  }
  if (!Array.isArray(data?.workflow_runs)) throw new SchedulerError("Resposta GitHub inválida (GET runs)");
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
  const response = await githubRequest(fetcher, WORKFLOW + "/dispatches", {
    method: "POST",
    redirect: "error",
    headers: requestHeaders,
    signal: AbortSignal.timeout(10000),
    body: JSON.stringify({ref: "main", inputs: {send_live: live}}),
  }, "POST dispatches");
  console.log("GitHub aceitou disparo", response.status, "envio real:", live);
  return "dispatched";
}

export default {
  async scheduled(_controller, env) {
    try {
      await dispatch(env);
    } catch (error) {
      // Não registrar headers, corpo da resposta nem mensagens de erros externos.
      throw new Error(error instanceof SchedulerError ? error.message : "Falha inesperada no agendador Radar PC");
    }
  },
};
