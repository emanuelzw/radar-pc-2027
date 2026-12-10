# Radar PC 2027

O radar consulta seis canais públicos (incluindo o Morcegão Promos) do Telegram, sem consultar lojas.
Alerta para o MACH1 Wind A60 ARGB até R$ 150 e braços articulados para monitor
até R$ 100, com destaque abaixo de R$ 80. Os preços e o estoque são anunciados
nos posts e não confirmados na loja. Quando anunciado, o alerta inclui o
cupom (por exemplo, 'Cupom: PIX10' ou 'use o cupom PIX10'). Se o post
apenas mandar ativar o cupom, o alerta aponta para o anúncio original.

## Operação

- **Actions → Radar PC**: mostra a cobertura por canal e as execuções recentes
  no resumo de cada rodada. Qualquer falha de leitura, cobertura incompleta ou
  erro de envio deixa a execução vermelha sem impedir os demais canais/envios.
- O cron solicita uma rodada a cada 5 minutos em main. O GitHub pode atrasar
  ou descartar execuções; o intervalo não é garantido. Compare as colunas de
  criação e início no resumo. O radar cobre a última rodada agendada bem-sucedida
  com 15 minutos de sobreposição, limitada a 24 horas e a seis páginas por canal.
  Se o atraso exceder 24 horas, o bot não recupera posts mais antigos.
- Para testar sem segredos nem alertas:
  **Actions → Testes offline**, ou `python -m unittest discover -s tests -v`.
  Rodar **Radar PC** manualmente também é offline por padrão. Para enviar
  alertas reais nessa opção, selecione main e habilite o campo de envio.
- Os workflows **Teste oferta real**, **Teste histórico braços** e **Teste
  Telegram** enviam uma mensagem real somente quando iniciados manualmente.
  Configure TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID nos Secrets do repositório.
- Para pausar, desabilite **Radar PC** na aba Actions. Nenhum token deve ser
  colocado no código.
- O estado salva os alertas depois de cada envio confirmado. Se houver falha
  ao publicar o histórico, preserve o artefato e recupere o seen.json antes de
  rodar de novo. Um encerramento forçado ou timeout ambíguo no Telegram pode
  causar reenvio; links encurtados diferentes nem sempre revelam o mesmo produto.
