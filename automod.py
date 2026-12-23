"""Cria no AutoMod do Discord uma regra para cada lista de palavras/."""
from pathlib import Path

import discord

PALAVRAS = Path(__file__).parent / "palavras"
# limites do Discord por servidor e por regra
MAX_REGRAS, MAX_PALAVRAS, MAX_LETRAS = 6, 1000, 60


def listas():
    """{nome da regra: palavras}, na ordem dos arquivos ("3-ódio.txt" vira "ódio")."""
    return {
        arquivo.stem.split("-", 1)[1]: arquivo.read_text(encoding="utf-8").splitlines()
        for arquivo in sorted(PALAVRAS.glob("*.txt"))
    }


async def criar_regras(guild):
    """Cria as regras que faltam. Regra que já existe fica como está, mesmo editada ou desligada."""
    regras = await guild.fetch_automod_rules()
    existentes = [set(r.trigger.keyword_filter) for r in regras]
    criadas = 0
    for nome, palavras in listas().items():
        # compara o conteúdo, e não o nome, pra não repetir uma lista que alguém colou à mão
        if any(len(tem & set(palavras)) > len(palavras) / 2 for tem in existentes):
            continue
        try:
            await guild.create_automod_rule(
                name=nome,
                event_type=discord.AutoModRuleEventType.message_send,
                trigger=discord.AutoModTrigger(keyword_filter=palavras),
                actions=[discord.AutoModRuleAction()],  # só bloqueia a mensagem, sem castigo
                enabled=True,
            )
            criadas += 1
        except discord.HTTPException as erro:
            print(f"::warning::automod: não consegui criar \"{nome}\": {erro}")
    print(f"::notice::automod: {len(regras)} regras já existiam, {criadas} criadas")
