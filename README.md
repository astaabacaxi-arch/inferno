# inferno

Bot Satan, do servidor "inferno" no Discord.

- **#inferno**: canal só de leitura no topo, com o painel em Components V2. O texto é `TEXTO_PAINEL`, em `bot.py`.
- **#confessionário**: fica logo abaixo e é recriado a cada 60 minutos ou 100 mensagens, o que vier primeiro, com o mesmo tópico e as mesmas permissões.
- **Filtro**, em todos os canais: apaga link, mensagem com mais de 5 linhas ou 200 caracteres (`filtro.py`), repetição e flood (`antiflood.py`, copiado do `lindobut`). Só apaga, não silencia ninguém.

## Ligar

1. Em [discord.com/developers](https://discord.com/developers/applications) > Bot, ligue o **Message Content Intent**.
2. [Reconvide o bot](https://discord.com/oauth2/authorize?client_id=1585324579352481875&scope=bot&permissions=377957198928) para dar as permissões que faltam. Os canais não mudam.
3. No GitHub, o secret `DISCORD_TOKEN` precisa existir. Rode o workflow `run-bot`.

## Testar

```
pip install -r requirements.txt
python -m unittest
```
