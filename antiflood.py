from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re
import time
import unicodedata


_SOSIAS = str.maketrans("аеорсухіјѕκοαν", "aeopcyxijskoav")
_EMOJI_CUSTOM = re.compile(r"<a?:(\w+):\d+>")
_LETRA_REPETIDA = re.compile(r"(.)\1+")
_UNIDADE_REPETIDA = re.compile(r"(.+?)\1+")

_RISADA = re.compile(r"k|k[as]|[as]k|h[aeiu]h?|[aeu]h|rs|(?=.*k.*k)[kasj]{3,}|(?=.*h)[aush]{3,}")
# respostas de conversa, já reduzidas: repetir "sim" é normal, repetir "lixo" não
_COMUNS = frozenset(
    "s n sim nao oi ola opa eae salve e eu ta ata ok blz vlw obg sei nada tb tbm vdd "
    "ue hm hum uhum aham q que oq qual quem como ? yes yeah no hi hey lol what why".split()
)
_TECLADO = re.compile(r"[bcdfghjklmnpqrstvwxz]{5,}")


def _limpar(texto):
    texto = _EMOJI_CUSTOM.sub(r" \1 ", texto)
    saida = []
    for ch in unicodedata.normalize("NFKD", texto).lower().translate(_SOSIAS):
        categoria = unicodedata.category(ch)
        if ch.isspace():
            saida.append(" ")
        elif categoria[0] in "LN" or categoria == "So":
            saida.append(ch)
        elif categoria[0] == "P":
            saida.append(" ")
    return "".join(saida)


def _reduzir(texto):
    texto = _LETRA_REPETIDA.sub(r"\1", texto)
    inteiro = _UNIDADE_REPETIDA.fullmatch(texto)
    return inteiro.group(1) if inteiro else texto


def _palavra(p):
    """Letras batidas no teclado (jdhfks, sdkfjh) contam todas como a mesma palavra."""
    p = _reduzir(p)
    return "#" if _TECLADO.search(p) and not _RISADA.fullmatch(p) else p


def _folga(sig):
    return 3 if _RISADA.fullmatch(sig) else 1.5 if sig in _COMUNS else 1


def _letras(limpo):
    return [c for c in limpo if c.isalpha()]


def _parede(limpo):
    """Mensagem longa feita de pouquíssimas letras repetidas (parede de KAKA…).

    Não é a risada curta da conversa: com 180+ letras e no máximo 5 letras
    distintas (ou 92% concentradas nas 5 mais comuns), sobra só enchimento.
    """
    letras = _letras(limpo)
    if len(letras) < 180:
        return False
    if len(set(letras)) <= 5:
        return True
    mais_frequentes = Counter(letras).most_common(5)
    return sum(n for _, n in mais_frequentes) >= 0.92 * len(letras)


def assinatura(texto):
    limpo = _limpar(texto)
    if _parede(limpo):
        # toda variante da parede (KAKA…, KAKAKK…) vira a mesma assinatura:
        # é o que deixa repetida/flood em grupo pegarem quem troca o desenho
        return "#" + "".join(sorted(set(_letras(limpo))))
    if sum(ch.isalpha() for ch in limpo) >= 3:
        limpo = "".join(ch for ch in limpo if not ch.isdigit())
    palavras = dict.fromkeys(_palavra(p) for p in limpo.split())
    return _reduzir("".join(palavras)) or texto.strip().lower()


def em_loop(texto, minimo=6):
    palavras = [_reduzir(p) for p in _limpar(texto).split()]
    if len(palavras) >= minimo:
        palavra, vezes = Counter(palavras).most_common(1)[0]
        if vezes >= minimo and vezes / len(palavras) >= 0.7:
            return not _RISADA.fullmatch(palavra)
    junto = _LETRA_REPETIDA.sub(r"\1", _limpar(texto).replace(" ", ""))
    unidade = _reduzir(junto)
    return len(unidade) >= 2 and len(junto) // len(unidade) >= minimo and not _RISADA.fullmatch(unidade)


@dataclass
class _Usuario:
    ritmo: deque = field(default_factory=deque)
    volume: deque = field(default_factory=deque)  # (quando, nº de caracteres) na janela curta
    bloqueado_ate: float = 0.0
    estouros: int = 0
    historico: deque = field(default_factory=lambda: deque(maxlen=60))
    visto: float = 0.0


