# Radar PC 2027

Monitor de seis canais públicos do Telegram, incluindo Morcegão Promos. Não consulta
lojas nem confirma estoque. Não requer bibliotecas Python, APIs pagas ou banco externo.

| Produto | Limite para alerta |
| --- | --- |
| Air coolers MACH1 com TDP anunciado de 235 W ou mais | R$ 150 |
| Braço articulado para monitor | R$ 100 (destaque abaixo de R$ 80) |

## Agendamento e confiabilidade

- **Actions → Radar PC** solicita uma rodada a cada 10 minutos (minutos 02, 12, 22, 32, 42 e 52 UTC) em `main`. O
  GitHub pode atrasar ou descartar cron; o intervalo não é garantido. Mudanças
  publicadas em main no código do radar, workflow ou armazenamento também
  iniciam uma rodada real de validação.
- O Worker em `scheduler/cloudflare` é um segundo relógio independente:
  verifica a cada 10 minutos (minutos 04, 14, 24, 34, 44 e 54 UTC), e dispara somente
  se não houver rodada pendente/ativa ou sucesso recente (9 minutos).
  O GitHub continua sendo o executor. GitHub/Cloudflare indisponíveis podem
  causar atraso; o watchdog não garante entrega em tempo real.
- Canais são lidos em paralelo (até 3), com timeout, três tentativas nas
  falhas transitórias e paginação limitada (64 páginas e 150 segundos por canal,
  mais a última requisição). Um canal com falha não trava os demais.
- Cada canal tem seu próprio checkpoint, atualizado no máximo a cada 15
  minutos após leitura e envio bem-sucedidos, com sobreposição de 15 minutos.
  Falha de leitura ou envio mantém o checkpoint para nova tentativa.
  A recuperação é limitada a 24h; lacuna maior e cobertura incompleta aparecem
  como aviso no resumo e deixam a execução vermelha.
- As rodadas reais são serializadas. O resumo mostra criação, início,
  conclusão, cobertura por canal e quantidade de alertas/falhas.
- Para pausar, desabilite o workflow **Radar PC** e o cron do Worker se publicado.

### Relógio externo (plano gratuito)

O Worker `radar-pc-agendador` foi publicado pelo painel Cloudflare e teve o
cron de cinco minutos, observabilidade e modo de produção configurados em
13/12/2026; em 15/12/2026 o cron foi substituído por `4-59/10 * * * *`. A confirmação das rodadas reais deve ser feita pelos logs do
Worker e pelos eventos `workflow_dispatch` do Radar no GitHub. Não há
publicação automática via GitHub e nenhuma credencial está no repositório.
Para reproduzir a implantação:

1. Crie um token GitHub de escopo restrito ao repositório `radar-pc-2027`,
   com permissão **Actions: Read and write**, sem acesso aos demais repositórios.
2. No Cloudflare Workers, use o plano Free e o projeto
   `scheduler/cloudflare` (Wrangler). Configure o segredo
   `GITHUB_RADAR_TOKEN` por `wrangler secret put GITHUB_RADAR_TOKEN`;
   nunca coloque o token em arquivos ou logs.
3. Para testar sem mensagens reais, configure `SEND_LIVE = "false"` antes
   de publicar com `wrangler deploy`. A configuração versionada de produção
   usa `SEND_LIVE = "true"`. Verifique o resultado na aba Actions. O Worker não expõe endpoint HTTP.
4. Confira o gatilho Cron e os logs. O GitHub precisa aceitar o dispatch da
   branch main. O Worker registra a etapa (`GET runs` ou `POST dispatches`) e o status HTTP, sem registrar cabeçalhos ou corpo. HTTP 401 sugere credencial inválida/expirada; 403/404 podem indicar acesso insuficiente. Um POST ambíguo não é repetido automaticamente.
   Não é necessário ativar plano pago; o uso previsto deve ser conferido
   nas cotas gratuitas das contas.

## Produtos, preços e cupons

