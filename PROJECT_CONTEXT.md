# Radar PC 2027 — contexto técnico e requisitos

Este documento facilita a continuidade do desenvolvimento. O código em `main`
e os logs do GitHub Actions são as fontes de verdade para o status atual.

## Objetivo e requisitos

- Monitoramento de ofertas do Telegram nos seis canais listados em `radar.py`,
  com tentativa de execução a cada cinco minutos.
- Custo zero: Python padrão, GitHub Actions e estado versionado, sem banco pago.
- Alertas reais pelo bot do Telegram, credenciais apenas nos Secrets.
- Air coolers MACH1: foco Frosty B60V2, teto R$ 150, classe térmica anunciada
  a partir de 235 W (Boreal B50 ou superior). Modelos inferiores/ambíguos são
  identificados para histórico, não enviados como oferta.
- Braços articulados para monitor: teto R$ 100, destaque abaixo de R$ 80.
- Evitar alertas duplicados; permitir alteração real de preço/cupom.
- Fiscalização de cadência, erros, armazenamento e duplicatas. Distinguir
  cron ausente de falha no código; Cloudflare é opção de contingência.
- Testar antes de publicar; revisar CI, integrar alterações aprovadas e
  validar a execução real. Não criar serviço pago ou expor credenciais.

## Arquitetura

- `radar.py`: parser das páginas públicas, classificação, preços em centavos,
  cupons, alertas, retries, leitura paralela, checkpoints por canal e histórico.
- `.github/workflows/radar.yml`: cron e execução de produção serializada.
- `scripts/state-store.sh`: estado em branch `radar-state`, gravação sem
  force push, artefato de recuperação em falha de publicação.
- `scheduler/cloudflare`: Worker gratuito publicado no painel Cloudflare em
  13/12/2026, com cron a cada cinco minutos, logs ativados e envio real.
  Confirme dispatch e cadência nos logs: configuração não comprova execução.
- `scripts/diagnose_mach1.py`: diagnóstico de detecção sem filtro de preço.
- `scripts/price_report.py`: amostra até 30 dias, média/min/max e frequência
  por modelo/família, deduplicação e sem envio real.
- `tests/`: testes offline e persistência Git; CI executa também testes Node.

## Histórico de implementação

- PR #2: agendamento resiliente, confiabilidade, produtos, preços, cupons
  e armazenamento. Correção em produção ampliou a paginação a 64 páginas.
- PR #3: identificação de todas as famílias MACH1 e diagnóstico sem preço
  (22 anúncios reais).
- PR #4: médias por modelo, destaque Frosty e Boreal. Amostra de 30 dias
  em 12/12/2026: 257 anúncios reconhecidos, 76 ofertas válidas deduplicadas,
  Boreal mais recorrente (11 ofertas, média R$ 102,82).
- Critério posterior: alertar somente coolers a partir da classe de 235 W.
