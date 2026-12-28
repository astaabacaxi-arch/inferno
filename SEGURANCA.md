# Segurança do Inferno

Se “cair” significa o Discord encerrar, restringir ou banir o servidor, o AutoMod ajuda, mas não garante que isso não aconteça. Ele não substitui revisão humana nem as [Diretrizes da Comunidade do Discord](https://discord.com/guidelines). Se for o bot sair do ar, é outro problema: veja a última seção.

## O que o bot faz

- Mantém as seis listas de palavras do repositório, sem editar regras existentes, mesmo se estiverem desligadas ou configuradas de outro jeito. O Discord permite seis regras de palavras personalizadas, além de regras nativas de outros tipos.
- Cria, se faltar, uma regra nativa de spam, uma de conteúdo sexual e ofensas de ódio (sem ativar o filtro genérico de palavrões) e uma de menções em massa: mais de cinco usuários/cargos distintos na mesma mensagem, com proteção contra invasões por menções. As novas regras só bloqueiam a mensagem; não silenciam nem banem ninguém.
- O próprio bot também apaga mensagens com mais de cinco menções distintas, inclusive em edições e encaminhamentos. Repetir a mesma menção não conta como várias; menções a canais não contam. O bot também já bloqueia links de texto e flood.
- Quando o mesmo usuário envia **5 mensagens com o texto exatamente igual em 30 segundos**, o bot aplica um timeout de **7 dias** e tenta apagar todas as mensagens dele desde a primeira mensagem desse flood, incluindo mensagens diferentes e as anteriores. A comparação do gatilho não normaliza maiúsculas, espaços ou pontuação. O dono do servidor e administradores são isentos das regras próprias do bot; o timeout exige a permissão **Moderate Members**.
- Se uma criação falhar, o bot tenta novamente após cinco minutos. Ele avisa no log se encontrar regras desligadas, que isentam `@everyone` ou sem ação de bloquear mensagens. Não altera essas regras automaticamente. Se o limite de seis regras personalizadas já estiver ocupado, ele não substitui regras de terceiros.
- O bot não analisa o conteúdo de imagens, vídeos ou arquivos; o filtro de links de texto não cobre tudo. Os filtros de palavras não entendem contexto e não impedem denúncias nem decisões do Discord.

## Confira no Discord

1. **AutoMod:** veja se as regras estão ligadas, se a ação é **Bloquear mensagem** e se não há isenções para `@everyone` ou canais públicos. Confira também as regras nativas de spam, menções em massa e palavras sinalizadas. Se já existir uma regra nativa, o bot não muda o que foi configurado manualmente.
2. **Segurança:** ative o filtro de mídia explícita para **todos os membros**, não só quem não tem cargos. Configure verificação de entrada (e-mail no mínimo; o nível mais alto exige telefone verificado) e, se disponível, a exigência de **2FA para ações de moderação**. Ative 2FA na sua própria conta também.
3. **Permissões:** em `@everyone`, retire **Administrador**, **Gerenciar Servidor/Canais/Cargos/Webhooks**, **Banir/Expulsar** e **Mencionar @everyone, @here e todos os cargos** se não forem necessários. Revise cargos e bots com permissões amplas. Não compartilhe o token do bot nem o deixe no código ou em logs.
4. **Se houver invasão ou conteúdo perigoso:** use as ações de segurança disponíveis no Discord (por exemplo, pausar convites e DMs, se oferecidas), remova o conteúdo e denuncie pelo aplicativo quando for o caso. Guarde IDs e evidências sem republicar conteúdo ilegal ou sensível. Se houver aviso ou punição, use o [Suporte oficial do Discord](https://support.discord.com/hc/pt-br/requests/new), não terceiros.
5. **Evite a promessa de impunidade:** se o servidor mantém o conceito “sem regras”, deixe claro que isso não isenta as Diretrizes do Discord. Ameças credíveis, ódio, doxxing, golpes e exploração sexual de menores não viram permitidos por causa dessa frase. Marcar um canal como adulto não torna permitido conteúdo ilegal. Não é necessário criar hierarquias públicas para ter alguém responsável por intervir quando precisar.

## Se “cair” for o bot ficar offline

Confira a última execução de **Actions → run-bot** no GitHub e os avisos de permissão/token. O workflow já tem supervisor e tentativa de reinício; a execução fica sujeita aos limites do GitHub Actions. As regras nativas do Discord continuam no servidor mesmo se o bot sair do ar. Esta mudança foi feita no repositório; ela não altera o Discord até que o bot atualizado seja executado.
