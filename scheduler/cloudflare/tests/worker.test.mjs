import {test} from "node:test";
import assert from "node:assert/strict";
import {dispatch} from "../src/worker.mjs";

const env = {GITHUB_RADAR_TOKEN:"fake", SEND_LIVE:"true"};
const now = Date.parse("2026-12-12T12:00:00Z");
const recent = {display_title:"Radar PC - produção", status:"completed", conclusion:"success", run_started_at:"2026-12-12T11:58:00Z"};

function mock(runs, postStatus=204) {
  const calls=[];
  const fetcher = async (url, opts) => {
    calls.push({url,opts});
    if (opts.method === "POST") return {ok:postStatus===204,status:postStatus};
    return {ok:true,json:async()=>({workflow_runs:runs})};
  };
  return {fetcher,calls};
}
test("dispara em caso de atraso/ausência",async()=>{
  const {fetcher,calls}=mock([{...recent,run_started_at:"2026-12-12T11:00:00Z"}]);
  assert.equal(await dispatch(env,fetcher,now),"dispatched");
  assert.equal(calls.length,2);
  assert.deepEqual(JSON.parse(calls[1].opts.body),{ref:"main",inputs:{send_live:true}});
  assert.equal(calls[1].opts.redirect,"manual");
  assert.match(calls[1].url,/workflows\/446319937\/dispatches$/);
});
test("não duplica execução recente ou em andamento",async()=>{
  for(const run of [recent,{...recent,status:"queued"},{...recent,status:"in_progress"}]){
    const {fetcher,calls}=mock([run]);
    assert.notEqual(await dispatch(env,fetcher,now),"dispatched");
    assert.equal(calls.length,1);
  }
});
test("execução falha ou teste offline não impede produção",async()=>{
  const {fetcher}=mock([{...recent,conclusion:"failure"},{...recent,display_title:"Radar PC - teste offline"}]);
  assert.equal(await dispatch(env,fetcher,now),"dispatched");
});
test("modo padrão não envia alertas reais",async()=>{
  const {fetcher,calls}=mock([]);
  assert.equal(await dispatch({GITHUB_RADAR_TOKEN:"fake"},fetcher,now),"dispatched");
  assert.equal(JSON.parse(calls[1].opts.body).inputs.send_live,false);
});
test("falhas HTTP não vazam token nem repetem POST",async()=>{
  const {fetcher,calls}=mock([],403);
  await assert.rejects(dispatch(env,fetcher,now),/HTTP 403/);
  assert.equal(calls.length,2);
  await assert.rejects(dispatch({},fetcher,now),/Falta o segredo/);
  await assert.rejects(dispatch(env,async()=>({ok:false,status:429}),now),/HTTP 429/);
});

test("contingência não perde o próximo tick de dez minutos",async()=>{
  const {fetcher,calls}=mock([{...recent,run_started_at:"2026-12-12T11:50:15Z"}]);
  assert.equal(await dispatch(env,fetcher,now),"dispatched");
  assert.equal(calls.length,2);
});

test("sucesso há cinco minutos evita uma rodada redundante", async () => {
  const {fetcher,calls}=mock([{...recent,run_started_at:"2026-12-12T11:55:00Z"}]);
  assert.equal(await dispatch(env,fetcher,now),"recent");
  assert.equal(calls.length,1);
});
test("erro de transporte sanitizado indica etapa sem vazar credenciais", async () => {
  await assert.rejects(dispatch(env,async()=>{throw new Error("fake secret")},now),
    error => error.message.includes("GET runs") && !error.message.includes("fake"));
  let calls=0;
  await assert.rejects(dispatch(env,async()=>{
    calls++;
    if(calls===1) return {ok:true,json:async()=>({workflow_runs:[]})};
    throw new Error("fake secret");
  },now),error=>error.message.includes("POST dispatches") && !error.message.includes("fake"));
  assert.equal(calls,2);
});

test("segredo é normalizado sem registrar conteúdo", async () => {
  const {fetcher,calls}=mock([]);
  assert.equal(await dispatch({...env,GITHUB_RADAR_TOKEN:"  fake\n"},fetcher,now),"dispatched");
  assert.equal(calls[0].opts.headers.Authorization,"Bearer fake");
  await assert.rejects(dispatch({...env,GITHUB_RADAR_TOKEN:"bad token"},fetcher,now),/Formato inválido/);
});
test("classifica falha de invocação sem imprimir a mensagem de origem", async () => {
  await assert.rejects(dispatch(env,async()=>{throw new TypeError("Illegal invocation: fake")},now),
    e=>e.message.includes("invocação inválida") && !e.message.includes("fake"));
});

test("fetch padrão preserva o receptor do runtime", async () => {
  const original=globalThis.fetch;
  try {
    const {fetcher}=mock([]);
    globalThis.fetch=function(url,options) {
      assert.equal(this,globalThis);
      return fetcher(url,options);
    };
    assert.equal(await dispatch(env,undefined,now),"dispatched");
  } finally { globalThis.fetch=original; }
});

test("GET segue uma vez apenas o endereço canônico do mesmo workflow", async () => {
  const calls=[];
  const fetcher=async (url,opts)=>{
    calls.push({url,opts});
    if(calls.length===1) return {ok:false,status:301,headers:new Headers({
      Location:"https://api.github.com/repositories/1489243957/actions/workflows/446319937/runs"
    })};
    if(calls.length===2) return {ok:true,json:async()=>({workflow_runs:[]})};
    return {ok:true,status:204};
  };
  assert.equal(await dispatch(env,fetcher,now),"dispatched");
  assert.match(calls[1].url,/1489243957.*446319937\/runs\?branch=main&per_page=20$/);
  assert.equal(calls.length,3);
});
test("não envia token a outro host, repositório ou workflow", async () => {
  for(const location of [
    "https://example.invalid/repos/emanuelzw/radar-pc-2027/actions/workflows/446319937/runs",
    "https://api.github.com/repositories/42/actions/workflows/446319937/runs",
    "https://api.github.com/repositories/1489243957/actions/workflows/42/runs",
  ]){
    let calls=0;
    await assert.rejects(dispatch(env,async()=>{
      calls++;
      return {ok:false,status:301,headers:new Headers({Location:location})};
    },now),/destino não autorizado/);
    assert.equal(calls,1);
  }
});
test("POST não segue redirect que pode mudar o método", async () => {
  let calls=0;
  await assert.rejects(dispatch(env,async()=>{
    calls++;
    if(calls===1) return {ok:true,json:async()=>({workflow_runs:[]})};
    return {ok:false,status:302,headers:new Headers({
      Location:"https://api.github.com/repositories/1489243957/actions/workflows/446319937/dispatches"
    })};
  },now),/redirecionamento POST recusado/);
  assert.equal(calls,2);
});