class AntiFlood:

    # (quantas passam, em quantos segundos)
    RITMO = ((4, 5), (10, 30))
    COOLDOWN = 15  # dobra a cada novo estouro
    COOLDOWN_MAXIMO = 120
    PERDAO = 300  # tempo sem estourar que zera a dobra
    REPETIDA = ((2, 60), (4, 600))
    CURTAS = (4, 30)  # mensagens de até 6 letras, mesmo que diferentes
    GRUPO = ((4, 30), (8, 300))
    SEMELHANCA = 0.85
    # volume de caracteres na janela: mensagem gigante alternando entre
    # usuários não estoura ritmo nem repetida, mas estoura aqui
    VOLUME_JANELA = 30
    VOLUME_USUARIO = 2000
    VOLUME_CANAL = 3000

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._usuarios = {}
        self._grupos = defaultdict(lambda: deque(maxlen=60))
        self._canais = defaultdict(lambda: deque(maxlen=200))  # canal -> (quando, caracteres)
        self._proxima_limpeza = 0.0

    def avaliar(self, canal_id, usuario_id, texto, *, chave=None):
        agora = self.clock()
        bruto = texto or ""
        tamanho = len(bruto)
        parede = _parede(_limpar(bruto))  # no texto inteiro, antes do corte de 300 da assinatura
        texto = bruto[:300]
        self._limpar_memoria(agora)
        u = self._usuarios.setdefault(usuario_id, _Usuario())
        u.visto = agora
        volume_estourou = self._registrar_volume(u, canal_id, tamanho, agora)
        sig = assinatura(texto) if texto.strip() else (chave or "")
        copias = self._copias(u, sig, agora) if sig else []

        if sig:
            u.historico.append((agora, sig))

        folga = _folga(sig)
        motivo = ""
        if self._ritmo_estourou(u, agora):
            motivo = "flood"
        elif parede:
            motivo = "parede de letras"
        elif texto and em_loop(texto):
            motivo = "palavra em loop"
        elif volume_estourou:
            motivo = "volume alto"
        elif any(
            sum(1 for c in copias if c[0] > agora - janela) >= limite * folga
            for limite, janela in self.REPETIDA
        ):
            motivo = "repetida"
        elif self._curtas_demais(u, sig, agora):
            motivo = "curtas em sequência"
        if sig and self._grupo_estourou(canal_id, sig, usuario_id, agora, folga) and not motivo:
            motivo = "flood em grupo"
        return motivo

    def _registrar_volume(self, u, canal_id, tamanho, agora):
        """True se esta mensagem passa do volume de caracteres da janela (usuário ou canal).

        A primeira mensagem gigante de um desabafo passa; insistir em volume
        na mesma janela é que apaga — inclusive alternando de usuário.
        """
        if tamanho <= 0:
            return False
        while u.volume and u.volume[0][0] <= agora - self.VOLUME_JANELA:
            u.volume.popleft()
        fila = self._canais[canal_id]
        while fila and fila[0][0] <= agora - self.VOLUME_JANELA:
            fila.popleft()
        antes_u = sum(n for _, n in u.volume)
        antes_c = sum(n for _, n in fila)
        # mensagem curta não cai por volume alheio: só quem está enchendo a janela de texto paga
        estourou = tamanho >= 150 and (
            (antes_u > 0 and antes_u + tamanho > self.VOLUME_USUARIO)
            or (antes_c > 0 and antes_c + tamanho > self.VOLUME_CANAL))
        u.volume.append((agora, tamanho))
        fila.append((agora, tamanho))
        return estourou

    def _copias(self, u, sig, agora):
        janela = max(j for _, j in self.REPETIDA)
        while u.historico and u.historico[0][0] <= agora - janela:
            u.historico.popleft()
        return [h for h in u.historico if h[1] == sig or self._parecidas(h[1], sig)]

    def _curtas_demais(self, u, sig, agora):
        def curta(s):
            return 0 < len(s) <= 6 and _folga(s) == 1

        limite, janela = self.CURTAS
        # a mensagem atual já está no histórico
        return curta(sig) and sum(1 for t, s in u.historico if t > agora - janela and curta(s)) > limite

    def _parecidas(self, a, b):
        if ":" in a or ":" in b:
            return False
        if min(len(a), len(b)) < 6:  # aaa, ass, aas, asas: as mesmas poucas letras
            letras_a, letras_b = set(a), set(b)
            return (
                max(len(letras_a), len(letras_b)) <= 3
                and (letras_a <= letras_b or letras_b <= letras_a)
                and _folga(a) == _folga(b) == 1
            )
        comparador = SequenceMatcher(None, a, b, autojunk=False)
        return (
            comparador.real_quick_ratio() >= self.SEMELHANCA
            and comparador.quick_ratio() >= self.SEMELHANCA
            and comparador.ratio() >= self.SEMELHANCA
        )

    def _ritmo_estourou(self, u, agora):
        if agora < u.bloqueado_ate:
            return True
        while u.ritmo and u.ritmo[0] <= agora - max(j for _, j in self.RITMO):
            u.ritmo.popleft()
        if any(sum(1 for t in u.ritmo if t > agora - janela) >= limite for limite, janela in self.RITMO):
            u.ritmo.clear()
            if agora > u.bloqueado_ate + self.PERDAO:
                u.estouros = 0
            u.bloqueado_ate = agora + min(self.COOLDOWN * 2**u.estouros, self.COOLDOWN_MAXIMO)
            u.estouros += 1
            return True
        u.ritmo.append(agora)
        return False

    def _grupo_estourou(self, canal_id, sig, usuario_id, agora, folga):
        fila = self._grupos[(canal_id, sig)]
        estourou = False
        for limite, janela in self.GRUPO:
            recentes = [uid for t, uid in fila if t > agora - janela]
            if len(recentes) >= limite * folga and len({*recentes, usuario_id}) >= 2:
                estourou = True
        fila.append((agora, usuario_id))
        return estourou

    def _limpar_memoria(self, agora):
        if agora < self._proxima_limpeza:
            return
        self._proxima_limpeza = agora + 60
        for uid, u in list(self._usuarios.items()):
            if u.visto + 600 < agora:
                del self._usuarios[uid]
        janela = max(j for _, j in self.GRUPO)
        for chave, fila in list(self._grupos.items()):
            if fila[-1][0] <= agora - janela:
                del self._grupos[chave]
        for canal_id, fila in list(self._canais.items()):
            while fila and fila[0][0] <= agora - self.VOLUME_JANELA:
                fila.popleft()
            if not fila:
                del self._canais[canal_id]


