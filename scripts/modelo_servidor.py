#!/usr/bin/env python3
"""Gera um modelo parcial do Inferno usando apenas o que está no repositório."""
import argparse
import hashlib
import json
import mimetypes
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from automod import listas
from filtro import MAX_MENCOES

try:
    from .setup_servidor import ESTRUTURA
except ImportError:
    from setup_servidor import ESTRUTURA


def modelo(extras=None):
    extras = extras or {}
    canais = []
    prox = 1

    def canal(nome, tipo, **opcoes):
        nonlocal prox
        item = {"id": str(prox), "name": nome, "type": tipo, **opcoes}
        prox += 1
        canais.append(item)
        return item

    categorias = {}
    for pos, (nome, _) in enumerate(ESTRUTURA):
        categorias[nome] = canal(nome, 4, position=pos)
    confessionario = None
    for categoria, itens in ESTRUTURA:
        for pos, item in enumerate(itens):
            if item["name"] == "confessionário":
                confessionario = canal(item["name"], item["type"], position=0,
                                      parent_id=categorias[categoria]["id"], topic=item.get("topic"))
            else:
                permissoes = {}
                if item["type"] == 2:
                    permissoes["permission_overwrites"] = [{"id": "0", "type": 0, "allow": "0", "deny": str(
                        (1 << 9) | (1 << 11) | (1 << 35) | (1 << 36) | (1 << 38))}]
                canal(item["name"], item["type"], position=pos, parent_id=categorias[categoria]["id"],
                      **{k: v for k, v in item.items() if k not in ("name", "type")}, **permissoes)

    for item in extras.get("channels", []):
        copia = dict(item)
        usados = {str(c["id"]) for c in canais}
        if not copia.get("id") or str(copia["id"]) in usados:
            while str(prox) in usados:
                prox += 1
            copia["id"] = str(prox)
        prox = max(prox, int(copia["id"]) + 1) if str(copia["id"]).isdigit() else prox + 1
        if copia.get("parent_name"):
            copia["parent_id"] = categorias.get(copia.pop("parent_name"), {}).get("id")
        canais.append(copia)

    regras = []
    for i, (nome, filtro) in enumerate(listas().items(), 100):
        regras.append({"id": str(i), "name": nome, "event_type": 1, "trigger_type": 1,
                       "trigger_metadata": filtro, "actions": [{"type": 1}], "enabled": True})
    regras.extend([
        {"id": "200", "name": "spam", "event_type": 1, "trigger_type": 3,
         "trigger_metadata": {}, "actions": [{"type": 1}], "enabled": True},
        {"id": "201", "name": "conteúdo sexual e ofensas de ódio", "event_type": 1, "trigger_type": 4,
         "trigger_metadata": {"presets": [2, 3]}, "actions": [{"type": 1}], "enabled": True},
        {"id": "202", "name": "menções em massa", "event_type": 1, "trigger_type": 5,
         "trigger_metadata": {"mention_total_limit": MAX_MENCOES, "mention_raid_protection_enabled": True},
         "actions": [{"type": 1}], "enabled": True},
    ])

    guild = {"id": "0", "name": "inferno", "system_channel_id": confessionario["id"] if confessionario else None}
    guild.update(extras.get("guild", {}))
    dados = {
        "schema_version": 1,
        "source": {"guild_id": "0", "guild_name": "inferno", "kind": "modelo_reconstruido"},
        "guild": guild,
        "channels": canais,
        "roles": [{"id": "0", "name": "@everyone", "position": 0}],
        "auto_moderation_rules": regras,
        "assets": {},
        "notes": [
            "Modelo parcial reconstruído a partir do repositório e, quando fornecidas, das capturas do usuário.",
            "Não é o backup original do Discord; cargos personalizados e canais desconhecidos não podem ser recuperados.",
            "Mensagens, membros, integrações e convites antigos não são restaurados.",
        ],
    }
    dados["notes"].extend(extras.get("notes", []))
    return dados


def salvar(dados, saida, icone=None):
    saida = Path(saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as zipf:
        if icone:
            conteudo = Path(icone).read_bytes()
            tipo = mimetypes.guess_type(str(icone))[0] or "image/png"
            caminho = "assets/guild_icon.png"
            dados["guild"]["icon"] = "modelo"
            dados["assets"]["guild_icon"] = {"path": caminho, "content_type": tipo, "size": len(conteudo),
                                              "sha256": hashlib.sha256(conteudo).hexdigest()}
            zipf.writestr(caminho, conteudo)
        dados["counts"] = {"channels": len(dados["channels"]), "roles": len(dados["roles"]),
                           "auto_moderation_rules": len(dados["auto_moderation_rules"]), "assets": len(dados["assets"])}
        zipf.writestr("backup.json", json.dumps(dados, ensure_ascii=False, indent=2))
        zipf.writestr("LEIA-ME.txt", "MODELO PARCIAL DO INFERNO\n\n" + "\n".join(dados["notes"]) + "\n")
    return dados


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--saida", default="backups/modelo-inferno.zip")
    parser.add_argument("--extras", help="JSON opcional com dados confirmados fora do repositório")
    parser.add_argument("--icone", default=str(RAIZ / "assets" / "icone-servidor.png"), help="imagem do servidor")
    opcoes = parser.parse_args()
    extras = json.loads(Path(opcoes.extras).read_text(encoding="utf-8")) if opcoes.extras else {}
    dados = salvar(modelo(extras), opcoes.saida, opcoes.icone)
    print(f"modelo parcial: {dados['counts']['channels']} canais, {dados['counts']['auto_moderation_rules']} regras de AutoMod")


if __name__ == "__main__":
    main()
