"""Regras do AutoMod do Discord: uma para cada lista de palavras/ e o filtro de spam pronto do Discord.

Nas listas, uma por linha: negr* pega o que começa assim, *isso* pega em qualquer lugar da mensagem
e, sem asterisco, só a palavra inteira. Linha entre barras (/n+e+g+r+/) já é uma regex pronta.
"""
import re
from pathlib import Path

PALAVRAS = Path(__file__).parent / "palavras"
# limites do Discord por servidor e por regra
MAX_REGRAS, MAX_PALAVRAS, MAX_LETRAS = 6, 1000, 60
MAX_REGEX, MAX_LETRAS_REGEX = 10, 260


def enxugar(termos):
    """Tira os termos que outro da mesma lista já cobre: com "negr*", "*negro de merda*" sobra."""
    comeca = {t[:-1] for t in termos if t.endswith("*") and t[0] != "*"}
    exatas = {t for t in termos if "*" not in t}

    def tem_palavra(termo):
        """Tem dentro uma palavra ou frase que já está na lista."""
        miolo = termo.strip("*")
        if termo[0] == "*" and " " not in miolo:
            return False  # pega no meio das palavras, então pega mais que as outras
        pedacos = [(m.start(), f) for m in re.finditer(r"(?<!\S)\S", miolo) for f in range(m.start() + 1, len(miolo) + 1)]
        return any(
            (miolo[i:f] in comeca and miolo[i:f] + "*" != termo)
            or (miolo[i:f] in exatas and miolo[i:f] != miolo and miolo[f:f + 1] in ("", " "))
            for i, f in pedacos
        )

    termos = [t for t in dict.fromkeys(termos) if not tem_palavra(t)]
    contem = {t.strip("*") for t in termos if t[0] == "*" and t[-1] == "*"}
    return [t for t in termos if not any(c in t and t != f"*{c}*" for c in contem)]


def regex(palavras):
    return r"(?i)\b(?:" + "|".join(re.escape(p).replace(r"\ ", " ") for p in palavras) + r")\b"


def montar(termos):
    """{keyword_filter, regex_patterns}: palavra inteira vai para regex, que não gasta o limite de palavras."""
    prontas = [t[1:-1] for t in termos if t[0] == t[-1] == "/"]
    termos = enxugar([t for t in termos if t[1:-1] not in prontas])
    grupos = [[]]
    for termo in termos:
        if not re.fullmatch(r"\w(?:[^*]*\w)?", termo):
            continue
        if len(regex(grupos[-1] + [termo])) > MAX_LETRAS_REGEX:
            if len(prontas) + len(grupos) == MAX_REGEX:
                break
            grupos.append([])
        grupos[-1].append(termo)
    nas_regex = {t for grupo in grupos for t in grupo}
    return {
        "keyword_filter": [t for t in termos if t not in nas_regex],
        "regex_patterns": prontas + [regex(grupo) for grupo in grupos if grupo],
    }


def listas():
    """{nome da regra: filtro}, na ordem dos arquivos ("3-ódio.txt" vira "ódio")."""
    return {
        arquivo.stem.split("-", 1)[1]: montar(arquivo.read_text(encoding="utf-8").splitlines())
        for arquivo in sorted(PALAVRAS.glob("*.txt"))
    }


async def criar_regras(guild):
    """Cria as regras que faltam. Regra que já existe fica como está, mesmo editada ou desligada."""
    import discord  # aqui dentro porque o scripts/setup_servidor.py usa as listas sem ter o discord.py

    regras = await guild.fetch_automod_rules()
    existentes = [set(r.trigger.keyword_filter) for r in regras]
    faltam = {}
    for nome, filtro in listas().items():
        palavras = set(filtro["keyword_filter"])
        # compara também o conteúdo, pra não repetir uma lista que alguém colou à mão
        if not (any(r.name == nome for r in regras) or any(len(tem & palavras) > len(palavras) / 2 for tem in existentes)):
            faltam[nome] = discord.AutoModTrigger(**filtro)
    spam = discord.AutoModRuleTriggerType.spam
    if not any(r.trigger.type is spam for r in regras):  # o Discord só aceita uma por servidor
        faltam["spam"] = discord.AutoModTrigger(type=spam)
    criadas = 0
    for nome, trigger in faltam.items():
        try:
            await guild.create_automod_rule(
                name=nome,
                event_type=discord.AutoModRuleEventType.message_send,
                trigger=trigger,
                actions=[discord.AutoModRuleAction()],  # só bloqueia a mensagem, sem castigo
                enabled=True,
            )
            criadas += 1
        except discord.HTTPException as erro:
            print(f"::warning::automod: não consegui criar \"{nome}\": {erro}")
    print(f"::notice::automod: {len(regras)} regras já existiam, {criadas} criadas")