- Reconhece todas as linhas MACH1: Wind, Echo, Boreal, Frosty, Iced, Storm,
  Typhoon, Vortex Pro, Artic e Astro; também identifica modelos novos
  anunciados explicitamente como air cooler MACH1. A identificação não
  depende do preço; water coolers e ventoinhas avulsas ficam fora.
- Identifica o produto no título, não em recomendações no rodapé. Rejeita
  usados, kits, acessórios e suportes para outros dispositivos.
- Trabalha em centavos; interpreta preço promocional, PIX e preço riscado,
  ignora parcelas, frete, cashback e valores de desconto explicitamente
  identificados. Não aplica desconto de cupom por conta própria. Valores
  ambíguos, faixas e preços apenas antigos são descartados.
- Detecta códigos anunciados (inclusive novos códigos para uma oferta),
  instruções de ativação e alguns sinais de expiração. Cupom, preço e estoque
  **não são validados** na loja. Link de produto é preferido; links ambíguos
  são rejeitados. Links encurtados distintos podem representar o mesmo item. IDs diretos Amazon/KaBuM também evitam duplicatas quando o título ou slug varia, preservando seletores explícitos de vendedor/oferta. O resumo informa quantas duplicatas foram bloqueadas; hashes antigos não permitem recuperar vendedores anteriores.

## Armazenamento sem banco pago

Após a primeira execução real, a branch **radar-state** armazena apenas
`seen.json` versão 2, migrando automaticamente a lista/mapa de hashes de
`main`. O código em main não é alterado por rodadas de monitoramento.

- Alertas confirmados são salvos localmente após cada envio. A deduplicação
  por post/produto/preço/cupom usa até 7 dias (mesmo produto/preço/cupom em
  canais diferentes: 24h). Códigos de cupom entram apenas como hashes.
- Histórico de preços anunciados, inclusive acima dos limites, com até 30
  dias, 300 produtos e 30 pontos por produto (centavos e data). Registra
  mudanças e até um ponto diário se o preço permanecer igual. URLs
  canônicas são identificadas por hash, não armazenadas.
- Metadados de progresso por canal, até 10 mil hashes de alertas e gravação
  atômica local. A publicação só cria commit se o conteúdo mudou e recusa
  sobrescrever estado concorrente (sem force push). O histórico de commits
  Git permanece mesmo após a expiração dos registros no arquivo atual.
- Se persistir falhar, o workflow fica vermelho e preserva o artefato
  `historico-radar-para-recuperacao` por 7 dias. Antes de repetir, confira o
  artefato e recupere o estado na branch radar-state sem perder dados mais
  recentes. Encerramento forçado ou resposta ambígua da API Telegram pode
  causar reenvio; não existe garantia de entrega exatamente uma vez.

## Testes e segurança

Configure `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` nos Secrets do
repositório. Nenhuma credencial entra no histórico. Sem segredos, a rodada
de produção falha antes de consultar os canais.

**Actions → Testes offline** ou execute localmente:

```sh
python -m unittest discover -s tests -v
node --test scheduler/cloudflare/tests/*.test.mjs
bash tests/test_state_store.sh
```

A CI roda sem rede externa nem segredos nos testes. O workflow Radar PC manual
é offline por padrão; o envio real exige explicitamente `main` e `send_live`.
Os workflows de teste real são manuais, somente em main, e enviam mensagens
reais. A permissão de escrita no conteúdo é concedida apenas ao job de produção.

### Diagnóstico MACH1 sem preço

O workflow **Diagnóstico MACH1 sem preço** consulta uma amostra de anúncios
públicos e lista os modelos reconhecidos, sem exigir preço, enviar alertas ou
alterar o armazenamento. Os testes offline também cobrem anúncios sem preço,
modelos novos, SKUs conhecidos e rejeição de coolers líquidos/acessórios.

### Histórico de ofertas e foco atual

