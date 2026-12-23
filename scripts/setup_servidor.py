"""Cria os canais temáticos do bot Satan no servidor "inferno".

Só cria o que falta: nunca apaga nem renomeia canais existentes.
Uso: DISCORD_TOKEN=... python scripts/setup_servidor.py [--simular]
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = os.getenv("DISCORD_API", "https://discord.com/api/v10")
SERVIDOR = "inferno"
TEXTO, VOZ, CATEGORIA = 0, 2, 4

# (nome, descrição) - o confessionário é o primeiro canal de chat
CANAIS_TEXTO = [
    ("confessionário", "Confesse seus pecados."),
    ("sentença", "As leis da casa."),
    ("matadouro", "Conversa geral."),
    ("necrotério", "Comandos do Satan."),
]
# (nome, limite de pessoas; 0 = sem limite)
CALLS = [
    ("Sangria", 2),
    ("Profanação", 3),
    ("Carnificina", 4),
    ("Sacrifício", 5),
    ("Possessão", 6),
    ("Esfolamento", 7),
    ("Matadouro", 9),
    ("Pandemônio", 0),
]
ESTRUTURA = [
    ("Sepulcro", [{"name": n, "type": TEXTO, "topic": t} for n, t in CANAIS_TEXTO]),
    ("Abatedouro", [{"name": n, "type": VOZ, "user_limit": q} for n, q in CALLS]),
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
                403: "o bot precisa da permissão Gerenciar Canais",
            }.get(erro.code, erro.read().decode(errors="replace"))
            sys.exit(f"ERRO {erro.code} em {metodo} {rota}: {dica}")
    sys.exit("ERRO: limite de requisições do Discord; tente de novo depois")


def main():
    simular = "--simular" in sys.argv
    if not os.getenv("DISCORD_TOKEN", "").strip():
        sys.exit("ERRO: secret DISCORD_TOKEN não configurado")

    guilds = api("GET", "/users/@me/guilds")
    alvos = [g for g in guilds if SERVIDOR in g["name"].casefold()]
    if not guilds:
        eu = api("GET", "/users/@me")
        sys.exit(
            f'ERRO: o bot "{eu["username"]}" não está em nenhum servidor. Convide: '
            f'https://discord.com/oauth2/authorize?client_id={eu["id"]}&scope=bot&permissions=1040'
        )
    if len(alvos) != 1:
        nomes = ", ".join(g["name"] for g in guilds) or "nenhum"
        sys.exit(f'ERRO: esperava 1 servidor "{SERVIDOR}". O bot está em: {nomes}')
    guild = alvos[0]["id"]
    existentes = api("GET", f"/guilds/{guild}/channels")

    def garantir(dados):
        # o Discord grava nomes de canal de texto em minúsculas
        for canal in existentes:
            if (canal["type"] == dados["type"]
                    and canal["name"].casefold() == dados["name"].casefold()):
                print("já existe:", dados["name"])
                return canal["id"]
        if simular:
            print("criaria:", dados["name"])
            return None
        canal = api("POST", f"/guilds/{guild}/channels", dados)
        existentes.append(canal)
        print("criado:", dados["name"])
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