class RepeticoesExatas:
    """Detecta 5 mensagens idênticas do mesmo usuário em uma janela de 30 segundos."""

    JANELA = 30
    LIMITE = 5

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._historico = {}  # (guild, usuário) -> [(quando, texto bruto, mensagem)]
        self._proxima_limpeza = 0.0

    def registrar(self, guild_id, usuario_id, texto, mensagem):
        """Registra a mensagem e devolve todo o flood quando atingir o limite.

        O gatilho compara o texto bruto, sem normalizar maiúsculas, espaços ou pontuação.
        Quando dispara, devolve todas as mensagens do usuário desde a primeira mensagem
        da sequência, para que nenhuma parte do flood fique para trás.
        """
        texto = texto or ""
        agora = self.clock()
        self._limpar_memoria(agora)
        chave = (guild_id, usuario_id)
        fila = self._historico.setdefault(chave, deque())
        while fila and fila[0][0] < agora - self.JANELA:
            fila.popleft()
        fila.append((agora, texto, mensagem))
        if not texto.strip():
            return None
        iguais = [item for item in fila if item[1] == texto]
        if len(iguais) < self.LIMITE:
            return None
        inicio = iguais[0][0]
        flood = [m for quando, _, m in fila if quando >= inicio]
        # Evita que a próxima mensagem dispare outro mute antes do Discord processar o timeout.
        del self._historico[chave]
        return flood

    def _limpar_memoria(self, agora):
        if agora < self._proxima_limpeza:
            return
        for chave, fila in list(self._historico.items()):
            while fila and fila[0][0] < agora - self.JANELA:
                fila.popleft()
            if not fila:
                del self._historico[chave]
        self._proxima_limpeza = agora + 60