O workflow **Histórico de preços Radar** pesquisa uma amostra pública de até
30 dias dos seis canais, sem teto de preço. Agrupa variantes e famílias,
calcula média, mínimo, máximo, preço recente e quantidade após deduplicação.
Não valida compra ou preço na loja, nem envia alertas. A amostra depende dos
resultados públicos da busca; não representa todas as ofertas existentes.

O Frosty é marcado como foco principal nos alertas. O Boreal recebe destaque
de linha mais recorrente na amostra histórica de dezembro de 2026. Os tetos
de alerta continuam R$ 150 (air coolers) e R$ 100 (braços).

### Critério térmico para alertas (235 W ou mais)

- Prioridade: Frosty B60V2 (245 W).
- Elegíveis: Boreal B50 ARGB, Echo Digital e Iced (235 W); Artic Digital
  B60 (245 W); Wind e Typhoon (250 W); Vortex Pro e Astro (260 W).
- Boreal B40/B40S, Storm e Artic A40 não geram alertas. Variantes ambíguas
  e modelos novos sem especificação confirmada não geram alertas de cooler;
  continuam identificáveis para o histórico de preços.
- O teto R$ 150 e a regra dos braços articulados não mudaram. TDP é uma
  especificação anunciada, não garantia de temperatura real.

### Diagnóstico de 15/12/2026

- A Cloudflare estava invocando o cron anterior de cinco minutos, mas os eventos exibiam `Error` e uma mensagem genérica, sem status HTTP. O código publicado era idêntico ao `worker.mjs` anterior.
- O token fine-grained existente estava sem repositórios selecionados e sem permissão Actions. Restrinja a autorização ao Radar PC e conceda Actions read/write (Metadata read-only é obrigatório). A validade indicada no GitHub era 11/01/2027; revise a expiração antes desse dia, sem revelar a credencial.
- A janela de sucesso recente passa para nove minutos. O job real já possui `concurrency: radar-pc-live` com `cancel-in-progress: false`, e o armazenamento continua na branch `radar-state`; nenhuma alteração de filtros, canais ou histórico.
- Critério de validação: conferir o evento cron/log do Worker, `GitHub aceitou disparo` com resposta HTTP bem-sucedida e uma execução `workflow_dispatch` correspondente na aba Actions. Um log `busy`/`recent` é uma supressão esperada, não prova de dispatch. As cotas gratuitas e a disponibilidade das plataformas impedem garantir intervalo exato.

- Às 15h24 (Manaus), o novo cron foi observado em produção, mas o GET falhou antes de receber HTTP. A segunda revisão preserva o receptor nativo de `fetch`, normaliza o segredo sem expô-lo e categoriza falhas de transporte por mensagens fixas. O teste offline #18 passou (Python, Worker e armazenamento; job de produção ignorado). A validação da primeira revisão não passou; veja os resultados posteriores abaixo.

- Às 15h34 (Manaus), a classificação isolou um redirecionamento no GET. O Worker usa agora o ID numérico do workflow retornado pela API do GitHub e só aceita um redirect para o mesmo workflow e repositório em `https://api.github.com`. Não reenvia um POST ambíguo nem envia autorização a outro destino.

### Validação em produção

- **15/12/2026, 15h44min32s (Manaus):** o cron `4-59/10 * * * *` acionou o Worker de produção (versão `c4fd9131`). O log registrou `GitHub aceitou disparo 204 envio real: true`.
- No mesmo segundo, o GitHub registrou [Radar PC — produção #19](https://github.com/emanuelzw/radar-pc-2027/actions/runs/49630908225) como `workflow_dispatch` na branch `main` (commit `965d290`). Status final: **Success**. Os seis canais foram consultados, sem falha de leitura/envio; 0 alertas; carregamento e salvamento do estado concluídos.
- [Teste offline #18](https://github.com/emanuelzw/radar-pc-2027/actions/runs/49624951755): Python, Worker e armazenamento aprovados; job real ignorado. A revisão final do Worker passou 14 testes unitários locais, incluindo bloqueio de redirecionamento para outro repositório/host e proteção contra POST ambíguo.
