import {strict as assert} from "node:assert";
import {test} from "node:test";
import {dispatch} from "./src/worker.mjs";

test("por padrão dispara o teste offline da main; não envia no Telegram", async () => {
  await dispatch({GITHUB_RADAR_TOKEN: "mock"}, async (url, init) => {
    assert.match(url, /^https:\/\/api\.github\.com\/repos\/emanuelzw\/radar-pc-2027\/actions\/workflows\/radar\.yml\/dispatches$/);
    assert.equal(init.method, "POST");
    assert.deepEqual(JSON.parse(init.body), {ref: "main", inputs: {send_live: false}});
    return new Response(null, {status: 204});
  });
});

test("o envio real exige habilitação explícita", async () => {
  await dispatch({GITHUB_RADAR_TOKEN: "mock", SEND_LIVE: "true"}, async (_url, init) => {
    assert.equal(JSON.parse(init.body).inputs.send_live, true);
    return new Response(null, {status: 204});
  });
});

test("falha do GitHub é registrada sem mostrar credencial", async () => {
  await assert.rejects(dispatch({GITHUB_RADAR_TOKEN: "mock"}, async () => new Response(null, {status: 403})),
    /GitHub recusou o disparo \(HTTP 403\)/);
});
