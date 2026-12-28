"""Cria os canais temáticos do bot Satan no servidor "inferno", na hora, sem simular.

Só cria o que falta, acerta nome/limite/ordem do que já existe (as calls 001..010 reaproveitam
as antigas sangria, profanação…), deixa todos os nomes em minúsculo e aplica RENOMEAR.
Só apaga o canal de texto, de voz ou categoria citado pelo nome em --apagar, e nesse caso não cria nada.
Com --palavras só troca as regras do AutoMod que o bot criou pelas listas de palavras/,
mantendo as palavras que alguém adicionou à mão no Discord.
Com --listar só mostra os canais atuais. Com --listar-servidores mostra os servidores do bot,
com ID, contagem de membros e canais, sem mudar nada. Com --verificar confere painel, AutoMod,
permissões do bot e permissões das calls. Com --guild-id ID escolhe o servidor alvo
exatamente, útil quando o bot está em mais de um servidor com o mesmo nome. Com --sair-do-servidor ID
remove o bot somente daquele servidor. Com --limpar apaga
tudo que não foi pedido e deixa só o inferno, o confessionário, o bump e as calls 001..010,
nas categorias onde já estão.
Letras e números dos nomes sempre normais; o #inferno fica na primeira
categoria, no topo dela, só-leitura pros membros — o bot.py publica o painel nele.
O bot.py cuida do painel, do confessionário e das calls.
Uso: DISCORD_TOKEN=... python scripts/setup_servidor.py [--listar] [--listar-servidores] [--verificar]
       [--guild-id ID] [--sair-do-servidor ID] [--limpar] [--palavras] [--apagar nome,nome]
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
from fonte import CALLS, CALLS_ANTIGAS, CONFESSIONARIO, CATEGORIA_CALLS, INFERNO, SUBMUNDO, chave, normalizar

API = os.getenv("DISCORD_API", "https://discord.com/api/v10")
SERVIDOR = "inferno"
PAINEL = INFERNO
BUMP = "bump"
# o que o --limpar mantém, além das calls de fonte.CALLS (painel/bump são canais de uso, não sobra)
TEXTOS_PERMITIDOS = [PAINEL, CONFESSIONARIO, BUMP]
# SO_LEITURA do bot.py (send_messages, add_reactions, threads) nos bits do Discord
NAO_ESCREVE = (1 << 11) | (1 << 6) | (1 << 34) | (1 << 35) | (1 << 38)
TEXTO, VOZ, CATEGORIA = 0, 2, 4

# (nome, descrição ou None): inferno/bump sem tópico, pra não apagar tópico que o dono botar lá
CANAIS_TEXTO = [
    (PAINEL, None),
    ("confessionário", "Confesse seus pecados."),
    (BUMP, None),
]
# fonte.CALLS, na ordem: 001 aberta pra todo mundo (0), 002 com 2 pessoas, … até a 010 com 10
RENOMEAR = {chave("sepulcro"): chave(SUBMUNDO)}  # categorias: nome lógico antigo -> nome lógico novo
ESTRUTURA = [
    (SUBMUNDO, [{"name": n, "type": TEXTO, **({"topic": t} if t else {})} for n, t in CANAIS_TEXTO]),
    (CATEGORIA_CALLS, [{"name": n, "type": VOZ, "user_limit": q} for n, q in CALLS]),
]


def api(metodo, rota, corpo=None, ignorar_erro=False):
    req = urllib.request.Request(
        API + rota,
        method=metodo,
        data=json.dumps(corpo).encode() if corpo is not None else None,
        headers={
            "Authorization": "Bot " + os.environ["DISCORD_TOKEN"].strip(),
            "Content-Type": "application/json",
            "User-Agent": "DiscordBot (https://github.com/astaabacaxi-arch/inferno, 1.0)",
        },
    )
    for _ in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                corpo = resp.read()
                return json.loads(corpo) if corpo else {}  # 204 do PATCH em bloco/DELETE vem vazio
        except urllib.error.HTTPError as erro:
            if erro.code == 429:
                time.sleep(float(erro.headers.get("Retry-After", 5)))
                continue
            if ignorar_erro:  # ex.: canal que o Discord não deixa apagar; o resto da limpeza continua
                print(f"::warning::não consegui em {metodo} {rota}: {erro.code}")
                return None
            dica = {
                401: "token inválido: confira o secret DISCORD_TOKEN",
                403: "o bot precisa das permissões Gerenciar Canais e Gerenciar Servidor",
            }.get(erro.code, erro.read().decode(errors="replace"))
            sys.exit(f"ERRO {erro.code} em {metodo} {rota}: {dica}")
    sys.exit("ERRO: limite de requisições do Discord; tente de novo depois")


def avisar(texto):
    print(f"::notice::{texto}")  # aparece no resumo da run


def listar_servidores(guilds):
    """Lista somente metadados públicos do bot, sem alterar nenhum servidor."""
    for guild in guilds:
        detalhes = api("GET", f"/guilds/{guild['id']}")
        canais = api("GET", f"/guilds/{guild['id']}/channels")
        membros = detalhes.get(
            "member_count",
            guild.get("member_count", guild.get("approx_member_count", "desconhecido")),
        )
        nomes = ", ".join(f"{c['name']} (tipo {c['type']})" for c in canais) or "nenhum"
        avisar(
            f"servidor: {guild['name']} (id {guild['id']}); membros: {membros}; "
            f"canais: {len(canais)} [{nomes}]"
        )


def verificar_servidor(guild, canais):
    """Confere painel, AutoMod, permissões e calls sem imprimir o conteúdo das mensagens."""
    eu = api("GET", "/users/@me")["id"]
    guild_atual = next((g for g in api("GET", "/users/@me/guilds") if str(g["id"]) == str(guild)), {})
    permissoes = int(guild_atual.get("permissions") or 0)
    avisar(
        f"Permissões do bot: moderate_members={'sim' if permissoes & (1 << 40) else 'não'}; "
        f"administrator={'sim' if permissoes & (1 << 3) else 'não'}"
    )
    regras = api("GET", f"/guilds/{guild}/auto-moderation/rules")
    resumo = []
    for regra in sorted(regras, key=lambda r: int(r["id"])):
        acoes = ",".join(str(a["type"]) for a in regra.get("actions", [])) or "nenhuma"
        estado = "ligada" if regra.get("enabled") else "desligada"
        resumo.append(f"{regra['name']}[tipo {regra['trigger_type']}, {estado}, ações {acoes}]")
    avisar(f"AutoMod ({len(regras)}): " + ("; ".join(resumo) or "nenhuma"))

    painel = next((c for c in canais if c["type"] == TEXTO and chave(c["name"]) == chave(PAINEL)), None)
    if painel is None:
        avisar("Painel: canal #inferno não encontrado")
    else:
        mensagens = api("GET", f"/channels/{painel['id']}/messages?limit=20")
        proprias = [m for m in mensagens if m.get("author", {}).get("id") == eu]
        componentes = sum(len(m.get("components") or []) for m in proprias)
        avisar(f"Painel: {len(proprias)} mensagem(ns) do bot e {componentes} componente(s) nos 20 últimos")

    nomes_calls = {chave(nome) for nome, _ in CALLS}
    calls = [c for c in canais if c["type"] == VOZ and chave(c["name"]) in nomes_calls]
    bloqueadas = 0
    for call in calls:
        everyone = next((o for o in call.get("permission_overwrites") or []
                         if o.get("type") == 0 and str(o.get("id")) == str(guild)), None)
        if everyone is not None and int(everyone.get("deny") or 0) & (1 << 11):
            bloqueadas += 1
    avisar(f"Calls: {bloqueadas}/{len(calls)} com texto negado para @everyone")


def termos_do_repositorio():
    """Tudo o que já passou por palavras/. O que está no Discord e não está aqui foi alguém que pôs à mão."""
    log = subprocess.run(["git", "log", "-p", "--format=", "--", "palavras"],
                         cwd=PASTA, capture_output=True, text=True, check=True).stdout
    return {linha[1:] for linha in log.splitlines() if linha[:1] in ("+", "-")}


def atualizar_palavras(guild):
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apagar", default="", help="canais (texto, voz ou categoria) a apagar, separados por vírgula")
    parser.add_argument("--listar", action="store_true", help="só listar os canais atuais, sem mudar nada")
    parser.add_argument("--listar-servidores", action="store_true",
                        help="listar ID, membros e canais de todos os servidores do bot, sem mudar nada")
    parser.add_argument("--verificar", action="store_true",
                        help="conferir painel, AutoMod, permissões do bot e das calls sem mudar nada")
    parser.add_argument("--guild-id", default="", help="ID exato do servidor alvo")
    parser.add_argument("--sair-do-servidor", default="",
                        help="ID exato do servidor do qual o bot deve sair")
    parser.add_argument("--limpar", action="store_true",
                        help="apagar tudo que não foi pedido e deixar só o que o topo deste arquivo descreve")
    parser.add_argument("--palavras", action="store_true", help="atualizar as regras do AutoMod")
    opcoes = parser.parse_args()
    if not os.getenv("DISCORD_TOKEN", "").strip():
        sys.exit("ERRO: secret DISCORD_TOKEN não configurado")

    guilds = api("GET", "/users/@me/guilds")
    if opcoes.sair_do_servidor.strip():
        sair_id = opcoes.sair_do_servidor.strip()
        if sair_id not in {str(g["id"]) for g in guilds}:
            sys.exit(f"ERRO: o bot não está no servidor com ID {sair_id}.")
        api("DELETE", f"/users/@me/guilds/{sair_id}", {})
        avisar(f"bot saiu do servidor (id {sair_id})")
        return
    if opcoes.listar_servidores:
        listar_servidores(guilds)
        return
    if opcoes.guild_id.strip():
        alvos = [g for g in guilds if str(g["id"]) == opcoes.guild_id.strip()]
        if len(alvos) != 1:
            sys.exit(f"ERRO: o servidor com ID {opcoes.guild_id.strip()} não foi encontrado.")
    else:
        alvos = [g for g in guilds if chave(SERVIDOR) in chave(g["name"])]
        if len(alvos) != 1:
            nomes = ", ".join(f"{g['name']} (id {g['id']})" for g in guilds) or "nenhum"
            sys.exit(f'ERRO: esperava 1 servidor "{SERVIDOR}" ou informe --guild-id. O bot está em: {nomes}')
    guild = alvos[0]["id"]
    if opcoes.palavras:
        return atualizar_palavras(guild)
    existentes = api("GET", f"/guilds/{guild}/channels")
    if opcoes.verificar:
        verificar_servidor(guild, existentes)
        return

    def texto_dos_canais(canais):
        # um aviso só: o GitHub corta os avisos de uma run em dez, então listar um por canal esconde o resto
        por_id = {c["id"]: c["name"] for c in canais}
        rotulo = {TEXTO: "texto", VOZ: "call", CATEGORIA: "categoria"}
        bits = ((1 << 10, "ver"), (1 << 20, "conectar"), (1 << 21, "falar"), (1 << 11, "chat"))

        def detalhe(canal):
            # categoria/call: limite e quem nega/permite ver-conectar-falar-chat (diagnóstico de "não entra na call")
            if canal["type"] not in (VOZ, CATEGORIA):
                return ""
            partes = []
            if canal["type"] == VOZ:
                partes.append(f"limite={canal.get('user_limit')}")
            if canal.get("rtc_region"):
                partes.append(f"regiao={canal['rtc_region']}")
            for o in canal.get("permission_overwrites") or []:
                quem = "@everyone" if o.get("type") == 0 and o.get("id") == guild else \
                    f"{'membro' if o.get('type') == 1 else 'cargo'}:{o.get('id')}"
                flags = []
                for bit, nome in bits:
                    if int(o.get("allow") or 0) & bit:
                        flags.append("+" + nome)
                    if int(o.get("deny") or 0) & bit:
                        flags.append("-" + nome)
                if flags:
                    partes.append(quem + ":" + "/".join(flags))
            return f"[{','.join(partes)}]" if partes else ""

        partes = []
        for canal in sorted(canais, key=lambda c: (c["type"] != CATEGORIA,
                                                   por_id.get(c.get("parent_id") or "", ""),
                                                   c.get("position", 0), c["id"])):
            pai = por_id.get(canal.get("parent_id") or "", "")
            partes.append(f"{rotulo.get(canal['type'], canal['type'])}:{canal['name']}"
                          + (f"({pai})" if pai else "") + detalhe(canal) + f"#{canal['id']}")
        return ", ".join(partes)

    if opcoes.listar:
        avisar(f"servidor: {SERVIDOR} (id {guild})")
        avisar(f"canais ({len(existentes)}): {texto_dos_canais(existentes)}")
        # permissão base do @everyone: se CONECTAR estiver desligado aqui, nenhuma call entra,
        # nem call nova — e overwrite nenhum das calls estava negando conectar
        servidor = api("GET", f"/guilds/{guild}")
        todos = next((r for r in servidor.get("roles") or [] if r["id"] == guild), {})
        permissoes = int(todos.get("permissions") or 0)
        flags = " ".join(("+" if permissoes & bit else "-") + nome
                         for bit, nome in ((1 << 10, "ver"), (1 << 20, "conectar"),
                                           (1 << 21, "falar"), (1 << 11, "chat")))
        avisar(f"cargo @everyone: {flags}")
        return

    if opcoes.apagar:
        nomes = {n.strip().casefold() for n in opcoes.apagar.split(",") if n.strip()}
        alvos = [c for c in existentes
                 if c["type"] in (TEXTO, VOZ, CATEGORIA) and c["name"].casefold() in nomes]
        # Canais primeiro; a categoria só depois, para o Discord aceitar a remoção.
        for canal in sorted(alvos, key=lambda c: c["type"] == CATEGORIA):
            api("DELETE", f"/channels/{canal['id']}")
        feitos = {c["name"].casefold() for c in alvos}
        avisar(f"apagado: {', '.join(c['name'] for c in alvos) or 'nada'}")
        if nomes - feitos:
            avisar(f"não encontrado: {', '.join(sorted(nomes - feitos))}")
        # as runs são públicas: só mostra os nomes pedidos, não o servidor inteiro
        restam = [f"{'call ' if c['type'] == VOZ else 'categoria ' if c['type'] == CATEGORIA else ''}{c['name']}"
                  for c in api("GET", f"/guilds/{guild}/channels") if c["name"].casefold() in nomes]
        avisar(f"com esses nomes ainda existe: {', '.join(restam) or 'nada'}")
        return

    # servidor em letras normais (o nome que o bot reconhece é este, em qualquer fonte)
    if alvos[0]["name"] != SERVIDOR:
        api("PATCH", f"/guilds/{guild}", {"name": SERVIDOR})
        avisar(f"servidor renomeado: {SERVIDOR}")

    def nome_novo(canal):
        # letras voltam pro normal sem trocar a palavra (categoria 𝖺𝖻𝗂𝗌𝗆𝗈 -> abismo, que o dono escolheu);
        # só sepulcro continua virando submundo, pela RENOMEAR histórica
        nome = chave(canal["name"])
        if canal["type"] == CATEGORIA:
            return RENOMEAR[nome] if nome in RENOMEAR else normalizar(canal["name"])
        if canal["type"] == VOZ:
            # a call antiga vira a numerada da sua posição (sangria -> 002, matadouro -> 009…)
            if nome in CALLS_ANTIGAS:
                return CALLS_ANTIGAS[nome]
            achadas = [n for n, _ in CALLS if chave(n) == nome]
            return achadas[0] if achadas else normalizar(canal["name"]).lower()
        if nome == chave(PAINEL):
            return PAINEL
        if nome == chave(CONFESSIONARIO):
            return CONFESSIONARIO
        if nome == chave(BUMP):
            return BUMP
        return normalizar(canal["name"]).lower()

    renomear = [c for c in existentes if c["name"] != nome_novo(c)]
    for canal in renomear:
        canal["name"] = nome_novo(canal)
        api("PATCH", f"/channels/{canal['id']}", {"name": canal["name"]})
    # as runs são públicas: canal que não está neste arquivo só entra na contagem
    nossos = {categoria for categoria, _ in ESTRUTURA} | {c["name"] for _, canais in ESTRUTURA for c in canais}
    avisar(f"mudou de nome ({len(renomear)}): "
           + ", ".join(c["name"] if c["name"] in nossos else "outro" for c in renomear))

    eu = api("GET", "/users/@me")["id"]  # pro overwrite do bot no #inferno (criar e corrigir)

    def garantir(dados):
        # casa pelo nome lógico: encontra o canal em texto normal ou ainda estilizado
        for canal in existentes:
            if (canal["type"] == dados["type"]
                    and chave(canal["name"]) == chave(dados["name"])):
                # já existe: acerta nome/limite/tópico na hora; categoria NÃO — onde o dono
                # deixou o canal (e o nome que ele deu à categoria) fica como está, menos o
                # #inferno, que volta pra primeira categoria (pedido ao recriá-lo)
                mudancas = {k: v for k, v in dados.items()
                            if k not in ("type", "permission_overwrites", "parent_id")
                            and not (dados["type"] == CATEGORIA and k == "name")
                            and canal.get(k) != v}
                if dados["type"] == VOZ:
                    # call sem escrita de texto, mantendo o resto das permissões que ela já tem
                    atuais = [dict(o) for o in canal.get("permission_overwrites") or []]
                    alvo = next((o for o in atuais if o["id"] == guild and o["type"] == 0), None)
                    if alvo is None:
                        alvo = {"id": guild, "type": 0, "allow": 0, "deny": 0}
                        atuais.append(alvo)
                    alvo["deny"] = int(alvo.get("deny", 0)) | (1 << 11)  # SEND_MESSAGES pra @everyone
                    if {tuple(sorted(o.items())) for o in atuais} != \
                            {tuple(sorted(o.items())) for o in canal.get("permission_overwrites") or []}:
                        mudancas["permission_overwrites"] = atuais
                elif dados["type"] == TEXTO and chave(dados["name"]) == chave(PAINEL):
                    # #inferno só-leitura: membro não escreve/reage/abre thread; o bot publica o painel
                    if dados.get("parent_id") and canal.get("parent_id") != dados["parent_id"]:
                        mudancas["parent_id"] = dados["parent_id"]
                    atuais = [dict(o) for o in canal.get("permission_overwrites") or []]
                    todos = next((o for o in atuais if o["id"] == guild and o["type"] == 0), None)
                    if todos is None:
                        todos = {"id": guild, "type": 0, "allow": 0, "deny": 0}
                        atuais.append(todos)
                    todos["allow"] = int(todos.get("allow", 0)) & ~NAO_ESCREVE
                    todos["deny"] = int(todos.get("deny", 0)) | NAO_ESCREVE
                    sou_eu = next((o for o in atuais if o["id"] == eu and o["type"] == 1), None)
                    if sou_eu is None:
                        sou_eu = {"id": eu, "type": 1, "allow": 0, "deny": 0}
                        atuais.append(sou_eu)
                    sou_eu["allow"] = int(sou_eu.get("allow", 0)) | (1 << 11)
                    sou_eu["deny"] = int(sou_eu.get("deny", 0)) & ~(1 << 11)
                    if {tuple(sorted(o.items())) for o in atuais} != \
                            {tuple(sorted(o.items())) for o in canal.get("permission_overwrites") or []}:
                        mudancas["permission_overwrites"] = atuais
                if mudancas:
                    api("PATCH", f"/channels/{canal['id']}", mudancas)
                    canal.update(mudancas)
                    avisar(f"ajustado: {dados['name']}")
                else:
                    print("já existe:", dados["name"])
                return canal["id"]
        canal = api("POST", f"/guilds/{guild}/channels", dados)
        existentes.append(canal)
        avisar(f"criado: {dados['name']}")
        return canal["id"]

    def pai_do_grupo(categoria, canais):
        # grupo do #inferno: a primeira categoria do servidor (onde ele fica, no topo)
        if categoria == SUBMUNDO:
            categorias = sorted((c for c in existentes if c["type"] == CATEGORIA),
                                key=lambda c: (c.get("position", 0), c["id"]))
            if categorias:
                return categorias[0]["id"]
            return garantir({"name": categoria, "type": CATEGORIA})
        # os outros grupos: categoria atual do primeiro canal que já existe, onde o dono o deixou;
        # só cria a categoria (em letras normais) se nenhum canal do grupo existe ainda
        for dados in canais:
            dono = next((c for c in existentes if c["type"] == dados["type"]
                         and chave(c["name"]) == chave(dados["name"])), None)
            if dono is not None:
                return dono.get("parent_id")
        return garantir({"name": categoria, "type": CATEGORIA})

    pais = {}
    for categoria, canais in ESTRUTURA:
        pai = pai_do_grupo(categoria, canais)
        pais[categoria] = pai
        for dados in canais:
            if dados["type"] == VOZ:  # call nova já nasce sem escrita de texto
                extra = {"permission_overwrites": [{"id": guild, "type": 0, "allow": 0, "deny": 1 << 11}]}
            elif dados["type"] == TEXTO and chave(dados["name"]) == chave(PAINEL):
                # #inferno novo já nasce só-leitura pros membros, com o bot podendo publicar
                extra = {"permission_overwrites": [
                    {"id": guild, "type": 0, "allow": 0, "deny": NAO_ESCREVE},
                    {"id": eu, "type": 1, "allow": 1 << 11, "deny": 0},
                ]}
            else:
                extra = {}
            garantir({**dados, **({"parent_id": pai} if pai else {}), **extra})

    # ordem dos textos da primeira categoria num pedido só: #inferno, confessionário,
    # bump; os outros canais dela vão pro fim
    pai_textos = pais[SUBMUNDO]
    textos_grupo = []
    for nome in TEXTOS_PERMITIDOS:
        canal = next((c for c in existentes if c["type"] == TEXTO and chave(c["name"]) == chave(nome)), None)
        if canal is not None:
            textos_grupo.append(canal)
    ids_textos = {c["id"] for c in textos_grupo}
    extras_textos = sorted(
        (c for c in existentes if c["type"] != CATEGORIA and c.get("parent_id") == pai_textos
         and c["id"] not in ids_textos),
        key=lambda c: (c.get("position", 99), c["id"]))
    payload_textos = [{"id": c["id"], "position": i} for i, c in enumerate([*textos_grupo, *extras_textos])]
    if any(c.get("position") != p["position"] for c, p in zip([*textos_grupo, *extras_textos], payload_textos)):
        api("PATCH", f"/guilds/{guild}/channels", payload_textos)
        for canal, p in zip([*textos_grupo, *extras_textos], payload_textos):
            canal.update(position=p["position"])

    # ordem das calls num pedido só: 001, 002, … 010; as outras calls da categoria vão pro fim
    pai_calls = pais[CATEGORIA_CALLS]
    chamadas = [next(c for c in existentes if c["type"] == VOZ and chave(c["name"]) == chave(nome))
                for nome, _ in CALLS]
    ids_chamadas = {c["id"] for c in chamadas}
    extras = [c for c in existentes if c["type"] == VOZ and c.get("parent_id") == pai_calls
              and c["id"] not in ids_chamadas]
    # sem parent_id no bloco: o Discord aceita no máximo um canal com parent_id mudando
    # por pedido (40009); categoria errada o garantir() já acertou um a um acima
    payload = [{"id": c["id"], "position": i} for i, c in enumerate([*chamadas, *extras])]
    if any(c.get("position") != p["position"] for c, p in zip([*chamadas, *extras], payload)):
        api("PATCH", f"/guilds/{guild}/channels", payload)
        for canal, p in zip([*chamadas, *extras], payload):
            canal.update(position=p["position"])

    if not opcoes.limpar:
        return

    # --limpar: ficam inferno, confessionário, bump e as calls 001..010; categoria trocada
    # pelo dono não volta (menos o #inferno, que fica na primeira); o resto sai um por um
    def primeiro(tipo, nome):
        achados = [c for c in existentes if c["type"] == tipo and chave(c["name"]) == chave(nome)]
        return sorted(achados, key=lambda c: (c.get("position", 0), c["id"]))[0] if achados else None

    # categorias que ficam: as que hoje guardam os canais pedidos (pais), mesmo se o dono as trocou
    manter = {p for p in pais.values() if p} | ids_chamadas
    for nome in TEXTOS_PERMITIDOS:
        canal = primeiro(TEXTO, nome)
        if canal is not None:
            manter.add(canal["id"])

    confessionario = primeiro(TEXTO, CONFESSIONARIO)
    servidor = api("GET", f"/guilds/{guild}")
    if servidor.get("system_channel_id") not in manter and confessionario is not None:
        api("PATCH", f"/guilds/{guild}", {"system_channel_id": confessionario["id"]})

    falhas = []
    for canal in sorted((c for c in existentes if c["id"] not in manter),
                        key=lambda c: (c["type"] == CATEGORIA, c.get("position", 0), c["id"])):
        if api("DELETE", f"/channels/{canal['id']}", ignorar_erro=True) is None:
            falhas.append(canal)
            avisar(f"não apagou: {canal['name']}")
        else:
            avisar(f"apagado: {canal['name']}")
    existentes[:] = [c for c in existentes if c["id"] in manter or any(c is f for f in falhas)]
    avisar(f"restam ({len(existentes)}): {texto_dos_canais(existentes)}")


if __name__ == "__main__":
    try:
        main()
    except SystemExit as erro:
        if isinstance(erro.code, str):
            print(f"::error::{erro.code}")  # aparece no resumo da run
            sys.exit(1)
        raise
