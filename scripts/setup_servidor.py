"""Cria os canais temáticos do bot Satan no servidor "inferno".

Só cria o que falta e deixa todos os nomes em minúsculo e aplica RENOMEAR. Só apaga canal de texto citado pelo nome em --apagar,
e nesse caso não cria nada. Com --palavras só troca as regras do AutoMod que o bot criou pelas listas de palavras/,
mantendo as palavras que alguém adicionou à mão no Discord.
O bot.py cuida do #inferno e do #confessionário.
Uso: DISCORD_TOKEN=... python scripts/setup_servidor.py [--simular] [--palavras] [--apagar nome,nome]
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PASTA = Path(__file__).parent.parent
sys.path.insert(0, str(PASTA))
from automod import listas

API = os.getenv("DISCORD_API", "https://discord.com/api/v10")
SERVIDOR = "inferno"
TEXTO, VOZ, CATEGORIA = 0, 2, 4
PERMISSOES_BOT = 377957198960  # PERMISSOES do bot.py

# (nome, descrição)
CANAIS_TEXTO = [
    ("confessionário", "Confesse seus pecados."),
]
# (nome, limite de pessoas; 0 = sem limite)
CALLS = [
    ("sangria", 2),
    ("profanação", 3),
    ("carnificina", 4),
    ("sacrifício", 5),
    ("possessão", 6),
    ("esfolamento", 7),
    ("matadouro", 9),
]
RENOMEAR = {"sepulcro": "submundo"}  # categorias: nome antigo -> nome novo
ESTRUTURA = [
    ("submundo", [{"name": n, "type": TEXTO, "topic": t} for n, t in CANAIS_TEXTO]),
    ("abatedouro", [{"name": n, "type": VOZ, "user_limit": q} for n, q in CALLS]),
]


def api(metodo, rota, corpo=None):
    req = urllib.request.Request(
        API + rota,
        method=metodo,
        data=json.dumps(corpo).encode() if corpo else None,
        headers={
            "Authorization": "Bot " + os.environ["DISCORD_TOKEN"].strip(),
            "Content-Type": "application/json",
            "User-Agent": "DiscordBot (https://github.com/astaabacaxi-arch/inferno, 1.0)",
        },
    )
    for _ in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as erro:
            if erro.code == 429:
                time.sleep(float(erro.headers.get("Retry-After", 5)))
                continue
            dica = {
                401: "token inválido: confira o secret DISCORD_TOKEN",
                403: "o bot precisa das permissões Gerenciar Canais e Gerenciar Servidor",
            }.get(erro.code, erro.read().decode(errors="replace"))
            sys.exit(f"ERRO {erro.code} em {metodo} {rota}: {dica}")
    sys.exit("ERRO: limite de requisições do Discord; tente de novo depois")


def avisar(texto):
    print(f"::notice::{texto}")  # aparece no resumo da run


def termos_do_repositorio():
    """Tudo o que já passou por palavras/. O que está no Discord e não está aqui foi alguém que pôs à mão."""
    log = subprocess.run(["git", "log", "-p", "--format=", "--", "palavras"],
                         cwd=PASTA, capture_output=True, text=True, check=True).stdout
    return {linha[1:] for linha in log.splitlines() if linha[:1] in ("+", "-")}


def atualizar_palavras(guild, simular):
    """A primeira regra que o bot criou recebe a primeira lista, e assim por diante. Regra de outra pessoa não muda."""
    eu = api("GET", "/users/@me")["id"]
    regras = [r for r in api("GET", f"/guilds/{guild}/auto-moderation/rules")
              if r["trigger_type"] == 1 and r["creator_id"] == eu]
    regras.sort(key=lambda r: int(r["id"]))
    nossos = termos_do_repositorio()
    for i, (nome, filtro) in enumerate(listas().items()):
        regra = regras[i] if i < len(regras) else None
        antes = regra["trigger_metadata"] if regra else {}
        a_mao = [t for t in antes.get("keyword_filter", []) if t not in nossos and t not in filtro["keyword_filter"]]
        filtro["keyword_filter"] += a_mao
        if not simular:
            corpo = {"name": nome, "trigger_metadata": {**filtro, "allow_list": antes.get("allow_list", [])}}
            if regra:
                regra = api("PATCH", f"/guilds/{guild}/auto-moderation/rules/{regra['id']}", corpo)
            else:
                regra = api("POST", f"/guilds/{guild}/auto-moderation/rules",
                            {**corpo, "event_type": 1, "trigger_type": 1, "actions": [{"type": 1}], "enabled": True})
            if any(set(regra["trigger_metadata"][c]) != set(filtro[c]) for c in filtro):
                sys.exit(f"ERRO: o Discord não guardou a lista {nome} inteira")
        # o log é público: só a quantidade
        avisar(f"{nome}: {len(antes.get('keyword_filter', []))} -> {len(filtro['keyword_filter'])} termos "
               f"e {len(filtro['regex_patterns'])} regex{'' if not regra or regra['enabled'] else ' (DESLIGADA)'}"
               f"{f', {len(a_mao)} postos à mão' if a_mao else ''}")


def olhar(guild):
    B = dict(criar_convite=0, admin=3, reagir=6, video_e_tela=9, enviar=11, embed=14, anexar=15, everyone=17, emoji_externo=18,
             conectar=20, falar=21, mudar_apelido=26, comandos=31, figurinha_externa=37, atividades=39, soundboard=42,
             som_externo=45, mensagem_de_voz=46, status_da_call=48, enquete=49, app_externo=50)
    nomes = lambda p: ",".join(n for n, b in B.items() if int(p) >> b & 1) or "-"
    g = api("GET", f"/guilds/{guild}?with_counts=true")
    linhas = [f"verificacao={g['verification_level']} filtro_midia={g['explicit_content_filter']} nsfw={g['nsfw_level']} mfa={g['mfa_level']}"
              f" membros={g.get('approximate_member_count')} features={g['features']} descricao={bool(g.get('description'))} icone={bool(g.get('icon'))}"]
    todos = next(r for r in g["roles"] if r["id"] == guild)
    linhas.append("everyone pode: " + nomes(todos["permissions"]))
    linhas.append(f"cargos={len(g['roles'])} com_admin={sum(1 for r in g['roles'] if int(r['permissions']) & 8)}")
    for c in api("GET", f"/guilds/{guild}/channels"):
        o = next((o for o in c["permission_overwrites"] if o["id"] == guild), None)
        linhas.append(f"[{c['type']}] {c['name']}: +{nomes(o['allow']) if o else '-'} / -{nomes(o['deny']) if o else '-'} nsfw={c.get('nsfw')} slow={c.get('rate_limit_per_user')}")
    for r in api("GET", f"/guilds/{guild}/auto-moderation/rules"):
        linhas.append(f"regra tipo={r['trigger_type']} ligada={r['enabled']} presets={r['trigger_metadata'].get('presets')} isentos={len(r['exempt_roles'])}/{len(r['exempt_channels'])}")
    print("::notice::" + "%0A".join(linhas))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--simular", action="store_true")
    parser.add_argument("--apagar", default="", help="canais de texto, separados por vírgula")
    parser.add_argument("--palavras", action="store_true", help="atualizar as regras do AutoMod")
    opcoes = parser.parse_args()
    simular = opcoes.simular
    if not os.getenv("DISCORD_TOKEN", "").strip():
        sys.exit("ERRO: secret DISCORD_TOKEN não configurado")

    guilds = api("GET", "/users/@me/guilds")
    alvos = [g for g in guilds if SERVIDOR in g["name"].casefold()]
    if len(alvos) != 1:
        nomes = ", ".join(g["name"] for g in guilds) or "nenhum"
        sys.exit(f'ERRO: esperava 1 servidor "{SERVIDOR}". O bot está em: {nomes}')
    guild = alvos[0]["id"]
    if opcoes.apagar == "OLHAR":
        return olhar(guild)
    if opcoes.palavras:
        return atualizar_palavras(guild, simular)
    existentes = api("GET", f"/guilds/{guild}/channels")

    if simular:
        permissoes = int(alvos[0]["permissions"])
        app = api("GET", "/applications/@me")
        intent = app["flags"] & (1 << 18 | 1 << 19)
        convite = f"https://discord.com/oauth2/authorize?client_id={app['id']}&scope=bot&permissions={PERMISSOES_BOT}"
        avisar(f"Message Content Intent {'ligado' if intent else 'DESLIGADO'}; permissões do bot.py "
               + ("ok" if permissoes & 8 or permissoes & PERMISSOES_BOT == PERMISSOES_BOT else f"FALTANDO, reconvide: {convite}"))

    if opcoes.apagar:
        nomes = {n.strip().casefold() for n in opcoes.apagar.split(",") if n.strip()}
        alvos = [c for c in existentes if c["type"] == TEXTO and c["name"].casefold() in nomes]
        for canal in alvos:
            if not simular:
                api("DELETE", f"/channels/{canal['id']}")
        rotulo = "apagaria" if simular else "apagado"
        feitos = {c["name"].casefold() for c in alvos}
        avisar(f"{rotulo}: {', '.join(c['name'] for c in alvos) or 'nada'}")
        if nomes - feitos:
            avisar(f"não encontrado: {', '.join(sorted(nomes - feitos))}")
        # as runs são públicas: só mostra os nomes pedidos, não o servidor inteiro
        restam = [f"{'call ' if c['type'] == VOZ else ''}{c['name']}"
                  for c in api("GET", f"/guilds/{guild}/channels") if c["name"].casefold() in nomes]
        avisar(f"com esses nomes ainda existe: {', '.join(restam) or 'nada'}")
        return

    def nome_novo(canal):
        nome = canal["name"].lower()
        return RENOMEAR.get(nome, nome) if canal["type"] == CATEGORIA else nome

    renomear = [c for c in existentes if c["name"] != nome_novo(c)]
    for canal in renomear:
        canal["name"] = nome_novo(canal)
        if not simular:
            api("PATCH", f"/channels/{canal['id']}", {"name": canal["name"]})
    # as runs são públicas: canal que não está neste arquivo só entra na contagem
    nossos = {categoria for categoria, _ in ESTRUTURA} | {c["name"] for _, canais in ESTRUTURA for c in canais}
    avisar(f"{'mudaria' if simular else 'mudou'} de nome ({len(renomear)}): "
           + ", ".join(c["name"] if c["name"] in nossos else "outro" for c in renomear))

    def garantir(dados):
        # o Discord grava nomes de canal de texto em minúsculas
        for canal in existentes:
            if (canal["type"] == dados["type"]
                    and canal["name"].casefold() == dados["name"].casefold()):
                print("já existe:", dados["name"])
                return canal["id"]
        if simular:
            avisar(f"criaria: {dados['name']}")
            return None
        canal = api("POST", f"/guilds/{guild}/channels", dados)
        existentes.append(canal)
        avisar(f"criado: {dados['name']}")
        return canal["id"]

    for categoria, canais in ESTRUTURA:
        pai = garantir({"name": categoria, "type": CATEGORIA})
        for dados in canais:
            garantir({**dados, "parent_id": pai} if pai else dados)


if __name__ == "__main__":
    try:
        main()
    except SystemExit as erro:
        if isinstance(erro.code, str):
            print(f"::error::{erro.code}")  # aparece no resumo da run
            sys.exit(1)
        raise
