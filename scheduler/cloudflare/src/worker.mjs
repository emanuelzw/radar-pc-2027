const ENDPOINT = "https://api.github.com/repos/emanuelzw/radar-pc-2027/actions/workflows/radar.yml/dispatches";

export async function dispatch(env, fetcher = fetch) {
  if (!env.GITHUB_RADAR_TOKEN) throw new Error("Falta o segredo GITHUB_RADAR_TOKEN");
  const response = await fetcher(ENDPOINT, {
    method: "POST",
    redirect: "error",
    headers: {
      "Authorization": "Bearer " + env.GITHUB_RADAR_TOKEN,
      "Accept": "application/vnd.github+json",
      "Content-Type": "application/json",
      "User-Agent": "radar-pc-scheduler"
    },
    body: JSON.stringify({ref: "main", inputs: {send_live: env.SEND_LIVE === "true"}})
  });
  if (!response.ok) throw new Error("GitHub recusou o disparo (HTTP " + response.status + ")");
  console.log("GitHub aceitou disparo", response.status, "envio real:", env.SEND_LIVE === "true");
}

export default {
  async scheduled(_controller, env) {
    await dispatch(env);
  }
};
