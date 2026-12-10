# Agendador opcional do Radar PC

O Worker chama apenas o workflow Radar PC no GitHub; não tem URL pública, não recebe o token do Telegram e começa em modo de teste offline. A cada cinco minutos solicita uma execução. O aceite da API não confirma que a execução terminou.

1. Na conta Cloudflare no plano gratuito, autentique o Wrangler.
2. No GitHub, crie um token fine-grained com validade definida, limitado ao repositório radar-pc-2027 e permissão Actions: Read and write. Guarde o token apenas como segredo GITHUB_RADAR_TOKEN no Worker, via dashboard ou Wrangler. Não cole em chat nem em arquivo.
3. Em scheduler/cloudflare, use `node --test worker.test.mjs` para verificar a lógica e `npx wrangler deploy` para publicar. Cadastre o segredo no dashboard ou com `npx wrangler secret put GITHUB_RADAR_TOKEN`; antes de o segredo existir, o disparo falha sem enviar nada.
4. Com SEND_LIVE=false, confirme várias rodadas de workflow_dispatch no GitHub e ausência de alertas de teste. O teste roda a suíte offline, não consulta canais.
5. Só depois de validar a cadência, coordene a troca: altere o cron antigo e ative SEND_LIVE no Worker. O GitHub continua executando o bot. O envio depende dos Secrets já configurados no GitHub e da fila do Actions. Para pausar esta opção, retire o Cron Trigger na Cloudflare.

A branch de preparo não instala o Worker e não muda a produção.
