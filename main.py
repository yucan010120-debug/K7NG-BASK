import os
import re
import json
import time
import random
import asyncio
import logging
import datetime
import unicodedata
import warnings
from collections import defaultdict, deque
from io import BytesIO
from threading import Thread
from types import SimpleNamespace
from typing import Optional
from urllib.parse import urlparse

import aiohttp
import discord
import imagehash
from discord import app_commands
from discord.ext import commands, tasks
from flask import Flask
from PIL import Image, ImageFile, ImageDraw, ImageFont

if (discord.version_info.major, discord.version_info.minor) < (2, 4):
    raise SystemExit(f"❌ discord.py {discord.__version__} é antigo demais. Rode: pip install -U discord.py (precisa da 2.4 ou mais nova).")

# Aceita imagens "cortadas"/levemente corrompidas (o Discord ainda exibe, então o bot também precisa analisar)
ImageFile.LOAD_TRUNCATED_IMAGES = True
# Imagem gigante demais vira erro (e é ignorada) em vez de estourar a memória da hospedagem
Image.MAX_IMAGE_PIXELS = 60_000_000
warnings.simplefilter("error", Image.DecompressionBombWarning)

# ==================== SERVIDOR WEB PARA MANTER ONLINE ====================
app = Flask(__name__)
logging.getLogger("werkzeug").setLevel(logging.ERROR)

@app.route("/")
def home():
    return "KNIGHT STORE Security online e operando com perfeição!"

def run_server():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# ======================================================================
# 1) CONFIGURAÇÃO DO KNIGHT STORE  (é só aqui que você mexe)
# ======================================================================
GUILD_ID = 1372306050018971849  # ⚠️ Troque pelo ID do servidor KNIGHT STORE se for outro
NOME_SERVIDOR = "KNIGHT STORE"
COR = 0x950606
COR_VERDE = 0x2ECC71
COR_AMARELA = 0xF1C40F

# ======================================================================
# 📌 2) IDs DOS SEUS CANAIS, CATEGORIAS E CARGOS  (cole os IDs aqui!)
# ======================================================================
# 0 = o bot tenta achar sozinho pelo nome (aceita nome decorado, tipo 💬〢geral). Se não achar, ignora aquele item.

# ---------- 📢 Canais que aparecem nas mensagens do bot ----------
CANAL_BOAS_VINDAS = 1467561655771861250        # onde sai a mensagem de boas-vindas
CANAL_SAIDAS = 0                               # onde sai o aviso de quem saiu
CANAL_GERAL = 1372306050820083857              # vira o {geral} na mensagem de boas-vindas
CANAL_REGRAS = 1372306050627403779             # vira o {regras}
CANAL_VIDEOS = 1372306052363849843             # vira o {videos}
CANAL_BOOSTER = 1536059940676960266            # vira o {booster}: canal do painel "Seja Booster" e dos agradecimentos de impulso
CANAL_SUGESTOES = 0                            # canal das sugestões (/sugestao)
CANAL_SORTEIOS = 1375133597027012658           # canal padrão dos sorteios (0 = o canal onde você usar /sorteio criar)

# ---------- 📜 Canais de punição ----------
CANAL_BAN = 1555001131892211773     # ban, unban, kick + alertas de segurança (raid, nuke, bot barrado, lockdown...)
CANAL_MUTE = 1566956599141204228    # mute, unmute e warn

# ---------- 🏷️ Cargos ----------
CARGO_STAFF = 1419480774964674660   # cargo da staff. 0 = só conta como staff quem tem permissão de moderação
CARGOS_STAFF_EXTRA = []             # outros cargos de staff. Ex.: [123, 456]
CARGO_VERIFICADO = 0                # cargo dado no botão "Verificar". 0 = verificação desligada
CARGO_AUTOMATICO = 0                # cargo dado a todo membro que entra (0 = nenhum)
CARGO_AUTOMATICO_BOT = 0            # cargo dado a todo bot que entra (0 = nenhum)
CARGO_BOOSTER = 0                   # cargo Booster (aparece no painel). 0 = usa "Server Booster" do próprio Discord
CARGO_BOOSTER_RESGATE = 0           # cargo entregue no botão "Resgatar cargo" do painel Booster
CARGOS_TRAVAR = []                  # cargos de membro que o /lockdown também trava (além do @everyone)
CARGOS_SALVOS_VALIDADE_DIAS = 30    # por quantos dias os cargos fixos ficam guardados se a pessoa sair

# ---------- 📜 LOGS SEPARADOS ----------
LOGS_AUTO_CRIAR = True
# tipo: (ID do canal, nome do canal, categoria, descrição)
CANAIS_LOG = {
    "ban":       (CANAL_BAN,           "logs-ban",      "LOGS", "Ban, unban, kick e alertas de segurança (raid, nuke, bot barrado, lockdown...)."),
    "mute":      (CANAL_MUTE,          "logs-mute",     "LOGS", "Mute, unmute e warn."),
    "geral":     (1492280267526897734, "logs-geral",    "LOGS", "Entradas, saídas, convites, comandos da staff e eventos gerais."),
    "mensagens": (1492280267526897734, "logs-mensagem", "LOGS", "Mensagens apagadas, editadas e limpezas em massa."),
    "membros":   (1492280267526897734, "logs-membros",  "LOGS", "Apelidos, cargos, nome e avatar dos membros."),
    "voz":       (1492280267526897734, "logs-voz",      "LOGS", "Entradas, saídas e trocas nos canais de voz."),
    "servidor":  (1573516963999785020, "logs-servidor", "LOGS", "Canais, cargos, emojis, webhooks e configurações do servidor."),
}

# ======================================================================
# 3) OUTROS AJUSTES (opcional)
# ======================================================================
WHITELIST_IDS = set()
BOTS_PERMITIDOS = set()
CATEGORIAS_IGNORADAS = {1505595232836911195}  # ID da categoria 「 AUTOMOD 」
CANAIS_IGNORADOS = set()

SAIR_DE_OUTROS_SERVIDORES = True
STAFF_ISENTA_DO_AUTOMOD = True
STAFF_ISENTA_DE_TUDO = True

NOME_CANAL_REGISTRO = "imagens-bloqueadas"
NOME_CANAL_WARNS = "warns-registro"
NOME_CANAL_DADOS = "bot-dados"
NOME_ARQUIVO_DADOS = "dados_knight_store.json"
ARQUIVO_LOCAL = "dados_knight_store.json"
TOPICO_REGISTRO = "Lista de imagens bloqueadas do bot. NÃO apague as mensagens daqui (para desbloquear use /desbloquear_imagem)."
TOPICO_WARNS = "Registro de warns do bot. NÃO apague as mensagens daqui (para remover use /limpar_warns)."
TOPICO_DADOS = "Banco de dados do bot (XP, sorteios, AFK, cargos salvos). NÃO apague a mensagem com o arquivo daqui."

# ==================== AJUSTES DO ANTI-RAID ====================
RAID_ENTRADAS = 6
RAID_JANELA_SEG = 10
RAID_DURACAO_MIN = 10
RAID_ACAO = "kick"              # "kick" ou "ban"
IDADE_MINIMA_CONTA_DIAS = 0     # 0 = desligado

# ==================== AJUSTES DO ANTI-SPAM / AUTOMOD ====================
SPAM_MENSAGENS = 6
SPAM_JANELA_SEG = 5
SPAM_DUPLICADAS = 4
SPAM_DUP_JANELA_SEG = 20
SPAM_CANAIS = 3
SPAM_JANELA_MAX = max(SPAM_JANELA_SEG, SPAM_DUP_JANELA_SEG) + 5
MUTE_SPAM_MIN = 240             # 4 horas
MAX_MENCOES = 5
MAX_EMOJIS = 15
MAX_LINHAS = 15
MAX_CAPS_PCT = 0.75
MIN_LETRAS_CAPS = 20
NOVATO_SEM_LINKS_MIN = 10
DOMINIOS_PERMITIDOS = (
    "discord.com", "discordapp.com", "discordapp.net", "tenor.com", "giphy.com",
    "imgur.com", "youtube.com", "youtu.be", "twitch.tv",
)
CONVITES_PERMITIDOS = set()
NICK_PADRAO = "Nick Moderado"

PONTOS = {
    "convite": 5, "mencoes": 5, "multicanal": 5,
    "flood": 3, "repetida": 3,
    "palavrao": 1, "link_novato": 1, "formatacao": 1,
}
JANELA_REINCIDENCIA_MIN = 30
ESCADA_PONTOS = sorted([(3, 10), (5, 60), (8, 1440)], reverse=True)
AVISAR_NO_CANAL = True

# ==================== AJUSTES DO ANTI-NUKE ====================
NUKE_ACAO = "ban"
NUKE_REGRAS = {
    "channel_delete": ("exclusões de canais", 3, 30),
    "channel_create": ("criações de canais", 6, 30),
    "role_delete": ("exclusões de cargos", 3, 30),
    "role_create": ("criações de cargos", 6, 30),
    "emoji_delete": ("exclusões de emojis", 5, 60),
    "webhook_delete": ("exclusões de webhooks", 3, 60),
    "ban": ("banimentos", 5, 60),
    "kick": ("expulsões", 5, 60),
    "webhook_create": ("criações de webhooks", 3, 60),
    "member_prune": ("limpezas (prune) de membros", 1, 60),
    "perm_perigosa": ("permissões perigosas concedidas", 3, 60),
}
PROTEGER_CARGOS_PERIGOSOS = True
BLOQUEAR_BOTS_NAO_AUTORIZADOS = True
PERMS_PERIGOSAS = (
    "administrator", "manage_guild", "manage_roles", "manage_channels",
    "manage_webhooks", "ban_members", "kick_members",
)

# ==================== AJUSTES DOS WARNS ====================
WARN_VALIDADE_DIAS = 30
WARN_ESCADA = {3: ("mute", 60), 5: ("mute", 1440), 7: ("ban", 0)}

# ======================================================================
# 💎 4) PAINEL BOOSTER (estilo Sapphire) — /painel_booster
# ======================================================================
BOOSTER_TITULO = "✦  SEJA BOOSTER !"
BOOSTER_SUBTITULO = "★ Vantagens de ser um {cargo_booster}:"
BOOSTER_VANTAGENS = [
    "Sorteios em Dobro: Suas chances de ganhar são multiplicadas por 3x.",
    "Acesso VIP: Canais de texto e calls privadas totalmente exclusivas.",
    "Servidores Privados: Entrada garantida em nossos servidores de jogos.",
    "Identidade Única: Cargo destacado na lista de membros e ícone de booster.",
    "Qualidade Superior: Melhores taxas de bits de áudio e transmissão.",
    "Um cargo personalizado SEU que você pode adicionar em até 5 membros.",
    "Permissões Extras: Mais liberdade nos chats (emojis, figurinhas e links).",
]
BOOSTER_COR = 0xE91EC8
IMAGEM_PAINEL_BOOSTER = "https://cdn.discordapp.com/attachments/1545925708298063994/1582746861578625065/file_000000008888820ead7fb031dd9c85ed.png?ex=6b23df61&is=6b228de1&hm=754f5670199a1368f157400df9104bf482bd53ad892663a2f315e01759a44da6&"
MINIATURA_PAINEL_BOOSTER = ""
SORTEIO_PESO_BOOSTER = 3

# ======================================================================
# 👋 5) BOAS-VINDAS / DESPEDIDA (estilo Loritta)
# ======================================================================
BOAS_VINDAS_ATIVADO = True
BOAS_VINDAS_MARCAR = True
BOAS_VINDAS_CONTEUDO = "👋 {mention}"
BOAS_VINDAS_TITULO = "Bem-vindo(a) à {servidor}! 🔥"
BOAS_VINDAS_LINHAS = [
    "E aí, {mention}! Seja muito bem-vindo(a) à **{servidor}**! 🎉",
    "💬 Pode chegar chegando e trocar uma ideia no {geral}.",
    "📕 Antes de tudo, dá uma lida nas {regras} pra manter a convivência tranquila pra todo mundo. 😉",
    "🎥 Fica ligado(a): os vídeos novos são avisados no {videos}!",
    "💎 Quer vantagens exclusivas? Vire booster e confira em {booster}!",
    "Aproveita e se diverte! Você é o membro nº **{membros}**. 🚀",
]
BOAS_VINDAS_BANNER = "https://cdn.discordapp.com/attachments/1545925708298063994/1582746862090199161/file_000000003eb4820e93361eed2134e878.png?ex=6b23df61&is=6b228de1&hm=c8b8bbada00aa80c15460e814d468696abe21b050b43437651ec090fe7649e2a&"
BOAS_VINDAS_CARTAO = True
BOAS_VINDAS_DM = ""
BOAS_VINDAS_APAGAR_SEG = 0
SAIDA_TEXTO = "😢 **{nome}** saiu do servidor. Agora somos **{membros}** membros."
BOOST_AGRADECER = True

# ==================== SORTEIOS / EXTRAS ====================
EMOJI_SORTEIO = "🎉"
SALA_TEMP_CRIADOR = 0
SALA_TEMP_PREFIXO = "🔊 Sala de "
COMANDOS_SEM_LOG = {"avatar", "userinfo", "serverinfo", "rank", "top", "afk", "sugestao"}

# ==================== NÍVEIS / XP ====================
XP_ATIVADO = True
XP_COOLDOWN_SEG = 60
XP_POR_MENSAGEM = (15, 25)
CANAIS_SEM_XP = set()
RECOMPENSAS_NIVEL = {}
SO_MAIOR_CARGO_NIVEL = True

# ==================== LISTAS E AJUSTES DOS FILTROS ====================
TERMOS_BAN = [
    "check my bio", "check my profile", "look my bio", "look at my bio",
    "check bio", "olhar a biografia", "olhe minha bio", "free nitro",
    "nitro gratis", "onlyfans free"
]

LINKS_GOLPE_PARTES = (
    "discord-nitro", "discordnitro", "nitro-discord", "nitrodiscord", "discord-gift", "discordgift",
    "discorcl", "dlscord", "disc0rd", "steamcommunlty", "steamcornmunity", "steancommunity",
)

PALAVROES = [
    "fdp", "filho da puta", "filha da puta", "caralho", "krl", "bosta",
    "escroto", "escrota", "merda", "arrombado", "arrombada", "viado",
    "corno", "corna", "desgracado", "desgracada", "vagabundo", "vagabunda",
    "porra", "buceta", "cacete", "puta", "puto", "putaria", "putinha",
    "cuzao", "cuzoes", "pica", "rola", "xoxota", "vadia", "foder",
    "foda se", "tnc", "tomar no cu", "vsf", "vtnc", "pqp"
]

IMAGEM_ACAO = "kick"
IMAGEM_TOLERANCIA = 8
IMAGEM_TOLERANCIA_FIXOS = IMAGEM_TOLERANCIA // 2
GOLPE_ACAO = "ban"
LIMITE_IMAGENS_REGISTRADAS = 150
IMAGENS_BLOQUEADAS = []

LIMITE_DOWNLOAD = 25 * 1024 * 1024
EXT_IMAGEM = (".png", ".apng", ".jpg", ".jpeg", ".jfif", ".webp", ".gif", ".bmp", ".tif", ".tiff")
URL_REGEX = re.compile(r'https?://[^\s<>|"\']+', re.IGNORECASE)
HEADERS_NAVEGADOR = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}
CONVITE_RE = re.compile(
    r'(?:discord(?:app)?\s*\.\s*gg|discord(?:app)?\s*\.\s*com\s*/\s*invite|dsc\s*\.\s*gg|invite\s*\.\s*gg|discord\s*\.\s*me)'
    r'\s*/\s*(?P<codigo>[a-z0-9-]+)',
    re.IGNORECASE
)
EMOJI_CUSTOM_RE = re.compile(r'<a?:\w+:\d+>')
EMOJI_UNICODE_RE = re.compile('[\U0001F300-\U0001FAFF\u2600-\u27BF]')
REPETICAO_RE = re.compile(r'(.)\1{24,}', re.DOTALL)

# ==================== FILTRO DE TEXTO (PALAVRA INTEIRA) ====================
LEET = str.maketrans({'0': 'o', '1': 'i', '3': 'e', '4': 'a', '5': 's', '7': 't', '$': 's', '@': 'a'})
LEET_ARROBA_PREFIXO = str.maketrans({'0': 'o', '1': 'i', '3': 'e', '4': 'a', '5': 's', '7': 't', '$': 's', '@': ' '})

def limpar_texto(texto, arroba_e_letra=True):
    texto = re.sub(r'<a?:\w+:\d+>|<(?:@[!&]?|#)\d+>', ' ', texto)
    texto = unicodedata.normalize('NFKD', texto.lower())
    texto = ''.join(c for c in texto if unicodedata.category(c) not in ('Mn', 'Cf'))
    return texto.translate(LEET if arroba_e_letra else LEET_ARROBA_PREFIXO)

def reduzir(texto):
    return re.sub(r'(.)\1+', r'\1', texto)

def tokenizar(texto, arroba_e_letra=True):
    limpo = re.sub(r'(?<=[a-z])-(?=[a-z])', '', limpar_texto(texto, arroba_e_letra))
    return re.findall(r'[a-z]+', limpo)

def compilar_lista(entradas):
    palavras, frases = {}, []
    for entrada in entradas:
        partes = re.findall(r'[a-z]+', limpar_texto(entrada))
        if not partes:
            continue
        junto = reduzir(''.join(partes))
        if len(partes) == 1:
            palavras[junto] = entrada
        else:
            frases.append((junto, entrada))
    return palavras, frases

def achar_na_lista(texto, lista):
    achado = _achar(tokenizar(texto), lista)
    if achado is None and '@' in texto:
        achado = _achar(tokenizar(texto, arroba_e_letra=False), lista)
    return achado

def _achar(tokens, lista):
    palavras, frases = lista
    if not tokens:
        return None
    reduzidos = [reduzir(t) for t in tokens]
    for r in reduzidos:
        if r in palavras:
            return palavras[r]
        if len(r) > 1 and r.endswith('s') and r[:-1] in palavras:
            return palavras[r[:-1]]
    for junto, entrada in frases:
        limite = len(junto) + 3
        for i, r in enumerate(reduzidos):
            if not junto.startswith(r):
                continue
            atual = ""
            for j in range(i, min(len(tokens), i + limite)):
                for ch in tokens[j]:
                    if not atual or atual[-1] != ch:
                        atual += ch
                if atual == junto:
                    return entrada
                if not junto.startswith(atual):
                    break
    corrida = []
    for t in tokens + ['']:
        if len(t) == 1:
            corrida.append(t)
            continue
        if len(corrida) >= 3:
            junta = reduzir(''.join(corrida))
            for forma, entrada in palavras.items():
                if forma in junta:
                    return entrada
        corrida = []
    return None

TERMOS_BAN_C = compilar_lista(TERMOS_BAN)
PALAVROES_C = compilar_lista(PALAVROES)

def achar_convite(texto):
    limpo = ''.join(c for c in texto if unicodedata.category(c) != 'Cf')
    achou_normal = False
    for m in CONVITE_RE.finditer(limpo):
        achou_normal = True
        if m.group("codigo").lower() not in CONVITES_PERMITIDOS:
            return m.group(0)
    if achou_normal:
        return None
    for m in CONVITE_RE.finditer(re.sub(r'\s+', '', limpo)):
        if m.group("codigo").lower() not in CONVITES_PERMITIDOS:
            return m.group(0)
    return None

def dominio_permitido(url):
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return any(host == d or host.endswith("." + d) for d in DOMINIOS_PERMITIDOS)

def achar_link_golpe(texto):
    for url in URL_REGEX.findall(texto or ""):
        try:
            host = (urlparse(url).hostname or "").lower()
        except ValueError:
            continue
        if any(parte in host for parte in LINKS_GOLPE_PARTES):
            return url[:100]
    return None

def achar_formatacao_abusiva(texto):
    if not texto:
        return None
    if texto.count("\n") >= MAX_LINHAS:
        return "mensagem com linhas demais"
    emojis = len(EMOJI_CUSTOM_RE.findall(texto)) + len(EMOJI_UNICODE_RE.findall(texto))
    if emojis >= MAX_EMOJIS:
        return "excesso de emojis"
    if REPETICAO_RE.search(texto):
        return "caracteres repetidos demais"
    base = re.sub(r'<[^>]+>|https?://\S+', '', texto)
    letras = [c for c in base if c.isalpha()]
    if len(letras) >= MIN_LETRAS_CAPS and sum(1 for c in letras if c.isupper()) / len(letras) >= MAX_CAPS_PCT:
        return "excesso de letras maiúsculas"
    if sum(1 for c in unicodedata.normalize('NFC', texto) if unicodedata.category(c) == 'Mn') >= 10:
        return "texto com símbolos abusivos"
    return None

def cortar(texto, limite=1000):
    texto = str(texto if texto is not None else "")
    return texto if len(texto) <= limite else texto[:limite - 1] + "…"

def bloco(texto, limite=900):
    return "```" + cortar(texto, limite).replace("```", "'''") + "```"

def parse_duracao(texto):
    texto = (texto or "").lower().strip()
    partes = re.findall(r'(\d+)\s*([smhdw])', texto)
    if not partes or re.sub(r'(\d+)\s*([smhdw])|\s', '', texto):
        return None
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
    return sum(int(n) * mult[u] for n, u in partes)

# ==================== ANÁLISE DE IMAGENS (HASH) ====================
ALGORITMOS = ("average", "phash", "dhash")

HASHES_FIXOS = []
for _hex in IMAGENS_BLOQUEADAS:
    try:
        _h = imagehash.hex_to_hash(_hex)
        if _h.hash.shape != (8, 8):
            raise ValueError("o hash precisa ter 16 caracteres (tamanho padrão 8x8)")
        if not 4 <= bin(int(_hex, 16)).count("1") <= 60:
            raise ValueError("hash 'liso' demais")
        HASHES_FIXOS.append((_hex, _h))
    except Exception as _erro:
        print(f"[Aviso] Hash ignorado ({_hex}): {_erro}")

HASHES_REGISTRADOS = []

def reconstruir_hashes(registradas):
    global HASHES_REGISTRADOS
    HASHES_REGISTRADOS = [
        (e["nome"], {alg: imagehash.hex_to_hash(e["hashes"][alg]) for alg in ALGORITMOS})
        for e in registradas
    ]

def avaliar_imagem(dados):
    frames = []
    with Image.open(BytesIO(dados)) as img:
        total = max(1, getattr(img, "n_frames", 1))
        for i in sorted({0, total // 3, (total * 2) // 3, total - 1}):
            try:
                img.seek(i)
            except EOFError:
                break
            rgb = img.convert("RGB")
            frames.append({
                "average": imagehash.average_hash(rgb),
                "phash": imagehash.phash(rgb),
                "dhash": imagehash.dhash(rgb),
            })

    registradas = HASHES_REGISTRADOS
    menor = None
    for hashes in frames:
        liso = eh_hash_liso(hashes)
        for nome, alvo in registradas:
            dist = max(int(hashes[a] - alvo[a]) for a in ALGORITMOS)
            if menor is None or dist < menor[0]:
                menor = (dist, nome)
            if dist == 0 or (dist <= IMAGEM_TOLERANCIA and not liso):
                return frames, (nome, "average + phash + dhash", dist), (dist, nome)
        for _, alvo in HASHES_FIXOS:
            dist, alg = min((int(hashes[a] - alvo), a) for a in ALGORITMOS)
            if menor is None or dist < menor[0]:
                menor = (dist, "lista")
            if dist == 0 or (dist <= IMAGEM_TOLERANCIA_FIXOS and not liso):
                return frames, ("lista", alg, dist), (dist, "lista")
    return frames, None, menor

def eh_hash_liso(hashes):
    def bits(alg):
        return bin(int(str(hashes[alg]), 16)).count("1")
    return not (4 <= bits("average") <= 60 and 4 <= bits("dhash") <= 60 and bits("phash") >= 16)

def limpar_nome(nome):
    nome = re.sub(r'[^\w\s\-.()]', '', nome or '')
    return re.sub(r'\s+', ' ', nome).strip()[:50]

def proximo_nome_livre(usados):
    n = 1
    while f"imagem-{n}" in usados:
        n += 1
    return f"imagem-{n}"

REGISTRO_RE = re.compile(
    r"Imagem bloqueada\*\* — (?P<nome>[^\n]*)\n"
    r"`average` `(?P<average>[0-9a-f]{16})`\n"
    r"`phash` `(?P<phash>[0-9a-f]{16})`\n"
    r"`dhash` `(?P<dhash>[0-9a-f]{16})`\n"
    r"👤 Por: <@(?P<por>\d+)> • <t:(?P<quando>\d+):f>"
)

def montar_registro(nome, hashes_hex, user_id, quando):
    return (
        f"🚫 **Imagem bloqueada** — {nome}\n"
        f"`average` `{hashes_hex['average']}`\n"
        f"`phash` `{hashes_hex['phash']}`\n"
        f"`dhash` `{hashes_hex['dhash']}`\n"
        f"👤 Por: <@{user_id}> • <t:{int(quando)}:f>\n"
        f"-# Não apague esta mensagem: é ela que guarda a lista. Para desbloquear, use /desbloquear_imagem."
    )

def ler_registro(texto):
    m = REGISTRO_RE.search(texto or "")
    if not m:
        return None
    return {
        "nome": m.group("nome").strip(),
        "hashes": {alg: m.group(alg) for alg in ALGORITMOS},
        "por": int(m.group("por")),
        "quando": int(m.group("quando")),
    }

WARN_RE = re.compile(
    r"Warn\*\* — <@(?P<alvo>\d+)> • por <@(?P<staff>\d+)> • <t:(?P<quando>\d+):f>\n"
    r"Motivo: (?P<motivo>.*)",
    re.DOTALL
)

def montar_warn(alvo_id, staff_id, quando, motivo):
    return f"⚠️ **Warn** — <@{alvo_id}> • por <@{staff_id}> • <t:{int(quando)}:f>\nMotivo: {motivo}"

def ler_warn(texto):
    m = WARN_RE.search(texto or "")
    if not m:
        return None
    return {
        "alvo": int(m.group("alvo")), "staff": int(m.group("staff")),
        "quando": int(m.group("quando")), "motivo": m.group("motivo").strip(),
    }

def nome_seguro(nome):
    base, ext = os.path.splitext(nome or "")
    ext = ext.lower() if ext.lower() in EXT_IMAGEM else ".png"
    base = re.sub(r'[^A-Za-z0-9_-]', '_', base)[:40] or "imagem"
    return base + ext

def coletar_fontes_imagem(message, so_embeds=False):
    fontes = []
    if not so_embeds:
        anexos = list(message.attachments)
        for snap in (getattr(message, "message_snapshots", None) or []):
            anexos.extend(getattr(snap, "attachments", None) or [])
        for a in anexos:
            tipo = (a.content_type or "").lower()
            if tipo.startswith("image/") or a.filename.lower().endswith(EXT_IMAGEM):
                fontes.append((a.url, a.filename, a))
        for url in URL_REGEX.findall(message.content or ""):
            url = url.rstrip(".,;:!?)]}")
            try:
                caminho = urlparse(url).path
            except ValueError:
                continue
            if caminho.lower().endswith(EXT_IMAGEM):
                fontes.append((url, os.path.basename(caminho), None))
    for emb in message.embeds:
        for midia in (emb.image, emb.thumbnail):
            url = getattr(midia, "proxy_url", None) or getattr(midia, "url", None)
            if url:
                fontes.append((url, "previa.png", None))
    unicas, vistas = [], set()
    for fonte in fontes:
        if fonte[0] not in vistas:
            vistas.add(fonte[0])
            unicas.append(fonte)
    return unicas[:10]

# ==================== BANCO DE DADOS (XP, sorteios, AFK, cargos) ====================
class Banco:
    def __init__(self):
        self.dados = self.vazio()
        self.sujo = False
        self.msg_id = None
        self.trava = None

    @staticmethod
    def vazio():
        return {"xp": {}, "sorteios": {}, "afk": {}, "cargos_salvos": {}, "cargos_fixos": [], "cargos_temp": {}}

    def _completar(self):
        if not isinstance(self.dados, dict):
            self.dados = self.vazio()
        for chave, valor in self.vazio().items():
            self.dados.setdefault(chave, valor)

    async def carregar(self, guild):
        self.trava = asyncio.Lock()
        canal = await obter_canal_privado(guild, NOME_CANAL_DADOS, TOPICO_DADOS)
        lido = False
        if canal:
            for tentativa in range(3):
                try:
                    async for msg in canal.history(limit=100):
                        if msg.author.id != bot.user.id:
                            continue
                        anexo = next((a for a in msg.attachments if a.filename == NOME_ARQUIVO_DADOS), None)
                        if anexo is None:
                            continue
                        self.dados = json.loads((await anexo.read()).decode("utf-8"))
                        self.msg_id = msg.id
                        lido = True
                        break
                    break
                except ValueError as e:
                    print(f"[ERRO] O arquivo do banco no canal #{NOME_CANAL_DADOS} está corrompido: {e!r}")
                    return False
                except (discord.HTTPException, aiohttp.ClientError, asyncio.TimeoutError) as e:
                    print(f"[Aviso] Falha ao ler o banco (tentativa {tentativa + 1}/3): {e!r}")
                    await asyncio.sleep(3)
            else:
                return False
        if not lido and os.path.exists(ARQUIVO_LOCAL):
            try:
                with open(ARQUIVO_LOCAL, "r", encoding="utf-8") as f:
                    self.dados = json.load(f)
                lido = True
                self.sujo = True
            except Exception as e:
                print(f"[Aviso] Não consegui ler {ARQUIVO_LOCAL}: {e!r}")
        self._completar()
        print(f"[Banco] {'Carregado' if lido else 'Começando vazio'}: {len(self.dados['xp'])} membro(s) com XP, "
              f"{len(self.dados['sorteios'])} sorteio(s), {len(self.dados['afk'])} AFK.")
        return True

    async def salvar(self, guild=None):
        if self.trava is None:
            self.trava = asyncio.Lock()
        async with self.trava:
            self.sujo = False
            texto = json.dumps(self.dados, ensure_ascii=False, separators=(",", ":"))
            try:
                with open(ARQUIVO_LOCAL, "w", encoding="utf-8") as f:
                    f.write(texto)
            except OSError:
                pass
            guild = guild or bot.get_guild(GUILD_ID)
            if guild is None:
                return

            def novo_arquivo():
                return discord.File(BytesIO(texto.encode("utf-8")), filename=NOME_ARQUIVO_DADOS)

            try:
                canal = await obter_canal_privado(guild, NOME_CANAL_DADOS, TOPICO_DADOS, criar=True)
                if self.msg_id:
                    try:
                        await canal.get_partial_message(self.msg_id).edit(attachments=[novo_arquivo()])
                        return
                    except discord.NotFound:
                        self.msg_id = None
                msg = await canal.send(
                    "💾 **Banco de dados do bot** — NÃO apague esta mensagem (é ela que guarda XP, sorteios, AFK e cargos salvos).",
                    file=novo_arquivo()
                )
                self.msg_id = msg.id
            except Exception as e:
                self.sujo = True
                print(f"[Aviso] Não consegui salvar o banco no Discord (tento de novo em 2 min): {e!r}")

# ==================== ESTRUTURA DO BOT ====================
class MeuBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(command_prefix=("!", "?"), intents=intents, help_command=None, max_messages=5000)

        self.sessao_http = None
        self.trava_registro = None
        self.imagens_registradas = {}
        self.warns = defaultdict(list)
        self.registros_carregados = False
        self.banco = Banco()
        self.banco_carregado = False

        self.canais_log = {}
        self.travas_log = {}
        self.falha_log = {}
        self.ignorar_delete = set()
        self.silenciar_saida = set()

        self.hist_msgs = defaultdict(deque)
        self.pontos = defaultdict(deque)
        self.punindo = set()
        self.banindo = set()

        self.entradas_recentes = deque()
        self.raid_ate = 0.0
        self.raid_expulsos = 0

        self.nuke_hist = defaultdict(deque)
        self.nuke_punidos = {}

        self.lock_estado = {}

        self.convites = {}
        self.xp_cooldown = {}

    async def setup_hook(self):
        self.sessao_http = aiohttp.ClientSession()
        self.trava_registro = asyncio.Lock()
        self.add_view(ViewVerificar())
        self.add_view(ViewBooster())
        self.add_dynamic_items(BotaoCargo)
        manutencao.start()
        salvar_banco.start()
        loop_sorteios.start()
        try:
            await self.tree.sync(guild=GUILD_OBJ)
            await self.tree.sync()
        except discord.HTTPException as e:
            print(f"[ERRO] Não consegui sincronizar os comandos: {e}")

    async def close(self):
        try:
            if self.banco_carregado and self.banco.sujo:
                await self.banco.salvar()
        except Exception as e:
            print(f"[Aviso] Não consegui salvar o banco ao desligar: {e!r}")
        if self.sessao_http:
            await self.sessao_http.close()
        await super().close()

bot = MeuBot()
GUILD_OBJ = discord.Object(id=GUILD_ID)

def comando(**kwargs):
    return bot.tree.command(guild=GUILD_OBJ, **kwargs)

def exige(**perms):
    def deco(func):
        func = app_commands.checks.has_permissions(**perms)(func)
        func = app_commands.default_permissions(**perms)(func)
        return func
    return deco

def exige_exec(**perms):
    def deco(func):
        return app_commands.checks.has_permissions(**perms)(func)
    return deco

sorteio_grupo = app_commands.Group(
    name="sorteio", description="Sorteios com reação 🎉", guild_only=True,
    default_permissions=discord.Permissions(manage_guild=True)
)
bot.tree.add_command(sorteio_grupo, guild=GUILD_OBJ)

# ==================== FUNÇÕES AUXILIARES ====================
class Anonimo:
    display_avatar = None

    def __init__(self, uid):
        self.id = int(uid)
        self.name = str(uid)
        self.mention = f"<@{uid}>"

def eh_confiavel(guild, uid):
    return uid == bot.user.id or uid == guild.owner_id or uid in WHITELIST_IDS

def eh_staff(membro):
    if not isinstance(membro, discord.Member):
        return False
    if eh_confiavel(membro.guild, membro.id):
        return True
    p = membro.guild_permissions
    if p.administrator or p.manage_guild or p.manage_messages or p.moderate_members or p.kick_members or p.ban_members:
        return True
    if CARGO_STAFF and membro.get_role(CARGO_STAFF):
        return True
    return any(membro.get_role(i) for i in CARGOS_STAFF_EXTRA)

def canal_ignorado(canal):
    if canal is None:
        return False
    if canal.id in CANAIS_IGNORADOS:
        return True
    cat_id = getattr(canal, "category_id", None)
    return cat_id in CATEGORIAS_IGNORADAS

def eh_novato(membro):
    entrou = getattr(membro, "joined_at", None)
    if not entrou:
        return False
    return (discord.utils.utcnow() - entrou).total_seconds() < NOVATO_SEM_LINKS_MIN * 60

def formatar_duracao(minutos):
    minutos = int(minutos)
    if minutos < 60:
        return f"{minutos} min"
    if minutos < 1440:
        h, m = divmod(minutos, 60)
        return f"{h}h" + (f"{m}min" if m else "")
    d, resto = divmod(minutos, 1440)
    h = resto // 60
    return f"{d} dia(s)" + (f" e {h}h" if h else "")

def rodape(embed, guild):
    embed.set_footer(text=f"Segurança Ativa {NOME_SERVIDOR}", icon_url=guild.icon.url if guild.icon else None)
    return embed

def avatar_de(usuario):
    asset = getattr(usuario, "display_avatar", None)
    return asset.url if asset else None

def raid_ativo():
    return time.monotonic() < bot.raid_ate

def cargo_seguro(guild, cargo):
    if cargo is None or cargo.is_default() or cargo.managed:
        return False
    if cargo >= guild.me.top_role:
        return False
    return not any(getattr(cargo.permissions, p, False) for p in PERMS_PERIGOSAS)

async def buscar_usuario(uid):
    if not uid:
        return None
    usuario = bot.get_user(uid)
    if usuario:
        return usuario
    try:
        return await bot.fetch_user(uid)
    except discord.HTTPException:
        return Anonimo(uid)

def marcar_ignorar(msg_id):
    if len(bot.ignorar_delete) > 5000:
        bot.ignorar_delete.clear()
    bot.ignorar_delete.add(msg_id)

async def apagar_mensagens(guild, refs):
    por_canal = defaultdict(list)
    for canal_id, msg_id in refs:
        por_canal[canal_id].append(msg_id)
        marcar_ignorar(msg_id)
    for canal_id, ids in por_canal.items():
        canal = guild.get_channel_or_thread(canal_id)
        if canal is None:
            continue
        try:
            if len(ids) == 1:
                await canal.get_partial_message(ids[0]).delete()
            else:
                await canal.delete_messages([discord.Object(id=i) for i in ids])
        except discord.HTTPException:
            for i in ids:
                try:
                    await canal.get_partial_message(i).delete()
                except discord.HTTPException:
                    pass

async def avisar_canal(canal, texto):
    if not AVISAR_NO_CANAL:
        return
    try:
        await canal.send(texto, delete_after=10, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass

# ==================== XP / NÍVEIS ====================
def calcular_nivel(xp):
    nivel = 0
    gasto = 0
    while True:
        necessario = 100 + nivel * 50
        if xp < gasto + necessario:
            return nivel, xp - gasto, necessario
        gasto += necessario
        nivel += 1

async def dar_xp(message):
    if not XP_ATIVADO or not bot.banco_carregado:
        return
    if message.channel.id in CANAIS_SEM_XP:
        return
    uid = str(message.author.id)
    agora = time.monotonic()
    if agora - bot.xp_cooldown.get(uid, -10000.0) < XP_COOLDOWN_SEG:
        return
    bot.xp_cooldown[uid] = agora
    ganho = random.randint(*XP_POR_MENSAGEM)
    xp_dict = bot.banco.dados["xp"]
    atual = xp_dict.get(uid, [0])[0]
    nivel_antes = calcular_nivel(atual)[0]
    novo = atual + ganho
    xp_dict[uid] = [novo]
    bot.banco.sujo = True
    nivel_depois = calcular_nivel(novo)[0]
    if nivel_depois > nivel_antes and nivel_depois in RECOMPENSAS_NIVEL:
        guild = message.guild
        cargo = guild.get_role(RECOMPENSAS_NIVEL[nivel_depois])
        if cargo and cargo_seguro(guild, cargo):
            try:
                if SO_MAIOR_CARGO_NIVEL:
                    antigos = [guild.get_role(cid) for nv, cid in RECOMPENSAS_NIVEL.items() if nv < nivel_depois]
                    antigos = [r for r in antigos if r and r in message.author.roles]
                    if antigos:
                        await message.author.remove_roles(*antigos, reason="Subiu de nível")
                await message.author.add_roles(cargo, reason=f"Chegou ao nível {nivel_depois}")
            except discord.HTTPException:
                pass

# ==================== ACHAR CANAIS E CATEGORIAS ====================
def achar_canal_por_nome(guild, nomes, publico=False):
    if isinstance(nomes, str):
        nomes = (nomes,)
    candidatos = guild.text_channels
    if publico:
        escondidos = ids_canais_log()
        candidatos = [c for c in candidatos
                      if c.id not in escondidos and c.permissions_for(guild.default_role).view_channel]
    for nome in nomes:
        for canal in candidatos:
            if canal.name == nome:
                return canal
    for nome in nomes:
        for canal in candidatos:
            if nome in canal.name.lower():
                return canal
    return None

def achar_canal_texto(guild, id_config, nomes=(), publico=False):
    canal = guild.get_channel(id_config) if id_config else None
    if canal is None and nomes:
        canal = achar_canal_por_nome(guild, nomes, publico)
    return canal if isinstance(canal, discord.TextChannel) else None

def achar_categoria(guild, nome):
    nome = nome.lower()
    for c in guild.categories:
        if c.name.lower() == nome:
            return c
    for c in guild.categories:
        if nome in c.name.lower():
            return c
    return None

def cargos_staff_config(guild):
    ids = set(CARGOS_STAFF_EXTRA)
    if CARGO_STAFF:
        ids.add(CARGO_STAFF)
    return [r for r in (guild.get_role(i) for i in ids) if r]

async def obter_categoria(guild, nome):
    categoria = achar_categoria(guild, nome)
    if categoria:
        return categoria
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True,
                                              embed_links=True, attach_files=True, read_message_history=True),
    }
    for cargo in cargos_staff_config(guild):
        overwrites[cargo] = discord.PermissionOverwrite(view_channel=True, send_messages=False, read_message_history=True)
    return await guild.create_category(nome, overwrites=overwrites, reason="Categoria criada pelo bot de segurança")

async def obter_canal_privado(guild, nome, topico, criar=False, categoria=None):
    canal = discord.utils.get(guild.text_channels, name=nome)
    if canal or not criar:
        return canal
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, embed_links=True, attach_files=True, read_message_history=True
        ),
    }
    for cargo in cargos_staff_config(guild):
        overwrites[cargo] = discord.PermissionOverwrite(view_channel=True, send_messages=False, read_message_history=True)
    if categoria is None:
        ref = guild.get_channel(CANAL_BAN) if CANAL_BAN else None
        categoria = getattr(ref, "category", None)
    return await guild.create_text_channel(
        nome, overwrites=overwrites, category=categoria, topic=topico[:1000],
        reason="Canal privado do bot de segurança"
    )

# ==================== CANAIS DE LOG ====================
def achar_canal_log(guild, tipo):
    id_config, nome, _, _ = CANAIS_LOG[tipo]
    canal = guild.get_channel(id_config) if id_config else None
    if canal is None:
        canal = achar_canal_por_nome(guild, nome)
    return canal

async def criar_canal_log(guild, tipo):
    id_config, nome, categoria_nome, descricao = CANAIS_LOG[tipo]
    if id_config:
        print(f"[Aviso] Não achei o canal de log '{tipo}' (ID {id_config}). Vou usar/criar #{nome}.")
    try:
        categoria = await obter_categoria(guild, categoria_nome)
        return await obter_canal_privado(guild, nome, descricao, criar=True, categoria=categoria)
    except discord.HTTPException as e:
        print(f"[Aviso] Não consegui achar/criar o canal de log '{tipo}': {e}")
        return None

async def obter_canal_log(guild, tipo, criar=None):
    em_uso = bot.canais_log.get(tipo)
    if em_uso:
        canal = guild.get_channel(em_uso)
        if canal:
            return canal
    canal = achar_canal_log(guild, tipo)
    if canal is None:
        criar = LOGS_AUTO_CRIAR if criar is None else criar
        if not criar:
            return None
        if time.monotonic() - bot.falha_log.get(tipo, -10000.0) < 300:
            return None
        async with bot.travas_log.setdefault(tipo, asyncio.Lock()):
            canal = achar_canal_log(guild, tipo)
            if canal is None:
                canal = await criar_canal_log(guild, tipo)
        if canal is None:
            bot.falha_log[tipo] = time.monotonic()
            return None
    bot.canais_log[tipo] = canal.id
    return canal

async def enviar_log(guild, tipo, titulo, descricao="", campos=None, cor=COR, usuario=None, arquivo=None, canal=None):
    canal = canal or await obter_canal_log(guild, tipo)
    if canal is None:
        return None
    embed = discord.Embed(
        title=cortar(titulo, 250), description=cortar(descricao, 4000) or None,
        color=cor, timestamp=discord.utils.utcnow()
    )
    if usuario is not None:
        nome_exibido = getattr(usuario, "display_name", None) or usuario.name
        embed.set_author(name=f"{nome_exibido} ({usuario.id})", icon_url=avatar_de(usuario))
    for nome, valor, inline in (campos or []):
        embed.add_field(name=cortar(nome, 250), value=cortar(valor, 1000) or "—", inline=inline)
    rodape(embed, guild)
    try:
        return await canal.send(embed=embed, file=arquivo, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"[Aviso] Não consegui enviar o log '{tipo}': {e}")
        return None

async def log_punicao(guild, user, staff, acao, motivo, prova_url=None, prova_arquivo=None, prova_texto=None, tipo="ban"):
    canal = await obter_canal_log(guild, tipo)
    if not canal:
        return
    icone = "🔨" if tipo == "ban" else "🔇"
    embed = discord.Embed(title=f"{icone} {NOME_SERVIDOR} - Punição Aplicada", color=COR, timestamp=discord.utils.utcnow())
    if getattr(user, "display_avatar", None):
        embed.set_thumbnail(url=user.display_avatar.url)
    descricao = (
        f"👤 **Usuário:** {user.mention}\n"
        f"📛 **Nick:** `{user.name}`\n"
        f"🆔 **ID:** `{user.id}`\n"
        f"🛡️ **Staff:** {staff.mention}\n"
        f"🚨 **Ação:** `{acao}`\n"
        f"📄 **Motivo:** {str(motivo)[:900]}\n"
    )
    if prova_texto:
        descricao += f"\n**Mensagem:**\n```{prova_texto[:500].replace('```', '')}```"
    embed.description = descricao

    arquivo = None
    if prova_arquivo:
        dados, nome = prova_arquivo
        arquivo = discord.File(BytesIO(dados), filename=nome)
        embed.set_image(url=f"attachment://{nome}")
    elif prova_url:
        embed.set_image(url=prova_url)
    rodape(embed, guild)
    try:
        if arquivo:
            await canal.send(embed=embed, file=arquivo)
        else:
            await canal.send(embed=embed)
    except discord.HTTPException as e:
        if not arquivo:
            return
        if prova_url:
            embed.set_image(url=prova_url)
        else:
            embed.remove_image()
        try:
            await canal.send(embed=embed)
        except discord.HTTPException as e2:
            print(f"[Aviso] Não consegui enviar o log de punição: {e2}")

async def enviar_alerta(guild, titulo, descricao):
    await enviar_log(guild, "ban", titulo, descricao[:4000])

async def alertar_dono(guild, titulo, texto):
    try:
        dono = guild.owner or await guild.fetch_member(guild.owner_id)
        await dono.send(f"**{titulo}**\n{texto}"[:1900])
    except Exception:
        pass

async def log_falha_punicao(guild, alvo, motivo, erro, verbo="banir"):
    await enviar_alerta(
        guild,
        f"⚠️ {NOME_SERVIDOR} - Falha ao {verbo.capitalize()}",
        f"👤 **Usuário:** {alvo.mention} (`{alvo.id}`)\n"
        f"📄 **Motivo:** {motivo}\n"
        f"❌ **Erro:** `{type(erro).__name__}`"
    )

def ids_canais_log():
    return set(bot.canais_log.values())

async def log_mensagem_apagada(guild, msg):
    if msg is None or msg.author.bot:
        return
    if msg.id in bot.ignorar_delete:
        bot.ignorar_delete.discard(msg.id)
        return
    if msg.channel.id in ids_canais_log():
        return
    campos = [("📍 Canal", msg.channel.mention, True), ("👤 Autor", msg.author.mention, True)]
    if msg.attachments:
        campos.append(("📎 Anexos", "\n".join(a.filename for a in msg.attachments[:10]), False))
    descricao = bloco(msg.content, 1500) if msg.content else "_(mensagem sem texto)_"
    await enviar_log(guild, "mensagens", "🗑️ Mensagem apagada", descricao, campos, cor=COR, usuario=msg.author)

async def log_mensagem_editada(antes, depois):
    if depois.author.bot or not antes.content or antes.content == depois.content:
        return
    if depois.channel.id in ids_canais_log():
        return
    campos = [
        ("📍 Canal", depois.channel.mention, True),
        ("👤 Autor", depois.author.mention, True),
        ("🔗 Ir para a mensagem", f"[clique aqui]({depois.jump_url})", True),
    ]
    descricao = f"**Antes:**\n{bloco(antes.content, 900)}\n**Depois:**\n{bloco(depois.content, 900)}"
    await enviar_log(depois.guild, "mensagens", "✏️ Mensagem editada", descricao, campos, cor=COR_AMARELA, usuario=depois.author)

async def log_apagadas_em_massa(guild, canal_id, mensagens_cache, total):
    if canal_id in ids_canais_log():
        return
    linhas = [
        f"[{m.created_at:%d/%m/%Y %H:%M:%S}] {m.author} ({m.author.id}): {m.content}"
        for m in sorted(mensagens_cache, key=lambda m: m.created_at)
    ]
    arquivo = discord.File(BytesIO("\n".join(linhas).encode("utf-8")), filename="mensagens_apagadas.txt") if linhas else None
    descricao = f"📍 **Canal:** <#{canal_id}>\n🗑️ **Mensagens apagadas:** {total}\n💾 **Guardadas no arquivo:** {len(linhas)}"
    await enviar_log(guild, "mensagens", "🧹 Mensagens apagadas em massa", descricao, cor=COR, arquivo=arquivo)

async def log_entrada(membro, convite=None):
    guild = membro.guild
    idade = (discord.utils.utcnow() - membro.created_at).days
    descricao = (
        f"👤 {membro.mention} (`{membro.id}`)\n"
        f"📅 Conta criada {discord.utils.format_dt(membro.created_at, 'R')} ({idade} dia(s))\n"
        f"👥 Membro nº **{guild.member_count}**"
    )
    if convite:
        autor = convite.get("autor")
        quem = f" de {autor.mention}" if autor else ""
        usos = convite.get("usos")
        usos_txt = f" ({usos} uso(s))" if usos is not None else ""
        descricao += f"\n📩 Convite `{convite['codigo']}`{quem}{usos_txt}"
    if idade < 7:
        descricao += "\n⚠️ **Conta muito nova!**"
    await enviar_log(guild, "geral", "📥 Membro entrou", descricao, cor=COR_VERDE, usuario=membro)

async def log_saida(membro):
    guild = membro.guild
    cargos = [r.mention for r in membro.roles if not r.is_default()][:15]
    descricao = f"👤 {membro.mention} (`{membro.id}`)"
    if membro.joined_at:
        descricao += f"\n📅 Entrou {discord.utils.format_dt(membro.joined_at, 'R')}"
    descricao += f"\n👥 Agora são **{guild.member_count}** membros"
    if cargos:
        descricao += "\n🏷️ Cargos: " + ", ".join(cargos)
    await enviar_log(guild, "geral", "📤 Membro saiu", descricao, cor=COR, usuario=membro)

async def log_apelido(antes, depois):
    if antes.nick == depois.nick:
        return
    campos = [
        ("Antes", antes.nick or "_(sem apelido)_", True),
        ("Depois", depois.nick or "_(sem apelido)_", True),
    ]
    await enviar_log(depois.guild, "membros", "📝 Apelido alterado", f"👤 {depois.mention}", campos, cor=COR_AMARELA, usuario=depois)

async def log_usuario(antes, depois):
    guild = bot.get_guild(GUILD_ID)
    membro = guild.get_member(depois.id) if guild else None
    if membro is None:
        return
    campos = []
    if antes.name != depois.name:
        campos.append(("Nome de usuário", f"`{antes.name}` ➜ `{depois.name}`", False))
    if getattr(antes, "global_name", None) != getattr(depois, "global_name", None):
        campos.append(("Nome de exibição", f"`{antes.global_name}` ➜ `{depois.global_name}`", False))
    if antes.avatar != depois.avatar:
        campos.append(("Foto de perfil", "Trocou a foto de perfil.", False))
    if campos:
        await enviar_log(guild, "membros", "👤 Perfil alterado", membro.mention, campos, cor=COR_AMARELA, usuario=membro)

async def log_voz(membro, antes, depois):
    if antes.channel == depois.channel:
        return
    if antes.channel is None:
        titulo, cor = "🔊 Entrou em canal de voz", COR_VERDE
        descricao = f"{membro.mention} entrou em {depois.channel.mention}"
    elif depois.channel is None:
        titulo, cor = "🔇 Saiu do canal de voz", COR
        descricao = f"{membro.mention} saiu de {antes.channel.mention}"
    else:
        titulo, cor = "🔀 Trocou de canal de voz", COR_AMARELA
        descricao = f"{membro.mention}: {antes.channel.mention} ➜ {depois.channel.mention}"
    await enviar_log(membro.guild, "voz", titulo, descricao, cor=cor, usuario=membro)

CHAVES_RUIDO = {"position", "id", "type"}

def descrever_mudancas(entry, limite=10):
    try:
        antes, depois = dict(entry.before), dict(entry.after)
    except Exception:
        return ""
    linhas = []
    for chave in list(dict.fromkeys(list(depois) + list(antes))):
        if chave in CHAVES_RUIDO:
            continue
        a, d = antes.get(chave), depois.get(chave)
        if a == d:
            continue
        if isinstance(a, discord.Permissions) or isinstance(d, discord.Permissions):
            pa = dict(a) if a is not None else {}
            pd = dict(d) if d is not None else {}
            ganhou = [p for p, v in pd.items() if v and not pa.get(p)]
            perdeu = [p for p, v in pa.items() if v and not pd.get(p)]
            if ganhou:
                linhas.append("➕ Permissões: " + ", ".join(ganhou))
            if perdeu:
                linhas.append("➖ Permissões: " + ", ".join(perdeu))
            continue
        if chave == "overwrites":
            linhas.append("🔐 Permissões do canal alteradas")
            continue
        linhas.append(f"**{chave}:** `{cortar(a, 60)}` ➜ `{cortar(d, 60)}`")
    return "\n".join(linhas[:limite])

def nome_do_alvo(entry):
    for lado in (entry.after, entry.before):
        nome = getattr(lado, "name", None)
        if nome:
            return nome
    return "?"

async def log_auditoria(entry):
    guild = entry.guild
    if entry.user_id == bot.user.id:
        return
    A = discord.AuditLogAction
    acao = entry.action
    quem = f"<@{entry.user_id}>" if entry.user_id else "desconhecido"
    nome = nome_do_alvo(entry)
    tipo, cor = "servidor", COR_AMARELA

    if acao is A.channel_create:
        titulo, cor, descricao = "📁 Canal criado", COR_VERDE, f"Canal: <#{entry.target_id}> (`{nome}`)"
    elif acao is A.channel_delete:
        titulo, cor, descricao = "🗑️ Canal apagado", COR, f"Canal: `{nome}` (`{entry.target_id}`)"
    elif acao is A.channel_update:
        titulo, descricao = "🛠️ Canal editado", f"Canal: <#{entry.target_id}>\n{descrever_mudancas(entry)}"
    elif acao is A.role_create:
        titulo, cor, descricao = "🏷️ Cargo criado", COR_VERDE, f"Cargo: <@&{entry.target_id}> (`{nome}`)"
    elif acao is A.role_delete:
        titulo, cor, descricao = "🗑️ Cargo apagado", COR, f"Cargo: `{nome}` (`{entry.target_id}`)"
    elif acao is A.role_update:
        titulo, descricao = "🛠️ Cargo editado", f"Cargo: <@&{entry.target_id}>\n{descrever_mudancas(entry)}"
    elif acao in (A.emoji_create, A.emoji_delete, A.emoji_update):
        rotulo = {A.emoji_create: "criado", A.emoji_delete: "apagado", A.emoji_update: "editado"}[acao]
        titulo, descricao = f"😀 Emoji {rotulo}", f"Emoji: `{nome}`"
        cor = COR_VERDE if acao is A.emoji_create else (COR if acao is A.emoji_delete else COR_AMARELA)
    elif acao in (A.webhook_create, A.webhook_delete):
        criado = acao is A.webhook_create
        titulo, cor = ("🪝 Webhook criado" if criado else "🪝 Webhook apagado"), (COR_VERDE if criado else COR)
        descricao = f"Webhook: `{nome}`"
    elif acao in (A.invite_create, A.invite_delete):
        codigo = getattr(entry.after, "code", None) or getattr(entry.before, "code", None) or "?"
        criado = acao is A.invite_create
        titulo, cor = ("🔗 Convite criado" if criado else "🔗 Convite apagado"), (COR_VERDE if criado else COR)
        descricao = f"Convite: `{codigo}`"
    elif acao is A.guild_update:
        titulo, descricao = "⚙️ Servidor editado", descrever_mudancas(entry)
    elif acao is A.member_role_update:
        tipo = "membros"
        titulo = "🏷️ Cargos de membro alterados"
        descricao = f"Membro: <@{entry.target_id}>"
        adicionados = [f"<@&{r.id}>" for r in (getattr(entry.after, "roles", None) or [])]
        removidos = [f"<@&{r.id}>" for r in (getattr(entry.before, "roles", None) or [])]
        if adicionados:
            descricao += "\n➕ Adicionou: " + ", ".join(adicionados)
        if removidos:
            descricao += "\n➖ Removeu: " + ", ".join(removidos)
    else:
        return

    descricao += f"\n👮 **Por:** {quem}"
    if entry.reason:
        descricao += f"\n📄 **Motivo:** {entry.reason}"
    await enviar_log(guild, tipo, titulo, descricao, cor=cor)

async def log_comando(interaction, command):
    if interaction.guild is None or interaction.guild.id != GUILD_ID:
        return
    raiz = command.qualified_name.split()[0]
    if raiz in COMANDOS_SEM_LOG:
        return
    try:
        params = ", ".join(f"{k}={cortar(v, 40)}" for k, v in list(vars(interaction.namespace).items())[:6])
    except Exception:
        params = ""
    descricao = f"👤 {interaction.user.mention} usou `/{command.qualified_name}`"
    if interaction.channel is not None:
        descricao += f"\n📍 {interaction.channel.mention}"
    if params:
        descricao += f"\n⚙️ `{cortar(params, 300)}`"
    await enviar_log(interaction.guild, "geral", "⌨️ Comando usado", descricao, usuario=interaction.user)

# ==================== PUNIÇÕES ====================
def bot_pode_punir(guild, alvo):
    if alvo.id == guild.owner_id:
        return False
    if isinstance(alvo, discord.Member) and alvo.top_role >= guild.me.top_role:
        return False
    return True

async def executar_banimento(guild, alvo, staff, motivo, acao_log, prova_url=None, prova_arquivo=None,
                             apagar_segundos=0, prova_texto=None):
    if alvo.id in bot.banindo:
        return True
    bot.banindo.add(alvo.id)
    try:
        if not bot_pode_punir(guild, alvo):
            await log_falha_punicao(guild, alvo, motivo, PermissionError("hierarquia de cargos"), "banir")
            return False
        carta_dm = (
            f"**{NOME_SERVIDOR} | Aviso de Banimento**\n\n"
            f"Caro(a) {alvo.mention},\n\n"
            f"Você foi banido(a) por violar as nossas regras.\n\n"
            f"**Motivo:** {motivo}\n\n"
            f"*Atenciosamente,*\n"
            f"**Equipe de Moderação - {NOME_SERVIDOR}**"
        )
        try:
            await alvo.send(carta_dm)
        except Exception:
            pass
        try:
            kwargs = {"reason": f"{staff.name} | {motivo}"[:480]}
            if apagar_segundos:
                kwargs["delete_message_seconds"] = min(int(apagar_segundos), 604800)
            bot.silenciar_saida.add(alvo.id)
            try:
                await guild.ban(alvo, **kwargs)
            except TypeError:
                kwargs.pop("delete_message_seconds", None)
                await guild.ban(alvo, **kwargs)
        except Exception as e:
            bot.silenciar_saida.discard(alvo.id)
            await log_falha_punicao(guild, alvo, motivo, e, "banir")
            return False
        try:
            await log_punicao(guild, alvo, staff, acao_log, motivo, prova_url, prova_arquivo, prova_texto)
        except Exception:
            pass
        return True
    finally:
        bot.banindo.discard(alvo.id)

async def executar_expulsao(guild, alvo, staff, motivo, acao_log, dm=True,
                            prova_url=None, prova_arquivo=None, prova_texto=None):
    if alvo.id in bot.banindo:
        return True
    bot.banindo.add(alvo.id)
    try:
        if not bot_pode_punir(guild, alvo):
            await log_falha_punicao(guild, alvo, motivo, PermissionError("hierarquia de cargos"), "expulsar")
            return False
        if dm:
            try:
                await alvo.send(f"**{NOME_SERVIDOR}** — você foi expulso(a).\n**Motivo:** {motivo}")
            except Exception:
                pass
        bot.silenciar_saida.add(alvo.id)
        try:
            await guild.kick(alvo, reason=f"{staff.name} | {motivo}"[:480])
        except discord.NotFound:
            bot.silenciar_saida.discard(alvo.id)
            return True
        except Exception as e:
            bot.silenciar_saida.discard(alvo.id)
            await log_falha_punicao(guild, alvo, motivo, e, "expulsar")
            return False
        try:
            await log_punicao(guild, alvo, staff, acao_log, motivo, prova_url, prova_arquivo, prova_texto)
        except Exception:
            pass
        return True
    finally:
        bot.banindo.discard(alvo.id)

async def aplicar_mute(guild, membro, staff, minutos, motivo, acao_log):
    minutos = max(1, min(int(minutos), 40320))
    try:
        await membro.timeout(datetime.timedelta(minutes=minutos), reason=f"{staff.name} | {motivo}"[:480])
    except Exception as e:
        print(f"[ERRO PERMISSÃO] Não foi possível silenciar {getattr(membro, 'name', membro.id)}: {e}")
        return False
    try:
        await log_punicao(guild, membro, staff, f"{acao_log} ({formatar_duracao(minutos)})", motivo, tipo="mute")
    except Exception:
        pass
    return True

async def remover_cargos(membro, motivo):
    guild = membro.guild
    alvos = [r for r in membro.roles if not r.is_default() and not r.managed and r < guild.me.top_role]
    if not alvos:
        return []
    try:
        await membro.remove_roles(*alvos, reason=motivo[:480])
        return alvos
    except discord.HTTPException:
        return []

# ==================== REGISTROS GUARDADOS NO DISCORD (IMAGENS E WARNS) ====================
async def carregar_registros(guild):
    carregadas = {}
    canal = await obter_canal_privado(guild, NOME_CANAL_REGISTRO, TOPICO_REGISTRO)
    if canal:
        try:
            async for msg in canal.history(limit=None, oldest_first=True):
                if msg.author.id != bot.user.id:
                    continue
                dados = ler_registro(msg.content)
                if dados:
                    dados.update(msg_id=msg.id, canal_id=canal.id)
                    carregadas[msg.id] = dados
        except Exception as e:
            print(f"[Aviso] Não consegui ler #{NOME_CANAL_REGISTRO}: {e}")
    bot.imagens_registradas = carregadas
    reconstruir_hashes(carregadas.values())

    warns = defaultdict(list)
    canal = await obter_canal_privado(guild, NOME_CANAL_WARNS, TOPICO_WARNS)
    if canal:
        try:
            async for msg in canal.history(limit=None, oldest_first=True):
                if msg.author.id != bot.user.id:
                    continue
                dados = ler_warn(msg.content)
                if dados:
                    dados.update(msg_id=msg.id, canal_id=canal.id)
                    warns[dados["alvo"]].append(dados)
        except Exception as e:
            print(f"[Aviso] Não consegui ler #{NOME_CANAL_WARNS}: {e}")
    bot.warns = warns

def texto_acao_imagem():
    return {
        "kick": "será **expulso(a)** automaticamente",
        "ban": "será **banido(a)** automaticamente",
        "apagar": "terá a mensagem **apagada** (sem punição)",
    }.get(IMAGEM_ACAO, "será punido(a)")

async def registrar_imagem(guild, user, dados, nome=None):
    loop = asyncio.get_running_loop()
    try:
        frames, achado, _ = await loop.run_in_executor(None, avaliar_imagem, dados)
    except Exception as e:
        return False, f"❌ Não consegui ler essa imagem: `{e}`"
    if not frames:
        return False, "❌ Não consegui calcular os hashes dessa imagem."
    if achado:
        origem, _, dist = achado
        quem = "uma imagem da lista fixa do código" if origem == "lista" else f"`{origem}`"
        return False, f"ℹ️ Essa imagem **já é bloqueada**: diferença {dist} de {quem}."
    escolhido = next((f for f in frames if not eh_hash_liso(f)), None)
    if escolhido is None:
        return False, "❌ Essa imagem tem quase nenhum detalhe."
    async with bot.trava_registro:
        if len(bot.imagens_registradas) >= LIMITE_IMAGENS_REGISTRADAS:
            return False, f"❌ Limite de {LIMITE_IMAGENS_REGISTRADAS} imagens atingido."
        usados = {e["nome"].lower() for e in bot.imagens_registradas.values()}
        nome = limpar_nome(nome) or proximo_nome_livre(usados)
        if nome.lower() in usados:
            return False, f"❌ Já existe uma imagem chamada `{nome}`."
        try:
            canal = await obter_canal_privado(guild, NOME_CANAL_REGISTRO, TOPICO_REGISTRO, criar=True)
            hashes_hex = {alg: str(escolhido[alg]) for alg in ALGORITMOS}
            quando = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
            msg = await canal.send(montar_registro(nome, hashes_hex, user.id, quando), allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException as e:
            return False, f"❌ Não consegui guardar a lista em `#{NOME_CANAL_REGISTRO}` ({type(e).__name__})."
        bot.imagens_registradas[msg.id] = {
            "nome": nome, "hashes": hashes_hex, "por": user.id, "quando": quando,
            "msg_id": msg.id, "canal_id": canal.id
        }
        reconstruir_hashes(bot.imagens_registradas.values())
    return True, f"✅ **Imagem bloqueada** como `{nome}`. Quem enviar no {NOME_SERVIDOR} {texto_acao_imagem()}."

async def remover_imagem(nome):
    async with bot.trava_registro:
        chave = (nome or "").strip().lower()
        alvos = [e for e in bot.imagens_registradas.values() if e["nome"].lower() == chave]
        if not alvos:
            return False, f"❌ Não achei nenhuma imagem bloqueada chamada `{nome}`."
        for e in alvos:
            bot.imagens_registradas.pop(e["msg_id"], None)
            try:
                canal = bot.get_channel(e["canal_id"]) or await bot.fetch_channel(e["canal_id"])
                await canal.get_partial_message(e["msg_id"]).delete()
            except Exception:
                pass
        reconstruir_hashes(bot.imagens_registradas.values())
    return True, f"✅ A imagem `{alvos[0]['nome']}` foi desbloqueada."

def esquecer_registros_apagados(ids):
    ids = set(ids)
    mudou = False
    for mid in ids:
        if bot.imagens_registradas.pop(mid, None) is not None:
            mudou = True
    if mudou:
        reconstruir_hashes(bot.imagens_registradas.values())
    for uid in list(bot.warns):
        bot.warns[uid] = [w for w in bot.warns[uid] if w.get("msg_id") not in ids]
        if not bot.warns[uid]:
            del bot.warns[uid]
    if bot.banco.msg_id in ids:
        bot.banco.msg_id = None
        bot.banco.sujo = True

def warns_ativos(uid):
    limite = time.time() - WARN_VALIDADE_DIAS * 86400
    return [w for w in bot.warns.get(uid, []) if w["quando"] >= limite]

async def registrar_warn(guild, alvo_id, staff_id, motivo):
    quando = int(time.time())
    motivo = (motivo or "").strip()[:300] or "Sem motivo especificado"
    msg_id = canal_id = None
    try:
        canal = await obter_canal_privado(guild, NOME_CANAL_WARNS, TOPICO_WARNS, criar=True)
        msg = await canal.send(montar_warn(alvo_id, staff_id, quando, motivo), allowed_mentions=discord.AllowedMentions.none())
        msg_id, canal_id = msg.id, canal.id
    except discord.HTTPException:
        pass
    warn = {"alvo": alvo_id, "staff": staff_id, "quando": quando, "motivo": motivo, "msg_id": msg_id, "canal_id": canal_id}
    bot.warns[alvo_id].append(warn)
    return warn

async def limpar_warns(uid):
    removidos = bot.warns.pop(uid, [])
    for w in removidos:
        if not w.get("msg_id"):
            continue
        try:
            canal = bot.get_channel(w["canal_id"]) or await bot.fetch_channel(w["canal_id"])
            await canal.get_partial_message(w["msg_id"]).delete()
        except Exception:
            pass
    return len(removidos)

async def escalar_warn(guild, membro, total):
    acao = WARN_ESCADA.get(total)
    if not acao:
        return ""
    tipo, minutos = acao
    motivo = f"Escalonamento automático: {total} warns"
    if tipo == "mute":
        ok = await aplicar_mute(guild, membro, bot.user, minutos, motivo, "Mute (Automático - Warns)")
        return f"\n🔇 Silenciado por {formatar_duracao(minutos)} automaticamente." if ok else ""
    if tipo == "kick":
        ok = await executar_expulsao(guild, membro, bot.user, motivo, "Expulsão (Automático - Warns)")
        return "\n👢 Expulso automaticamente." if ok else ""
    if tipo == "ban":
        ok = await executar_banimento(guild, membro, bot.user, motivo, "Ban (Automático - Warns)")
        return "\n🔨 Banido automaticamente." if ok else ""
    return ""

# ==================== ANTI-NUKE / ANTI-BOT / ANTI-ESCALADA ====================
async def contar_nuke(guild, autor_id, chave, rotulo, limite, janela, alvo_id=None):
    agora = time.monotonic()
    fila = bot.nuke_hist[(autor_id, chave)]
    fila.append((agora, alvo_id))
    while fila and agora - fila[0][0] > janela:
        fila.popleft()
    if len(fila) < limite:
        return
    ultimo = bot.nuke_punidos.get(autor_id)
    if ultimo is not None and agora - ultimo < 120:
        return
    bot.nuke_punidos[autor_id] = agora
    alvos = [a for _, a in fila if a]
    fila.clear()
    await reagir_nuke(guild, autor_id, f"{limite}+ {rotulo} em {janela}s", alvos if chave == "ban" else [])

async def contar_acao_staff(guild, staff, chave, alvo_id=None):
    if eh_confiavel(guild, staff.id):
        return
    regra = NUKE_REGRAS.get(chave)
    if regra:
        await contar_nuke(guild, staff.id, chave, regra[0], regra[1], regra[2], alvo_id)

async def reagir_nuke(guild, autor_id, motivo, desbanir=()):
    membro = guild.get_member(autor_id)
    if membro is None:
        try:
            membro = await guild.fetch_member(autor_id)
        except discord.HTTPException:
            membro = None
    resultado = "o autor não está mais no servidor"
    if membro is not None:
        razao = f"Anti-Nuke: {motivo}"
        punido = False
        if NUKE_ACAO == "ban":
            punido = await executar_banimento(guild, membro, bot.user, razao, "Ban (Anti-Nuke)")
            resultado = "banido" if punido else "⚠️ NÃO consegui banir"
        elif NUKE_ACAO == "kick":
            punido = await executar_expulsao(guild, membro, bot.user, razao, "Expulsão (Anti-Nuke)", dm=False)
            resultado = "expulso" if punido else "⚠️ NÃO consegui expulsar"
        if NUKE_ACAO == "remover_cargos" or not punido:
            removidos = await remover_cargos(membro, razao)
            resultado = f"cargos removidos: {', '.join(r.name for r in removidos) or 'nenhum'}"
    desfeitos = 0
    for uid in set(desbanir):
        try:
            await guild.unban(discord.Object(id=uid), reason="Anti-Nuke: banimento em massa revertido")
            desfeitos += 1
        except discord.HTTPException:
            pass
    texto = (
        f"👤 **Autor:** <@{autor_id}> (`{autor_id}`)\n"
        f"📄 **O que ele fez:** {motivo}\n"
        f"🛡️ **Resposta:** {resultado}\n"
        + (f"♻️ **Banimentos desfeitos:** {desfeitos}\n" if desbanir else "")
    )
    await enviar_alerta(guild, f"🚨 {NOME_SERVIDOR} - ANTI-NUKE ACIONADO", texto)
    await alertar_dono(guild, f"🚨 {NOME_SERVIDOR}: Anti-Nuke acionado", texto)

async def barrar_bot(entry):
    guild = entry.guild
    bot_id = entry.target_id
    if not bot_id or bot_id in BOTS_PERMITIDOS:
        return
    try:
        await guild.kick(discord.Object(id=bot_id), reason="Anti-Bot: adicionado por quem não é de confiança")
        resultado = "expulso"
    except discord.HTTPException:
        resultado = "⚠️ NÃO consegui expulsar"
    texto = f"🤖 **Bot:** <@{bot_id}> (`{bot_id}`)\n👤 **Adicionado por:** <@{entry.user_id}>\n🛡️ **Resposta:** {resultado}"
    await enviar_alerta(guild, f"🤖 {NOME_SERVIDOR} - Bot Barrado", texto)

async def reverter_permissoes_cargo(entry):
    antes = getattr(entry.before, "permissions", None)
    depois = getattr(entry.after, "permissions", None)
    if antes is None or depois is None:
        return False
    ganhou = [p for p in PERMS_PERIGOSAS if getattr(depois, p, False) and not getattr(antes, p, False)]
    if not ganhou:
        return False
    guild = entry.guild
    cargo = guild.get_role(entry.target_id)
    if cargo is None:
        return False
    try:
        await cargo.edit(permissions=antes, reason="Anti-Escalada")
        resultado = "desfeito"
    except discord.HTTPException:
        resultado = "⚠️ NÃO consegui desfazer"
    await enviar_alerta(
        guild, f"🛑 {NOME_SERVIDOR} - Permissão Perigosa Bloqueada",
        f"🏷️ **Cargo:** {cargo.mention}\n👤 **Por:** <@{entry.user_id}>\n🔑 **Permissões:** {', '.join(ganhou)}\n🛡️ **Resposta:** {resultado}"
    )
    return True

async def reverter_cargo_dado(entry):
    adicionados = [r for r in (getattr(entry.after, "roles", None) or []) if isinstance(r, discord.Role)]
    perigosos = [r for r in adicionados if any(getattr(r.permissions, p, False) for p in PERMS_PERIGOSAS)]
    if not perigosos:
        return False
    guild = entry.guild
    alvo = guild.get_member(entry.target_id)
    if alvo is None:
        return False
    try:
        await alvo.remove_roles(*perigosos, reason="Anti-Escalada")
        resultado = "removido"
    except discord.HTTPException:
        resultado = "⚠️ NÃO consegui remover"
    await enviar_alerta(
        guild, f"🛑 {NOME_SERVIDOR} - Cargo Perigoso Bloqueado",
        f"🎯 **Membro:** {alvo.mention}\n🏷️ **Cargo(s):** {', '.join(r.mention for r in perigosos)}\n👤 **Dado por:** <@{entry.user_id}>\n🛡️ **Resposta:** {resultado}"
    )
    return True

async def antinuke(entry):
    guild = entry.guild
    autor_id = entry.user_id
    if not autor_id or eh_confiavel(guild, autor_id):
        return
    acao = entry.action
    if acao is discord.AuditLogAction.bot_add:
        if BLOQUEAR_BOTS_NAO_AUTORIZADOS:
            await barrar_bot(entry)
        return
    if PROTEGER_CARGOS_PERIGOSOS and acao in (discord.AuditLogAction.role_update, discord.AuditLogAction.member_role_update):
        revertido = await reverter_permissoes_cargo(entry) if acao is discord.AuditLogAction.role_update else await reverter_cargo_dado(entry)
        if revertido:
            regra = NUKE_REGRAS["perm_perigosa"]
            await contar_nuke(guild, autor_id, "perm_perigosa", regra[0], regra[1], regra[2])
        return
    regra = NUKE_REGRAS.get(acao.name)
    if regra:
        await contar_nuke(guild, autor_id, acao.name, regra[0], regra[1], regra[2], entry.target_id)

async def log_manual(entry):
    if entry.user_id is None or entry.user_id == bot.user.id:
        return
    acao = entry.action
    motivo = entry.reason or "Nenhum motivo inserido."
    tipo = "ban"
    if acao is discord.AuditLogAction.ban:
        titulo = "Banimento (Painel/Botão Direito)"
    elif acao is discord.AuditLogAction.unban:
        titulo = "Desbanimento (Painel/Botão Direito)"
    elif acao is discord.AuditLogAction.kick:
        titulo = "Expulsão (Painel/Botão Direito)"
    elif acao is discord.AuditLogAction.member_update:
        depois = getattr(entry.after, "timed_out_until", None)
        antes = getattr(entry.before, "timed_out_until", None)
        agora = discord.utils.utcnow()
        if depois is not None and depois > agora:
            minutos = max(1, round((depois - agora).total_seconds() / 60))
            titulo, tipo = f"Mute ({formatar_duracao(minutos)} - Discord)", "mute"
        elif antes is not None and antes > agora and depois is None:
            titulo, tipo = "Desmutado (Discord)", "mute"
        else:
            return
    else:
        return
    staff = entry.user or await buscar_usuario(entry.user_id)
    alvo = entry.target if isinstance(entry.target, (discord.Member, discord.User)) else await buscar_usuario(entry.target_id)
    if alvo and staff:
        await log_punicao(entry.guild, alvo, staff, titulo, motivo, tipo=tipo)

# ==================== ANTI-RAID ====================
async def barrar_entrada(membro, motivo):
    bot.silenciar_saida.add(membro.id)
    try:
        if RAID_ACAO == "ban":
            await membro.guild.ban(membro, reason=motivo)
        else:
            await membro.kick(reason=motivo)
        return True
    except discord.HTTPException:
        bot.silenciar_saida.discard(membro.id)
        return False

async def ativar_raid(guild, motivo, por=None):
    fim = time.monotonic() + RAID_DURACAO_MIN * 60
    if raid_ativo():
        bot.raid_ate = fim
        return False
    bot.raid_ate = fim
    bot.raid_expulsos = 0
    ids = [uid for _, uid in bot.entradas_recentes]
    bot.entradas_recentes.clear()
    alvos = [m for m in (guild.get_member(uid) for uid in ids) if m and not eh_staff(m)]
    resultados = await asyncio.gather(*(barrar_entrada(m, "Anti-Raid: rajada de entradas") for m in alvos))
    bot.raid_expulsos += sum(1 for r in resultados if r)
    texto = (
        f"📄 **Motivo:** {motivo}\n"
        f"👮 **Ativado por:** {por.mention if por else 'detecção automática'}\n"
        f"🧹 **Contas barradas agora:** {bot.raid_expulsos}\n"
        f"⏱️ **Duração:** {RAID_DURACAO_MIN} min"
    )
    await enviar_alerta(guild, f"🚨 {NOME_SERVIDOR} - MODO ANTI-RAID ATIVADO", texto)
    await alertar_dono(guild, f"🚨 {NOME_SERVIDOR}: modo anti-raid ativado", texto)
    return True

async def desativar_raid(guild, por=None):
    if not bot.raid_ate:
        return False
    bot.raid_ate = 0.0
    await enviar_alerta(
        guild, f"✅ {NOME_SERVIDOR} - Modo Anti-Raid Encerrado",
        f"👮 **Encerrado por:** {por.mention if por else 'tempo esgotado'}\n🧹 **Contas barradas:** {bot.raid_expulsos}"
    )
    return True

async def tratar_entrada(membro):
    guild = membro.guild
    if membro.bot or eh_confiavel(guild, membro.id):
        return False
    agora = time.monotonic()
    if raid_ativo():
        if await barrar_entrada(membro, "Anti-Raid: servidor em modo de proteção"):
            bot.raid_expulsos += 1
            return True
        return False
    bot.entradas_recentes.append((agora, membro.id))
    while bot.entradas_recentes and agora - bot.entradas_recentes[0][0] > RAID_JANELA_SEG:
        bot.entradas_recentes.popleft()
    if len(bot.entradas_recentes) >= RAID_ENTRADAS:
        await ativar_raid(guild, f"{len(bot.entradas_recentes)} entradas em {RAID_JANELA_SEG}s")
        return True
    if IDADE_MINIMA_CONTA_DIAS and (discord.utils.utcnow() - membro.created_at).days < IDADE_MINIMA_CONTA_DIAS:
        bot.silenciar_saida.add(membro.id)
        try:
            await membro.kick(reason=f"Anti-Raid: conta com menos de {IDADE_MINIMA_CONTA_DIAS} dia(s)")
            return True
        except discord.HTTPException:
            bot.silenciar_saida.discard(membro.id)
    return False

# ==================== LOCKDOWN ====================
LOCK_PERMS = ("send_messages", "send_messages_in_threads", "create_public_threads")

async def travar_canais(guild, canais, motivo):
    cargos = [guild.default_role] + [r for r in (guild.get_role(i) for i in CARGOS_TRAVAR) if r]
    travados = set()
    for canal in canais:
        for cargo in cargos:
            try:
                ow = canal.overwrites_for(cargo)
                chave = (canal.id, cargo.id)
                if chave not in bot.lock_estado:
                    bot.lock_estado[chave] = {p: getattr(ow, p) for p in LOCK_PERMS}
                for p in LOCK_PERMS:
                    setattr(ow, p, False)
                await canal.set_permissions(cargo, overwrite=ow, reason=motivo[:480])
                travados.add(canal.id)
            except discord.HTTPException:
                pass
    return len(travados)

async def destravar_canais(guild, canais=None):
    so_estes = {c.id for c in canais} if canais else None
    destravados = set()
    for (canal_id, cargo_id), antes in list(bot.lock_estado.items()):
        if so_estes is not None and canal_id not in so_estes:
            continue
        canal = guild.get_channel(canal_id)
        cargo = guild.get_role(cargo_id)
        if canal is None or cargo is None:
            bot.lock_estado.pop((canal_id, cargo_id), None)
            continue
        try:
            ow = canal.overwrites_for(cargo)
            for p, valor in antes.items():
                setattr(ow, p, valor)
            await canal.set_permissions(cargo, overwrite=None if ow.is_empty() else ow, reason="Fim do lockdown")
            bot.lock_estado.pop((canal_id, cargo_id), None)
            destravados.add(canal_id)
        except discord.HTTPException:
            pass
    return len(destravados)

# ==================== AUTOMOD / ANTI-SPAM ====================
def somar_pontos(uid, pontos):
    agora = time.monotonic()
    fila = bot.pontos[uid]
    fila.append((agora, pontos))
    while fila and agora - fila[0][0] > JANELA_REINCIDENCIA_MIN * 60:
        fila.popleft()
    return sum(p for _, p in fila)

async def tratar_infracao(message, motivo, pontos, refs=None, mute_minutos=0):
    guild, membro = message.guild, message.author
    refs = refs or [(message.channel.id, message.id)]
    if membro.id in bot.punindo:
        await apagar_mensagens(guild, refs)
        return
    bot.punindo.add(membro.id)
    try:
        await apagar_mensagens(guild, refs)
        total = somar_pontos(membro.id, pontos)
        minutos = max(mute_minutos, next((m for limite, m in ESCADA_PONTOS if total >= limite), 0))
        if minutos:
            if await aplicar_mute(guild, membro, bot.user, minutos, f"Automod: {motivo}", "Mute (Automático)"):
                await avisar_canal(message.channel, f"🔇 {membro.mention} foi silenciado por {formatar_duracao(minutos)}: {motivo}.")
        else:
            await avisar_canal(message.channel, f"⚠️ {membro.mention}, {motivo}. ({total} ponto(s) de infração)")
    finally:
        bot.punindo.discard(membro.id)

def conteudo_para_duplicata(message):
    texto = re.sub(r'\s+', ' ', (message.content or '').lower()).strip()
    if len(texto) >= 4:
        return texto
    if not texto and message.attachments:
        return "anexo:" + ",".join(str(a.size) for a in message.attachments)
    return ""

def checar_spam(message):
    uid = message.author.id
    agora = time.monotonic()
    chave = conteudo_para_duplicata(message)
    fila = bot.hist_msgs[uid]
    fila.append((agora, message.channel.id, message.id, chave))
    while fila and agora - fila[0][0] > SPAM_JANELA_MAX:
        fila.popleft()
    def refs(itens):
        return [(c, m) for _, c, m, _ in itens]
    if chave:
        iguais = [x for x in fila if x[3] == chave and agora - x[0] <= SPAM_DUP_JANELA_SEG]
        if len({x[1] for x in iguais}) >= SPAM_CANAIS:
            fila.clear()
            return "mesma mensagem enviada em vários canais", PONTOS["multicanal"], refs(iguais)
        if len(iguais) >= SPAM_DUPLICADAS:
            fila.clear()
            return "mensagens repetidas", PONTOS["repetida"], refs(iguais)
    recentes = [x for x in fila if agora - x[0] <= SPAM_JANELA_SEG]
    if len(recentes) >= SPAM_MENSAGENS:
        fila.clear()
        return "flood de mensagens", PONTOS["flood"], refs(recentes)
    return None

async def filtro_golpes(message):
    texto = message.content or ""
    termo = achar_na_lista(texto, TERMOS_BAN_C)
    link = None if termo else achar_link_golpe(texto)
    if not termo and not link:
        return False
    marcar_ignorar(message.id)
    try:
        await message.delete()
    except discord.HTTPException:
        pass
    motivo = f"Tentativa de golpe (Mensagem Fake): `{termo}`" if termo else f"Tentativa de golpe (link falso): `{link}`"
    if STAFF_ISENTA_DE_TUDO and eh_staff(message.author):
        return True
    if GOLPE_ACAO == "kick":
        await executar_expulsao(message.guild, message.author, bot.user, motivo, "Expulsão (Automático)", prova_texto=texto)
    else:
        await executar_banimento(message.guild, message.author, bot.user, motivo, "Ban (Automático)", apagar_segundos=3600, prova_texto=texto)
    return True

async def automod(message, editada=False):
    membro = message.author
    if STAFF_ISENTA_DO_AUTOMOD and eh_staff(membro):
        return False
    texto = message.content or ""
    if texto and achar_convite(texto):
        await tratar_infracao(message, "divulgação de convite de servidor", PONTOS["convite"])
        return True
    mencoes = len({u.id for u in message.mentions}) + len(message.role_mentions)
    if mencoes >= MAX_MENCOES:
        await tratar_infracao(message, f"menção em massa ({mencoes} menções)", PONTOS["mencoes"])
        return True
    if texto and achar_na_lista(texto, PALAVROES_C):
        await tratar_infracao(message, "linguagem imprópria", PONTOS["palavrao"])
        return True
    if texto and NOVATO_SEM_LINKS_MIN and eh_novato(membro):
        if any(not dominio_permitido(u) for u in URL_REGEX.findall(texto)):
            await tratar_infracao(message, "links bloqueados para quem acabou de entrar", PONTOS["link_novato"])
            return True
    if not editada:
        achado = checar_spam(message)
        if achado:
            motivo, pontos, refs = achado
            await tratar_infracao(message, motivo, pontos, refs, mute_minutos=MUTE_SPAM_MIN)
            return True
    motivo = achar_formatacao_abusiva(texto)
    if motivo:
        await tratar_infracao(message, motivo, PONTOS["formatacao"])
        return True
    return False

# ==================== VERIFICAÇÃO DE IMAGENS ====================
async def baixar_imagem(url, anexo=None):
    if anexo is not None:
        if anexo.size and anexo.size > LIMITE_DOWNLOAD:
            return None
        try:
            return await anexo.read()
        except Exception:
            pass
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with bot.sessao_http.get(url, headers=HEADERS_NAVEGADOR, timeout=timeout) as resp:
            if resp.status != 200 or (resp.content_length and resp.content_length > LIMITE_DOWNLOAD):
                return None
            dados = bytearray()
            async for pedaco in resp.content.iter_chunked(65536):
                dados.extend(pedaco)
                if len(dados) > LIMITE_DOWNLOAD:
                    return None
            return bytes(dados)
    except Exception:
        return None

async def checar_imagens_proibidas(message, so_embeds=False):
    autor, guild = message.author, message.guild
    if STAFF_ISENTA_DE_TUDO and eh_staff(autor):
        return False
    fontes = coletar_fontes_imagem(message, so_embeds)
    if not fontes or (not HASHES_REGISTRADOS and not HASHES_FIXOS):
        return False
    for url, nome, anexo in fontes:
        dados = await baixar_imagem(url, anexo)
        if not dados:
            continue
        try:
            _, achado, _ = await asyncio.get_running_loop().run_in_executor(None, avaliar_imagem, dados)
        except Exception:
            continue
        if not achado:
            continue
        marcar_ignorar(message.id)
        try:
            await message.delete()
        except discord.HTTPException:
            pass
        if IMAGEM_ACAO == "ban":
            await executar_banimento(guild, autor, bot.user, "Envio de imagem proibida.", "Ban (Automático)",
                                     prova_url=url, prova_arquivo=(dados, nome_seguro(nome)))
        elif IMAGEM_ACAO == "kick":
            await executar_expulsao(guild, autor, bot.user, "Envio de imagem proibida.", "Expulsão (Automático)",
                                    prova_url=url, prova_arquivo=(dados, nome_seguro(nome)))
        return True
    return False

# ==================== CONVITES ====================
async def atualizar_cache_convites(guild):
    try:
        convites = await guild.invites()
    except discord.HTTPException:
        return
    bot.convites = {c.code: (c.uses or 0) for c in convites}

async def descobrir_convite(guild):
    antigo = dict(bot.convites)
    try:
        atuais = await guild.invites()
    except discord.HTTPException:
        return None
    bot.convites = {c.code: (c.uses or 0) for c in atuais}
    for c in atuais:
        if (c.uses or 0) > antigo.get(c.code, 0):
            return {"codigo": c.code, "autor": c.inviter, "usos": c.uses}
    sumidos = [codigo for codigo in antigo if codigo not in bot.convites]
    if len(sumidos) == 1:
        return {"codigo": sumidos[0], "autor": None, "usos": None}
    return None

# ==================== BOAS-VINDAS / DESPEDIDA ====================
def mencao_canal(guild, id_config, nomes):
    canal = achar_canal_texto(guild, id_config, nomes, publico=True)
    return canal.mention if canal else None

def aplicar_modelo(modelo, membro, extra=None, pular_se_faltar_canal=False):
    guild = membro.guild
    canais = {
        "{geral}": (CANAL_GERAL, ("geral",), "#geral"),
        "{regras}": (CANAL_REGRAS, ("regras",), "#regras"),
        "{videos}": (CANAL_VIDEOS, ("videos", "vídeos"), "#videos"),
        "{booster}": (CANAL_BOOSTER, ("booster", "boost"), "#booster"),
    }
    for chave, (id_config, nomes, padrao) in canais.items():
        if chave in modelo:
            mencao = mencao_canal(guild, id_config, nomes)
            if mencao is None and pular_se_faltar_canal:
                return None
            modelo = modelo.replace(chave, mencao or padrao)
    valores = {
        "{mention}": membro.mention,
        "{nome}": discord.utils.escape_markdown(membro.display_name),
        "{usuario}": discord.utils.escape_markdown(membro.name),
        "{servidor}": guild.name,
        "{membros}": str(guild.member_count or len(guild.members)),
        "{id}": str(membro.id),
        "{conta_criada}": discord.utils.format_dt(membro.created_at, "R"),
        "{convidado_por}": "alguém",
    }
    if extra:
        valores.update(extra)
    for chave, valor in valores.items():
        modelo = modelo.replace(chave, valor)
    return modelo

def montar_texto_boas_vindas(membro, extra=None):
    linhas = []
    for linha in BOAS_VINDAS_LINHAS:
        if linha and linha.strip():
            pronta = aplicar_modelo(linha, membro, extra, pular_se_faltar_canal=True)
            if pronta:
                linhas.append(pronta)
    return "\n\n".join(linhas)

def _fonte(tamanho):
    for nome in ("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "Helvetica.ttc"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except Exception:
            continue
    try:
        return ImageFont.load_default(tamanho)
    except Exception:
        return ImageFont.load_default()

def _caber(draw, texto, fonte, largura_max):
    if draw.textlength(texto, font=fonte) <= largura_max:
        return texto
    while len(texto) > 1 and draw.textlength(texto + "…", font=fonte) > largura_max:
        texto = texto[:-1]
    return texto + "…"

def desenhar_cartao(avatar_bytes, titulo, nome, linha_final):
    largura, altura, tam = 900, 300, 200
    r0, g0, b0 = (COR >> 16) & 255, (COR >> 8) & 255, COR & 255
    degrade = Image.new("RGB", (largura, 1))
    for x in range(largura):
        k = max(0.0, 1.0 - (x / largura) * 1.3)
        degrade.putpixel((x, 0), (int(16 + (r0 - 16) * k), int(16 + (g0 - 16) * k), int(20 + (b0 - 20) * k)))
    fundo = degrade.resize((largura, altura))
    x0, y0 = 50, (altura - tam) // 2
    avatar = Image.open(BytesIO(avatar_bytes)).convert("RGBA").resize((tam, tam))
    mascara = Image.new("L", (tam, tam), 0)
    ImageDraw.Draw(mascara).ellipse((0, 0, tam - 1, tam - 1), fill=255)
    anel = Image.new("L", (tam + 16, tam + 16), 0)
    ImageDraw.Draw(anel).ellipse((0, 0, tam + 15, tam + 15), fill=255)
    fundo.paste((255, 255, 255), (x0 - 8, y0 - 8), anel)
    fundo.paste(avatar, (x0, y0), mascara)
    draw = ImageDraw.Draw(fundo)
    tx, maxw = x0 + tam + 50, largura - (x0 + tam + 50) - 30
    grande, media, pequena = _fonte(52), _fonte(36), _fonte(24)
    draw.text((tx, 60), _caber(draw, titulo, grande, maxw), font=grande, fill=(255, 255, 255))
    draw.text((tx, 135), _caber(draw, nome, media, maxw), font=media, fill=(255, 255, 255))
    draw.text((tx, 200), _caber(draw, linha_final, pequena, maxw), font=pequena, fill=(215, 215, 215))
    saida = BytesIO()
    fundo.save(saida, format="PNG")
    return saida.getvalue()

async def boas_vindas(membro, convite=None):
    if not BOAS_VINDAS_ATIVADO or membro.bot:
        return
    guild = membro.guild
    extra = {"{convidado_por}": convite["autor"].mention} if convite and convite.get("autor") else {}
    if BOAS_VINDAS_DM:
        try:
            await membro.send(cortar(aplicar_modelo(BOAS_VINDAS_DM, membro, extra), 1900))
        except Exception:
            pass
    canal = achar_canal_texto(guild, CANAL_BOAS_VINDAS, ("boas-vindas", "bem-vindo", "welcome"), publico=True) or guild.system_channel
    if canal is None:
        return
    numero = guild.member_count or len(guild.members)
    embed = discord.Embed(
        title=cortar(aplicar_modelo(BOAS_VINDAS_TITULO, membro, extra), 250),
        description=cortar(montar_texto_boas_vindas(membro, extra), 4000),
        color=COR, timestamp=discord.utils.utcnow()
    )
    embed.set_thumbnail(url=membro.display_avatar.url)
    embed.add_field(name="📅 Conta criada", value=discord.utils.format_dt(membro.created_at, "R"), inline=True)
    embed.add_field(name="👥 Membro nº", value=f"**{numero}**", inline=True)
    if convite and convite.get("autor"):
        embed.add_field(name="📩 Convidado por", value=convite["autor"].mention, inline=True)
    embed.set_footer(text=f"{guild.name} • {NOME_SERVIDOR}", icon_url=guild.icon.url if guild.icon else None)
    arquivo = None
    if BOAS_VINDAS_BANNER:
        embed.set_image(url=BOAS_VINDAS_BANNER)
    elif BOAS_VINDAS_CARTAO:
        try:
            avatar = await membro.display_avatar.replace(size=256, format="png").read()
            nome_cartao = re.sub(r'[^\w\s\-.!@#&()\[\]]', '', membro.display_name).strip() or "Novo membro"
            png = await asyncio.get_running_loop().run_in_executor(
                None, desenhar_cartao, avatar, "BEM-VINDO(A)", nome_cartao, f"Você é o membro nº {numero}"
            )
            arquivo = discord.File(BytesIO(png), filename="boas-vindas.png")
            embed.set_image(url="attachment://boas-vindas.png")
        except Exception:
            arquivo = None
    conteudo = aplicar_modelo(BOAS_VINDAS_CONTEUDO, membro, extra) if BOAS_VINDAS_MARCAR else None
    try:
        msg = await canal.send(content=conteudo, embed=embed, file=arquivo, allowed_mentions=discord.AllowedMentions(users=[membro]))
        if BOAS_VINDAS_APAGAR_SEG:
            await msg.delete(delay=BOAS_VINDAS_APAGAR_SEG)
    except discord.HTTPException:
        pass

async def despedida(membro):
    if not BOAS_VINDAS_ATIVADO or membro.bot:
        return
    if membro.id in bot.silenciar_saida:
        bot.silenciar_saida.discard(membro.id)
        return
    guild = membro.guild
    canal = achar_canal_texto(guild, CANAL_SAIDAS, ("saidas", "saída", "saida", "despedida"), publico=True)
    if canal is None:
        return
    await asyncio.sleep(2)
    try:
        await guild.fetch_ban(membro)
        return
    except discord.HTTPException:
        pass
    try:
        await canal.send(aplicar_modelo(SAIDA_TEXTO, membro), allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass

async def dar_cargo_automatico(membro):
    cargo_id = CARGO_AUTOMATICO_BOT if membro.bot else CARGO_AUTOMATICO
    if not cargo_id:
        return
    cargo = membro.guild.get_role(cargo_id)
    if cargo and cargo_seguro(membro.guild, cargo):
        try:
            await membro.add_roles(cargo, reason="Cargo automático de entrada")
        except discord.HTTPException:
            pass

# ==================== CARGOS FIXOS ====================
def guardar_cargos_do_membro(membro):
    if membro.bot or not bot.banco_carregado:
        return
    salvos = bot.banco.dados["cargos_salvos"]
    limite = time.time() - CARGOS_SALVOS_VALIDADE_DIAS * 86400
    for uid in [u for u, d in salvos.items() if d.get("quando", 0) < limite]:
        del salvos[uid]
        bot.banco.sujo = True
    fixos = set(bot.banco.dados.setdefault("cargos_fixos", []))
    antigos = salvos.get(str(membro.id), {}).get("cargos", [])
    atuais = [c.id for c in membro.roles]
    ids = [i for i in set(antigos + atuais) if i in fixos]
    if ids:
        salvos[str(membro.id)] = {"cargos": ids, "quando": int(time.time())}
        bot.banco.sujo = True

async def restaurar_cargos(membro):
    if membro.bot or not bot.banco_carregado:
        return
    salvos = bot.banco.dados["cargos_salvos"]
    registro = salvos.get(str(membro.id))
    if not registro:
        return
    if time.time() - registro.get("quando", 0) > CARGOS_SALVOS_VALIDADE_DIAS * 86400:
        del salvos[str(membro.id)]
        bot.banco.sujo = True
        return
    guild = membro.guild
    fixos = set(bot.banco.dados.setdefault("cargos_fixos", []))
    desejados = [c for c in (guild.get_role(i) for i in registro["cargos"] if i in fixos) if c]
    dar = [c for c in desejados if cargo_seguro(guild, c)]
    if dar:
        try:
            await membro.add_roles(*dar, reason="Cargo fixo: a pessoa voltou ao servidor")
        except discord.HTTPException:
            return
    faltou = [c.id for c in desejados if c not in dar]
    if faltou:
        registro["cargos"] = faltou
    else:
        del salvos[str(membro.id)]
    bot.banco.sujo = True
    if dar:
        await enviar_log(guild, "membros", "♻️ Cargos devolvidos",
                         f"{membro.mention} recebeu de volta: " + ", ".join(c.mention for c in dar),
                         cor=COR_VERDE, usuario=membro)

@comando(name="cargos_salvos", description="Vê (ou apaga) os cargos guardados de alguém que saiu do servidor.")
@app_commands.describe(usuario_id="ID de quem saiu", apagar="Esquecer os cargos guardados dessa pessoa")
@exige(manage_roles=True)
async def cargos_salvos_slash(interaction: discord.Interaction, usuario_id: str, apagar: bool = False):
    try:
        uid = int(usuario_id.strip().strip("<@!>"))
    except ValueError:
        await interaction.response.send_message("❌ ID inválido.", ephemeral=True)
        return
    salvos = bot.banco.dados["cargos_salvos"]
    registro = salvos.get(str(uid))
    if not registro:
        await interaction.response.send_message("ℹ️ Não tenho cargos guardados dessa pessoa.", ephemeral=True)
        return
    lista = ", ".join(f"<@&{i}>" for i in registro.get("cargos", [])) or "nenhum"
    if apagar:
        del salvos[str(uid)]
        bot.banco.sujo = True
        texto = f"🧹 Esqueci os cargos guardados de `{uid}` ({lista})."
    else:
        texto = f"🔁 Cargos guardados de `{uid}`: {lista}\nGuardados em <t:{registro.get('quando', 0)}:f>."
    await interaction.response.send_message(texto, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

# ==================== PERFIL ====================
PERFIL_CD = {}

def problema_no_nome(nome):
    if not nome:
        return None
    if achar_convite(nome):
        return "convite de servidor no nome"
    if achar_na_lista(nome, TERMOS_BAN_C):
        return "termo de golpe no nome"
    if achar_na_lista(nome, PALAVROES_C):
        return "palavrão no nome"
    return None

async def checar_perfil(membro):
    if membro.bot or membro.id == membro.guild.owner_id or (STAFF_ISENTA_DO_AUTOMOD and eh_staff(membro)):
        return False
    agora = time.monotonic()
    if agora - PERFIL_CD.get(membro.id, -1000.0) < 10:
        return False
    if len(PERFIL_CD) > 2000:
        PERFIL_CD.clear()
    PERFIL_CD[membro.id] = agora
    motivo = problema_no_nome(membro.display_name)
    if not motivo:
        return False
    try:
        await membro.edit(nick=NICK_PADRAO, reason=f"Automod: {motivo}")
    except discord.HTTPException:
        return False
    return True

# ==================== BOOST ====================
TIPOS_BOOST = (
    discord.MessageType.premium_guild_subscription,
    discord.MessageType.premium_guild_tier_1,
    discord.MessageType.premium_guild_tier_2,
    discord.MessageType.premium_guild_tier_3,
)

async def agradecer_boost(message):
    if not BOOST_AGRADECER:
        return
    guild, membro = message.guild, message.author
    canal = achar_canal_texto(guild, CANAL_BOOSTER) or message.channel
    embed = discord.Embed(
        title="💎 Novo impulso no servidor!",
        description=f"{membro.mention} impulsionou a **{NOME_SERVIDOR}**! Muito obrigado pelo apoio! 💜",
        color=0xF47FFF, timestamp=discord.utils.utcnow()
    )
    embed.set_thumbnail(url=membro.display_avatar.url)
    embed.set_footer(text=f"Agora temos {guild.premium_subscription_count} impulso(s)")
    await canal.send(embed=embed, allowed_mentions=discord.AllowedMentions(users=[membro]))

def cargo_do_booster(guild):
    return (guild.get_role(CARGO_BOOSTER) if CARGO_BOOSTER else None) or guild.premium_subscriber_role

def montar_painel_booster(guild):
    cargo = cargo_do_booster(guild)
    subtitulo = BOOSTER_SUBTITULO.replace("{cargo_booster}", cargo.mention if cargo else "**Booster**").replace("{servidor}", guild.name)
    vantagens = "\n\n".join(f" · {v}" for v in BOOSTER_VANTAGENS)
    descricao = f"```{BOOSTER_TITULO}```\n> {subtitulo}\n```\n{vantagens}\n```"
    embed = discord.Embed(description=descricao, color=BOOSTER_COR)
    if IMAGEM_PAINEL_BOOSTER:
        embed.set_image(url=IMAGEM_PAINEL_BOOSTER)
    if MINIATURA_PAINEL_BOOSTER:
        embed.set_thumbnail(url=MINIATURA_PAINEL_BOOSTER)
    return embed, ViewBooster()

async def conferir_booster(interaction):
    guild, membro = interaction.guild, interaction.user
    if guild is None or guild.id != GUILD_ID:
        return False
    if getattr(membro, "premium_since", None) or eh_staff(membro):
        return True
    await interaction.response.send_message(
        "💎 Você ainda não está impulsionando o servidor. Clique em **Como virar booster** para ver como! 😉", ephemeral=True)
    return False

async def resgatar_booster(interaction):
    if not await conferir_booster(interaction):
        return
    guild, membro = interaction.guild, interaction.user
    cargo = guild.get_role(CARGO_BOOSTER_RESGATE) if CARGO_BOOSTER_RESGATE else None
    if cargo is None:
        await interaction.response.send_message(
            "💎 Obrigado por impulsionar! Peça seu benefício diretamente para a nossa equipe.", ephemeral=True)
        return
    sem_mencoes = discord.AllowedMentions.none()
    if cargo in membro.roles:
        await interaction.response.send_message(f"✅ Você já tem o cargo {cargo.mention}!", ephemeral=True, allowed_mentions=sem_mencoes)
        return
    if not cargo_seguro(guild, cargo):
        await interaction.response.send_message("❌ Não consigo entregar esse cargo. Avise a staff.", ephemeral=True)
        return
    try:
        await membro.add_roles(cargo, reason="Booster: cargo resgatado")
    except discord.HTTPException:
        await interaction.response.send_message("❌ Não consegui te dar o cargo. Avise a staff.", ephemeral=True)
        return
    await interaction.response.send_message(f"🎁 Cargo {cargo.mention} resgatado!", ephemeral=True, allowed_mentions=sem_mencoes)
    await enviar_log(guild, "geral", "💎 Cargo de booster resgatado", f"{membro.mention} resgatou {cargo.mention}.",
                     cor=0xF47FFF, usuario=membro)

async def retirar_cargo_booster(membro):
    cargo = membro.guild.get_role(CARGO_BOOSTER_RESGATE) if CARGO_BOOSTER_RESGATE else None
    if cargo is None or cargo not in membro.roles:
        return
    try:
        await membro.remove_roles(cargo, reason="Booster: parou de impulsionar")
    except discord.HTTPException:
        return
    await enviar_log(membro.guild, "geral", "💎 Booster perdeu o cargo",
                     f"{membro.mention} parou de impulsionar e perdeu {cargo.mention}.", cor=COR, usuario=membro)

class ViewBooster(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Resgatar cargo", style=discord.ButtonStyle.success, emoji="🎁", custom_id="knight_store_booster_resgatar")
    async def resgatar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await resgatar_booster(interaction)

    @discord.ui.button(label="Como virar booster", style=discord.ButtonStyle.secondary, emoji="💎", custom_id="knight_store_booster_info")
    async def info(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "💎 **Como virar booster:** clique no nome do servidor (lá em cima) e escolha **Impulsionar servidor**. "
            "Depois é só voltar aqui e clicar em **Resgatar cargo**!", ephemeral=True)

@comando(name="painel_booster", description="Envia o painel \"Seja Booster\" (vantagens + botão para resgatar o cargo).")
@exige(administrator=True)
async def painel_booster_slash(interaction: discord.Interaction):
    embed, view = montar_painel_booster(interaction.guild)
    await interaction.channel.send(embed=embed, view=view)
    await interaction.response.send_message("✅ Painel de booster enviado!", ephemeral=True)

# ==================== SALAS DE VOZ TEMPORÁRIAS ====================
async def salas_temporarias(membro, antes, depois):
    if not SALA_TEMP_CRIADOR:
        return
    guild = membro.guild
    if depois.channel and depois.channel.id == SALA_TEMP_CRIADOR:
        criador = depois.channel
        permissoes = dict(criador.overwrites)
        permissoes[membro] = discord.PermissionOverwrite(
            view_channel=True, connect=True, manage_channels=True, move_members=True, mute_members=True
        )
        try:
            sala = await guild.create_voice_channel(
                f"{SALA_TEMP_PREFIXO}{membro.display_name}"[:100],
                category=criador.category, overwrites=permissoes, reason="Sala de voz temporária"
            )
            await membro.move_to(sala)
        except discord.HTTPException:
            pass
    canal = antes.channel
    if canal and canal.id != SALA_TEMP_CRIADOR and canal.name.startswith(SALA_TEMP_PREFIXO) and not canal.members:
        try:
            await canal.delete(reason="Sala temporária vazia")
        except discord.HTTPException:
            pass

# ==================== SORTEIOS ====================
def montar_embed_sorteio(premio, fim, ganhadores, host_id, cargo_id=0):
    embed = discord.Embed(
        title="🎉 SORTEIO",
        description=f"🎁 **Prêmio:** {premio}\n\nReaja com {EMOJI_SORTEIO} para participar!",
        color=COR
    )
    embed.add_field(name="⏰ Termina", value=f"<t:{fim}:R> (<t:{fim}:f>)", inline=False)
    embed.add_field(name="🏆 Ganhadores", value=str(ganhadores), inline=True)
    embed.add_field(name="👑 Criado por", value=f"<@{host_id}>", inline=True)
    if cargo_id:
        embed.add_field(name="🎭 Requisito", value=f"Ter o cargo <@&{cargo_id}>", inline=True)
    embed.set_footer(text=f"{NOME_SERVIDOR} • Sorteios")
    return embed

def sortear_com_peso(participantes, quantidade):
    pool, escolhidos = list(participantes), []
    while pool and len(escolhidos) < quantidade:
        pesos = [SORTEIO_PESO_BOOSTER if getattr(m, "premium_since", None) else 1 for m in pool]
        sorteado = random.choices(pool, weights=pesos, k=1)[0]
        escolhidos.append(sorteado)
        pool.remove(sorteado)
    return escolhidos

async def sortear_vencedores(guild, mensagem, sorteio, quantidade, excluir=()):
    reacao = discord.utils.get(mensagem.reactions, emoji=EMOJI_SORTEIO)
    participantes = []
    if reacao:
        cargo_id = sorteio.get("cargo", 0)
        async for usuario in reacao.users():
            if usuario.bot or usuario.id in excluir:
                continue
            membro = guild.get_member(usuario.id)
            if membro is None or (cargo_id and membro.get_role(cargo_id) is None):
                continue
            participantes.append(membro)
    return sortear_com_peso(participantes, quantidade), len(participantes)

async def finalizar_sorteio(guild, msg_id, rerolar=False, quantidade=None):
    sorteio = bot.banco.dados["sorteios"].get(str(msg_id))
    if sorteio is None:
        return "❌ Não achei esse sorteio.", False

    def marcar_encerrado():
        sorteio["encerrado"] = True
        sorteio["encerrado_em"] = int(time.time())
        bot.banco.sujo = True

    canal = guild.get_channel_or_thread(sorteio["canal"])
    if canal is None:
        try:
            canal = await bot.fetch_channel(sorteio["canal"])
        except discord.HTTPException:
            canal = None
    if canal is None:
        marcar_encerrado()
        return "❌ O canal desse sorteio não existe mais.", False
    try:
        mensagem = await canal.fetch_message(int(msg_id))
    except discord.NotFound:
        marcar_encerrado()
        return "❌ A mensagem desse sorteio foi apagada.", False
    except discord.HTTPException:
        return "❌ Não consegui ler a mensagem do sorteio agora.", False

    quantidade = quantidade or sorteio["ganhadores"]
    excluir = set(sorteio.get("vencedores", [])) if rerolar else set()
    escolhidos, total = await sortear_vencedores(guild, mensagem, sorteio, quantidade, excluir)
    marcar_encerrado()
    sorteio["vencedores"] = [m.id for m in escolhidos]
    mencoes = ", ".join(m.mention for m in escolhidos)

    embed = discord.Embed(title="🎉 SORTEIO ENCERRADO", description=f"🎁 **Prêmio:** {sorteio['premio']}", color=0x2B2D31)
    embed.add_field(name="🏆 Ganhador(es)", value=mencoes or "Ninguém participou 😢", inline=False)
    embed.add_field(name="👥 Participantes", value=str(total), inline=True)
    embed.add_field(name="👑 Criado por", value=f"<@{sorteio['host']}>", inline=True)
    embed.set_footer(text=f"{NOME_SERVIDOR} • Sorteios")
    try:
        await mensagem.edit(embed=embed)
    except discord.HTTPException:
        pass

    if escolhidos:
        anuncio = f"🎉 Parabéns {mencoes}! Você ganhou **{sorteio['premio']}**! Procure a equipe da **{NOME_SERVIDOR}** para resgatar."
    else:
        anuncio = f"😢 O sorteio de **{sorteio['premio']}** terminou sem nenhum participante válido."
    try:
        await canal.send(anuncio, reference=mensagem, allowed_mentions=discord.AllowedMentions(users=True))
    except discord.HTTPException:
        pass
    for membro in escolhidos:
        try:
            await membro.send(f"🎉 Você ganhou **{sorteio['premio']}** no sorteio da **{NOME_SERVIDOR}**! Procure a equipe para resgatar.")
        except Exception:
            pass
    return f"✅ Sorteio finalizado! Ganhador(es): {mencoes or 'ninguém'}", True

@sorteio_grupo.command(name="criar", description="Cria um sorteio (os membros participam reagindo).")
@app_commands.describe(premio="O que será sorteado", duracao="Ex.: 30m, 2h, 1d", ganhadores="1 a 20", canal="Canal", cargo_exigido="Cargo exigido")
@exige_exec(manage_guild=True)
async def sorteio_criar(interaction: discord.Interaction, premio: app_commands.Range[str, 1, 200], duracao: str,
                        ganhadores: app_commands.Range[int, 1, 20] = 1, canal: Optional[discord.TextChannel] = None,
                        cargo_exigido: Optional[discord.Role] = None):
    segundos = parse_duracao(duracao)
    if segundos is None or not 10 <= segundos <= 30 * 86400:
        await interaction.response.send_message("❌ Duração inválida. Use `30m`, `2h`, `1d`...", ephemeral=True)
        return
    if not bot.banco_carregado:
        await interaction.response.send_message("⏳ O bot ainda está ligando.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    destino = canal or achar_canal_texto(interaction.guild, CANAL_SORTEIOS) or interaction.channel
    fim = int(time.time()) + segundos
    try:
        mensagem = await destino.send(embed=montar_embed_sorteio(premio, fim, ganhadores, interaction.user.id,
                                                                  cargo_exigido.id if cargo_exigido else 0))
        await mensagem.add_reaction(EMOJI_SORTEIO)
    except discord.HTTPException as e:
        await interaction.followup.send(f"❌ Não consegui criar o sorteio em {destino.mention} ({type(e).__name__}).")
        return
    bot.banco.dados["sorteios"][str(mensagem.id)] = {
        "canal": destino.id, "premio": premio, "fim": fim, "ganhadores": ganhadores, "host": interaction.user.id,
        "cargo": cargo_exigido.id if cargo_exigido else 0, "encerrado": False, "vencedores": [],
    }
    bot.banco.sujo = True
    await interaction.followup.send(f"✅ Sorteio criado em {destino.mention}! Termina <t:{fim}:R>.")

@sorteio_grupo.command(name="encerrar", description="Encerra um sorteio agora.")
@exige_exec(manage_guild=True)
async def sorteio_encerrar(interaction: discord.Interaction, mensagem_id: str):
    await interaction.response.defer(ephemeral=True)
    sorteio = bot.banco.dados["sorteios"].get(mensagem_id.strip())
    if sorteio is None or sorteio.get("encerrado"):
        await interaction.followup.send("❌ Não achei um sorteio em andamento com esse ID.")
        return
    texto, _ = await finalizar_sorteio(interaction.guild, int(mensagem_id.strip()))
    await interaction.followup.send(texto, allowed_mentions=discord.AllowedMentions.none())

@sorteio_grupo.command(name="rerolar", description="Sorteia de novo um sorteio encerrado.")
@exige_exec(manage_guild=True)
async def sorteio_rerolar(interaction: discord.Interaction, mensagem_id: str,
                          ganhadores: Optional[app_commands.Range[int, 1, 20]] = None):
    await interaction.response.defer(ephemeral=True)
    sorteio = bot.banco.dados["sorteios"].get(mensagem_id.strip())
    if sorteio is None or not sorteio.get("encerrado"):
        await interaction.followup.send("❌ Não achei um sorteio já encerrado com esse ID.")
        return
    texto, _ = await finalizar_sorteio(interaction.guild, int(mensagem_id.strip()), rerolar=True, quantidade=ganhadores)
    await interaction.followup.send(texto, allowed_mentions=discord.AllowedMentions.none())

@sorteio_grupo.command(name="listar", description="Mostra os sorteios em andamento.")
@exige_exec(manage_guild=True)
async def sorteio_listar(interaction: discord.Interaction):
    ativos = [(mid, s) for mid, s in bot.banco.dados["sorteios"].items() if not s.get("encerrado")]
    if not ativos:
        await interaction.response.send_message("ℹ️ Nenhum sorteio em andamento.", ephemeral=True)
        return
    linhas = [f"• **{s['premio']}** — <#{s['canal']}> — termina <t:{s['fim']}:R> — ID `{mid}`" for mid, s in ativos[:15]]
    await interaction.response.send_message("🎉 **Sorteios em andamento:**\n" + "\n".join(linhas), ephemeral=True)

# ==================== AFK ====================
@comando(name="afk", description="Avisa que você está ausente.")
@app_commands.describe(motivo="Motivo (opcional)")
async def afk_slash(interaction: discord.Interaction, motivo: str = "AFK"):
    if not bot.banco_carregado:
        await interaction.response.send_message("⏳ O bot ainda está ligando.", ephemeral=True)
        return
    motivo = cortar(motivo.strip() or "AFK", 100)
    bot.banco.dados["afk"][str(interaction.user.id)] = {"motivo": motivo, "quando": int(time.time())}
    bot.banco.sujo = True
    await interaction.response.send_message(f"💤 {interaction.user.mention} agora está AFK: **{discord.utils.escape_markdown(motivo)}**",
                                            allowed_mentions=discord.AllowedMentions.none())

async def tratar_afk(message):
    if not bot.banco_carregado:
        return
    afk = bot.banco.dados["afk"]
    if not afk:
        return
    autor = message.author
    if str(autor.id) in afk:
        del afk[str(autor.id)]
        bot.banco.sujo = True
        try:
            await message.channel.send(f"👋 Bem-vindo(a) de volta, {autor.mention}! Tirei o seu AFK.", delete_after=8,
                                       allowed_mentions=discord.AllowedMentions(users=[autor]))
        except discord.HTTPException:
            pass
    avisos = []
    for usuario in message.mentions[:5]:
        dados = afk.get(str(usuario.id))
        if dados and usuario.id != autor.id:
            nome = discord.utils.escape_markdown(usuario.display_name)
            avisos.append(f"💤 **{nome}** está AFK: {discord.utils.escape_markdown(dados['motivo'])} (desde <t:{dados['quando']}:R>)")
    if avisos:
        try:
            await message.channel.send("\n".join(avisos)[:1900], reference=message, delete_after=15,
                                       allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass

# ==================== SUGESTÕES ====================
@comando(name="sugestao", description="Envia uma sugestão para o servidor.")
@app_commands.describe(texto="Sua sugestão")
async def sugestao_slash(interaction: discord.Interaction, texto: app_commands.Range[str, 5, 1500]):
    canal = achar_canal_texto(interaction.guild, CANAL_SUGESTOES, ("sugest",))
    if canal is None:
        await interaction.response.send_message("❌ A staff ainda não configurou o canal de sugestões.", ephemeral=True)
        return
    embed = discord.Embed(title="💡 Nova sugestão", description=texto, color=COR, timestamp=discord.utils.utcnow())
    embed.set_author(name=interaction.user.display_name, icon_url=interaction.user.display_avatar.url)
    embed.set_footer(text=f"ID: {interaction.user.id}")
    try:
        mensagem = await canal.send(embed=embed)
        for emoji in ("✅", "❌"):
            await mensagem.add_reaction(emoji)
    except discord.HTTPException:
        await interaction.response.send_message(f"❌ Não consegui enviar em {canal.mention}.", ephemeral=True)
        return
    await interaction.response.send_message(f"✅ Sugestão enviada em {canal.mention}!", ephemeral=True)

# ==================== PAINEL DE CARGOS ====================
class BotaoCargo(discord.ui.DynamicItem[discord.ui.Button], template=r"knight_store:cargo:(?P<id>[0-9]+)"):
    def __init__(self, cargo_id, rotulo="Cargo"):
        super().__init__(discord.ui.Button(
            label=rotulo[:80], style=discord.ButtonStyle.secondary, custom_id=f"knight_store:cargo:{cargo_id}"
        ))
        self.cargo_id = cargo_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        guild, membro = interaction.guild, interaction.user
        cargo = guild.get_role(self.cargo_id) if guild else None
        if cargo is None or not cargo_seguro(guild, cargo):
            await interaction.response.send_message("❌ Não posso usar esse cargo.", ephemeral=True)
            return
        try:
            if cargo in membro.roles:
                await membro.remove_roles(cargo, reason="Painel de cargos")
                await interaction.response.send_message(f"➖ Cargo **{cargo.name}** removido.", ephemeral=True)
            else:
                await membro.add_roles(cargo, reason="Painel de cargos")
                await interaction.response.send_message(f"➕ Cargo **{cargo.name}** adicionado!", ephemeral=True)
        except discord.HTTPException:
            await interaction.response.send_message("❌ Não consegui mexer nesse cargo.", ephemeral=True)

@comando(name="painel_cargos", description="Envia um painel de botões para os membros pegarem/tirarem cargos.")
@exige(manage_roles=True)
async def painel_cargos_slash(interaction: discord.Interaction, titulo: str, descricao: str, cargo1: discord.Role,
                              cargo2: Optional[discord.Role] = None, cargo3: Optional[discord.Role] = None,
                              cargo4: Optional[discord.Role] = None, cargo5: Optional[discord.Role] = None,
                              cargo6: Optional[discord.Role] = None, cargo7: Optional[discord.Role] = None,
                              cargo8: Optional[discord.Role] = None):
    cargos = [c for c in (cargo1, cargo2, cargo3, cargo4, cargo5, cargo6, cargo7, cargo8) if c]
    invalidos = [c for c in cargos if not cargo_seguro(interaction.guild, c)]
    if invalidos:
        await interaction.response.send_message(
            "❌ Cargos inválidos: " + ", ".join(c.mention for c in invalidos), ephemeral=True)
        return
    embed = discord.Embed(title=cortar(titulo, 250), description=cortar(descricao.replace("\\n", "\n"), 3000), color=COR)
    embed.set_footer(text="Clique no botão para pegar ou tirar o cargo.")
    view = discord.ui.View(timeout=None)
    for cargo in cargos:
        view.add_item(BotaoCargo(cargo.id, cargo.name))
    await interaction.channel.send(embed=embed, view=view)
    await interaction.response.send_message("✅ Painel de cargos enviado!", ephemeral=True)

# ==================== VERIFICAÇÃO POR BOTÃO ====================
class ViewVerificar(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Verificar", style=discord.ButtonStyle.success, emoji="✅", custom_id="knight_store_verificar")
    async def verificar(self, interaction: discord.Interaction, button: discord.ui.Button):
        guild = interaction.guild
        cargo = guild.get_role(CARGO_VERIFICADO) if (guild and CARGO_VERIFICADO) else None
        if cargo is None:
            await interaction.response.send_message("❌ A verificação não está configurada.", ephemeral=True)
            return
        if cargo in interaction.user.roles:
            await interaction.response.send_message("✅ Você já está verificado!", ephemeral=True)
            return
        if raid_ativo():
            await interaction.response.send_message("🛡️ Verificação pausada por segurança.", ephemeral=True)
            return
        try:
            await interaction.user.add_roles(cargo, reason="Verificação por botão")
        except discord.HTTPException:
            await interaction.response.send_message("❌ Não consegui te verificar.", ephemeral=True)
            return
        await interaction.response.send_message("✅ Verificado com sucesso! Bem-vindo(a)!", ephemeral=True)

# ==================== ROTINAS DE FUNDO ====================
@tasks.loop(seconds=30)
async def manutencao():
    try:
        agora = time.monotonic()
        for uid in list(bot.hist_msgs):
            fila = bot.hist_msgs[uid]
            while fila and agora - fila[0][0] > SPAM_JANELA_MAX:
                fila.popleft()
            if not fila:
                del bot.hist_msgs[uid]
        for uid in list(bot.pontos):
            fila = bot.pontos[uid]
            while fila and agora - fila[0][0] > JANELA_REINCIDENCIA_MIN * 60:
                fila.popleft()
            if not fila:
                del bot.pontos[uid]
        for chave in list(bot.nuke_hist):
            fila = bot.nuke_hist[chave]
            if not fila or agora - fila[-1][0] > 120:
                del bot.nuke_hist[chave]
        for uid, quando in list(bot.nuke_punidos.items()):
            if agora - quando > 300:
                del bot.nuke_punidos[uid]
        for uid, quando in list(bot.xp_cooldown.items()):
            if agora - quando > max(XP_COOLDOWN_SEG, 60) * 2:
                del bot.xp_cooldown[uid]
        while bot.entradas_recentes and agora - bot.entradas_recentes[0][0] > RAID_JANELA_SEG:
            bot.entradas_recentes.popleft()
        if bot.raid_ate and agora >= bot.raid_ate:
            guild = bot.get_guild(GUILD_ID)
            if guild:
                await desativar_raid(guild)
            else:
                bot.raid_ate = 0.0
    except Exception as e:
        print(f"[Aviso] Erro na manutenção: {e!r}")

@manutencao.before_loop
async def antes_da_manutencao():
    await bot.wait_until_ready()

@tasks.loop(seconds=120)
async def salvar_banco():
    if bot.banco_carregado and bot.banco.sujo:
        try:
            await bot.banco.salvar()
        except Exception as e:
            bot.banco.sujo = True
            print(f"[Aviso] Erro ao salvar o banco: {e!r}")

@salvar_banco.before_loop
async def antes_de_salvar_banco():
    await bot.wait_until_ready()

@tasks.loop(seconds=15)
async def loop_sorteios():
    if not bot.banco_carregado:
        return
    try:
        agora = int(time.time())
        guild = bot.get_guild(GUILD_ID)
        if guild is None:
            return
        for mid, sorteio in list(bot.banco.dados["sorteios"].items()):
            if not sorteio.get("encerrado") and sorteio["fim"] <= agora:
                await finalizar_sorteio(guild, int(mid))
            elif sorteio.get("encerrado") and agora - sorteio.get("encerrado_em", agora) > 14 * 86400:
                bot.banco.dados["sorteios"].pop(mid, None)
                bot.banco.sujo = True
    except Exception as e:
        print(f"[Aviso] Erro na rotina de sorteios: {e!r}")

@loop_sorteios.before_loop
async def antes_dos_sorteios():
    await bot.wait_until_ready()

# ==================== EVENTOS ====================
PERMS_NECESSARIAS = {
    "ban_members": "Banir Membros", "kick_members": "Expulsar Membros", "moderate_members": "Silenciar Membros",
    "manage_roles": "Gerenciar Cargos", "manage_channels": "Gerenciar Canais", "manage_nicknames": "Gerenciar Apelidos",
    "manage_messages": "Gerenciar Mensagens", "view_audit_log": "Ver Registro de Auditoria",
    "manage_guild": "Gerenciar Servidor",
}

async def verificar_permissoes(guild):
    p = guild.me.guild_permissions
    if p.administrator:
        return
    faltando = [nome for attr, nome in PERMS_NECESSARIAS.items() if not getattr(p, attr)]
    if faltando:
        await enviar_alerta(guild, f"⚠️ {NOME_SERVIDOR} - Permissões Faltando", f"Faltam permissões:\n**{', '.join(faltando)}**")

async def sair_de_outros_servidores():
    if not SAIR_DE_OUTROS_SERVIDORES or bot.get_guild(GUILD_ID) is None:
        return
    for g in list(bot.guilds):
        if g.id != GUILD_ID:
            try:
                await g.leave()
            except discord.HTTPException:
                pass

@bot.event
async def on_ready():
    if not bot.registros_carregados:
        bot.registros_carregados = True
        guild = bot.get_guild(GUILD_ID)
        if guild is None:
            print(f"[ERRO] O bot não está no servidor GUILD_ID={GUILD_ID}.")
        else:
            try:
                await obter_canal_log(guild, "ban")
                await obter_canal_log(guild, "mute")
                await carregar_registros(guild)
                bot.banco_carregado = await bot.banco.carregar(guild)
                await atualizar_cache_convites(guild)
                await verificar_permissoes(guild)
            except Exception as e:
                print(f"[Aviso] Erro ao preparar o servidor: {e!r}")
            await sair_de_outros_servidores()
            try:
                await enviar_log(guild, "geral", "🟢 Bot online", f"O **{bot.user.name}** ligou e está protegendo a {NOME_SERVIDOR}.", cor=COR_VERDE)
            except Exception:
                pass
    print(f"✅ Sistema perfeito! {bot.user.name} está online, protegendo a {NOME_SERVIDOR} (cor #{COR:06x}).")

@bot.event
async def on_guild_join(guild):
    await sair_de_outros_servidores()

@bot.event
async def on_member_join(membro):
    if membro.guild.id != GUILD_ID:
        return
    try:
        if await tratar_entrada(membro):
            return
    except Exception:
        pass
    convite = None
    try:
        convite = await descobrir_convite(membro.guild)
    except Exception:
        pass
    for rotina in (dar_cargo_automatico, restaurar_cargos, checar_perfil):
        try:
            await rotina(membro)
        except Exception:
            pass
    try:
        await boas_vindas(membro, convite)
        await log_entrada(membro, convite)
    except Exception:
        pass

@bot.event
async def on_member_remove(membro):
    if membro.guild.id != GUILD_ID:
        return
    try:
        guardar_cargos_do_membro(membro)
        await log_saida(membro)
        await despedida(membro)
    except Exception:
        pass

@bot.event
async def on_member_update(antes, depois):
    if depois.guild.id != GUILD_ID:
        return
    if antes.nick != depois.nick:
        try:
            await log_apelido(antes, depois)
            await checar_perfil(depois)
        except Exception:
            pass
    if antes.premium_since and not depois.premium_since:
        try:
            await retirar_cargo_booster(depois)
        except Exception:
            pass

@bot.event
async def on_user_update(antes, depois):
    try:
        await log_usuario(antes, depois)
        if antes.name != depois.name or getattr(antes, "global_name", None) != getattr(depois, "global_name", None):
            guild = bot.get_guild(GUILD_ID)
            membro = guild.get_member(depois.id) if guild else None
            if membro:
                await checar_perfil(membro)
    except Exception:
        pass

@bot.event
async def on_voice_state_update(membro, antes, depois):
    if membro.guild.id != GUILD_ID or membro.bot:
        return
    for rotina in (log_voz, salas_temporarias):
        try:
            await rotina(membro, antes, depois)
        except Exception:
            pass

@bot.event
async def on_invite_create(convite):
    if convite.guild and convite.guild.id == GUILD_ID:
        bot.convites[convite.code] = convite.uses or 0

@bot.event
async def on_audit_log_entry_create(entry):
    if entry.guild.id != GUILD_ID:
        return
    for rotina in (antinuke, log_manual, log_auditoria):
        try:
            await rotina(entry)
        except Exception:
            pass

@bot.event
async def on_app_command_completion(interaction, command):
    try:
        await log_comando(interaction, command)
    except Exception:
        pass

@bot.event
async def on_raw_message_delete(payload):
    esquecer_registros_apagados([payload.message_id])
    if payload.guild_id != GUILD_ID or payload.cached_message is None:
        return
    guild = bot.get_guild(GUILD_ID)
    if guild:
        await log_mensagem_apagada(guild, payload.cached_message)

@bot.event
async def on_raw_bulk_message_delete(payload):
    esquecer_registros_apagados(payload.message_ids)
    if payload.guild_id != GUILD_ID:
        return
    guild = bot.get_guild(GUILD_ID)
    if guild:
        await log_apagadas_em_massa(guild, payload.channel_id, payload.cached_messages, len(payload.message_ids))

@bot.event
async def on_message(message):
    if message.author.bot or message.guild is None or message.guild.id != GUILD_ID:
        return
    if message.type not in (discord.MessageType.default, discord.MessageType.reply):
        if message.type in TIPOS_BOOST:
            await agradecer_boost(message)
        return
    if await filtro_golpes(message):
        return
    if await checar_imagens_proibidas(message):
        return
    if await automod(message):
        return
    await tratar_afk(message)
    await dar_xp(message)
    await bot.process_commands(message)

@bot.event
async def on_message_edit(antes, depois):
    if depois.author.bot or depois.guild is None or depois.guild.id != GUILD_ID:
        return
    await log_mensagem_editada(antes, depois)
    if len(depois.embeds) > len(antes.embeds):
        if await checar_imagens_proibidas(depois, so_embeds=True):
            return
    if antes.content != depois.content:
        if await filtro_golpes(depois):
            return
        await automod(depois, editada=True)

# ==================== TRATAMENTO DE ERROS ====================
@bot.tree.error
async def erro_comando(interaction: discord.Interaction, erro: app_commands.AppCommandError):
    erro = getattr(erro, "original", erro)
    if isinstance(erro, app_commands.MissingPermissions):
        texto = "❌ Você não tem permissão para usar esse comando."
    elif isinstance(erro, app_commands.CheckFailure):
        texto = "❌ Você não pode usar esse comando aqui."
    else:
        print(f"[ERRO] /{interaction.command.name if interaction.command else '?'}: {erro!r}")
        texto = f"❌ Deu um erro inesperado (`{type(erro).__name__}`)."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(texto, ephemeral=True)
        else:
            await interaction.response.send_message(texto, ephemeral=True)
    except Exception:
        pass

def checar_hierarquia(interaction, alvo):
    guild, autor = interaction.guild, interaction.user
    if alvo.id == autor.id:
        return "Você não pode punir a si mesmo."
    if alvo.id == bot.user.id:
        return "Eu não vou me punir. 😅"
    if alvo.id == guild.owner_id:
        return "Ninguém pode punir o dono do servidor."
    if isinstance(alvo, discord.Member):
        if autor.id != guild.owner_id and alvo.top_role >= autor.top_role:
            return "Esse membro tem cargo igual ou maior que o seu."
        if alvo.top_role >= guild.me.top_role:
            return "O cargo desse membro é igual ou maior que o do bot."
    return None

# ==================== COMANDOS DE PUNIÇÃO ====================
@comando(name="mute", description="Silencia um membro (timeout).")
@exige(moderate_members=True)
async def mute_slash(interaction: discord.Interaction, membro: discord.Member,
                     tempo_minutos: app_commands.Range[int, 1, 40320], motivo: str = "Sem motivo especificado"):
    await interaction.response.defer(ephemeral=True)
    erro = checar_hierarquia(interaction, membro)
    if erro:
        await interaction.followup.send(f"❌ {erro}")
        return
    ok = await aplicar_mute(interaction.guild, membro, interaction.user, tempo_minutos, motivo, "Mute (Comando)")
    await interaction.followup.send(f"✅ {membro.mention} foi silenciado por {formatar_duracao(tempo_minutos)}." if ok else "❌ Não foi possível silenciar.")

@comando(name="unmute", description="Remove o silenciamento de um membro.")
@exige(moderate_members=True)
async def unmute_slash(interaction: discord.Interaction, membro: discord.Member):
    await interaction.response.defer(ephemeral=True)
    if not membro.is_timed_out():
        await interaction.followup.send("ℹ️ Esse membro não está silenciado.")
        return
    try:
        await membro.timeout(None, reason=f"{interaction.user.name} | Unmute")
    except discord.HTTPException:
        await interaction.followup.send("❌ Não foi possível remover o silenciamento.")
        return
    await log_punicao(interaction.guild, membro, interaction.user, "Desmutado (Comando)", "Silenciamento removido.", tipo="mute")
    await interaction.followup.send(f"✅ {membro.mention} não está mais silenciado.")

@comando(name="kick", description="Expulsa um membro do servidor.")
@exige(kick_members=True)
async def kick_slash(interaction: discord.Interaction, membro: discord.Member, motivo: str = "Sem motivo especificado"):
    await interaction.response.defer(ephemeral=True)
    erro = checar_hierarquia(interaction, membro)
    if erro:
        await interaction.followup.send(f"❌ {erro}")
        return
    ok = await executar_expulsao(interaction.guild, membro, interaction.user, motivo, "Expulsão (Comando)")
    if ok:
        await interaction.followup.send(f"👢 {membro.mention} foi expulso.")
        await contar_acao_staff(interaction.guild, interaction.user, "kick", membro.id)
    else:
        await interaction.followup.send("❌ Erro ao expulsar.")

@comando(name="ban", description="Bane um usuário permanentemente.")
@exige(ban_members=True)
async def ban_slash(interaction: discord.Interaction, usuario: discord.User, motivo: str = "Sem motivo especificado",
                    apagar_horas: app_commands.Range[int, 0, 168] = 0):
    await interaction.response.defer(ephemeral=True)
    guild = interaction.guild
    alvo = guild.get_member(usuario.id) or usuario
    erro = checar_hierarquia(interaction, alvo)
    if erro:
        await interaction.followup.send(f"❌ {erro}")
        return
    ok = await executar_banimento(guild, alvo, interaction.user, motivo, "Banimento (Comando)", apagar_segundos=apagar_horas * 3600)
    if ok:
        await interaction.followup.send(f"🔨 {usuario.mention} foi banido.")
        await contar_acao_staff(guild, interaction.user, "ban", usuario.id)
    else:
        await interaction.followup.send("❌ Erro ao banir.")

@comando(name="unban", description="Remove o banimento pelo ID.")
@exige(ban_members=True)
async def unban_slash(interaction: discord.Interaction, usuario_id: str, motivo: str = "Sem motivo especificado"):
    await interaction.response.defer(ephemeral=True)
    try:
        uid = int(usuario_id.strip().strip("<@!>"))
    except ValueError:
        await interaction.followup.send("❌ ID inválido.")
        return
    try:
        await interaction.guild.unban(discord.Object(id=uid), reason=f"{interaction.user.name} | {motivo}"[:480])
    except discord.NotFound:
        await interaction.followup.send("ℹ️ Esse usuário não está banido.")
        return
    except discord.HTTPException:
        await interaction.followup.send("❌ Não consegui desbanir.")
        return
    await log_punicao(interaction.guild, await buscar_usuario(uid), interaction.user, "Desbanimento (Comando)", motivo)
    await interaction.followup.send(f"✅ `{uid}` foi desbanido.")

@comando(name="warn", description="Dá um aviso (warn) a um membro.")
@exige(moderate_members=True)
async def warn_slash(interaction: discord.Interaction, membro: discord.Member, motivo: str):
    await interaction.response.defer(ephemeral=True)
    erro = checar_hierarquia(interaction, membro)
    if erro:
        await interaction.followup.send(f"❌ {erro}")
        return
    await registrar_warn(interaction.guild, membro.id, interaction.user.id, motivo)
    total = len(warns_ativos(membro.id))
    try:
        await membro.send(f"⚠️ **{NOME_SERVIDOR}** — warn #{total}.\n**Motivo:** {motivo}")
    except Exception:
        pass
    await log_punicao(interaction.guild, membro, interaction.user, f"Warn #{total}", motivo, tipo="mute")
    extra = await escalar_warn(interaction.guild, membro, total)
    await interaction.followup.send(f"⚠️ {membro.mention} recebeu o warn **#{total}**.{extra}")

@comando(name="warns", description="Mostra os warns ativos de um membro.")
@exige(moderate_members=True)
async def warns_slash(interaction: discord.Interaction, membro: discord.Member):
    lista = warns_ativos(membro.id)
    if not lista:
        await interaction.response.send_message(f"✅ {membro.mention} não tem warns ativos.", ephemeral=True)
        return
    linhas = [f"**#{i}** — <t:{w['quando']}:d> por <@{w['staff']}>: {w['motivo'][:100]}" for i, w in enumerate(lista[:15], 1)]
    await interaction.response.send_message(f"⚠️ **{len(lista)} warn(s)** de {membro.mention}:\n" + "\n".join(linhas), ephemeral=True)

@comando(name="limpar_warns", description="Apaga todos os warns de um membro.")
@exige(administrator=True)
async def limpar_warns_slash(interaction: discord.Interaction, membro: discord.Member):
    await interaction.response.defer(ephemeral=True)
    n = await limpar_warns(membro.id)
    await interaction.followup.send(f"🧹 {n} warn(s) apagado(s).")

# ==================== COMANDOS DE SEGURANÇA ====================
@comando(name="raid", description="Liga, desliga ou consulta o modo anti-raid.")
@app_commands.choices(acao=[
    app_commands.Choice(name="Ligar", value="ligar"),
    app_commands.Choice(name="Desligar", value="desligar"),
    app_commands.Choice(name="Status", value="status"),
])
@exige(administrator=True)
async def raid_slash(interaction: discord.Interaction, acao: app_commands.Choice[str]):
    await interaction.response.defer(ephemeral=True)
    guild = interaction.guild
    if acao.value == "ligar":
        await ativar_raid(guild, "Ligado manualmente", por=interaction.user)
        await interaction.followup.send(f"🚨 Modo anti-raid ligado por {RAID_DURACAO_MIN} min.")
    elif acao.value == "desligar":
        ok = raid_ativo() and await desativar_raid(guild, por=interaction.user)
        await interaction.followup.send("✅ Modo anti-raid desligado." if ok else "ℹ️ Não estava ligado.")
    else:
        await interaction.followup.send(f"🔴 ATIVO — {bot.raid_expulsos} barrada(s)." if raid_ativo() else "🟢 Desligado.")

@comando(name="lockdown", description="Trava o chat.")
@exige(administrator=True)
async def lockdown_slash(interaction: discord.Interaction, canal: Optional[discord.TextChannel] = None, motivo: str = "Lockdown manual"):
    await interaction.response.defer(ephemeral=True)
    guild = interaction.guild
    n = await travar_canais(guild, [canal] if canal else list(guild.text_channels), f"{interaction.user.name} | {motivo}")
    await interaction.followup.send(f"🔒 {n} canal(is) travado(s). Use `/unlock` para liberar.")

@comando(name="unlock", description="Libera o chat travado pelo /lockdown.")
@exige(administrator=True)
async def unlock_slash(interaction: discord.Interaction, canal: Optional[discord.TextChannel] = None):
    await interaction.response.defer(ephemeral=True)
    n = await destravar_canais(interaction.guild, [canal] if canal else None)
    await interaction.followup.send(f"🔓 {n} canal(is) liberado(s).")

@comando(name="limpar", description="Apaga mensagens do canal atual.")
@exige(manage_messages=True)
async def limpar_slash(interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 100], membro: Optional[discord.Member] = None):
    await interaction.response.defer(ephemeral=True)
    kwargs = {"limit": quantidade}
    if membro:
        kwargs["check"] = lambda m: m.author.id == membro.id
    try:
        apagadas = await interaction.channel.purge(**kwargs)
        await interaction.followup.send(f"🧹 {len(apagadas)} mensagem(ns) apagada(s).")
    except discord.HTTPException:
        await interaction.followup.send("❌ Não consegui apagar.")

@comando(name="slowmode", description="Define o modo lento de um canal.")
@exige(manage_channels=True)
async def slowmode_slash(interaction: discord.Interaction, segundos: app_commands.Range[int, 0, 21600], canal: Optional[discord.TextChannel] = None):
    await interaction.response.defer(ephemeral=True)
    alvo = canal or interaction.channel
    try:
        await alvo.edit(slowmode_delay=segundos, reason=f"{interaction.user.name} | /slowmode")
        await interaction.followup.send(f"🐢 Modo lento de {alvo.mention}: **{segundos}s**.")
    except discord.HTTPException:
        await interaction.followup.send("❌ Não consegui mudar o modo lento.")

@comando(name="status", description="Mostra o estado do bot.")
@exige(moderate_members=True)
async def status_slash(interaction: discord.Interaction):
    guild = interaction.guild
    embed = discord.Embed(title=f"🛡️ {NOME_SERVIDOR} - Status", color=COR, timestamp=discord.utils.utcnow())
    embed.add_field(name="Anti-Raid", value="🔴 ATIVO" if raid_ativo() else "🟢 Desligado", inline=True)
    embed.add_field(name="Ping", value=f"{round(bot.latency * 1000)} ms", inline=True)
    embed.add_field(name="Banco", value="✅ ok" if bot.banco_carregado else "⚠️ erro", inline=True)
    rodape(embed, guild)
    await interaction.response.send_message(embed=embed, ephemeral=True)

# ==================== IMAGENS BLOQUEADAS ====================
@comando(name="bloquear_imagem", description="Bloqueia uma imagem.")
@exige(administrator=True)
async def bloquear_imagem_slash(interaction: discord.Interaction, imagem: discord.Attachment, nome: Optional[str] = None):
    await interaction.response.defer(ephemeral=True)
    _, texto = await registrar_imagem(interaction.guild, interaction.user, await imagem.read(), nome)
    await interaction.followup.send(texto)

@comando(name="desbloquear_imagem", description="Tira uma imagem da lista de bloqueadas.")
@exige(administrator=True)
async def desbloquear_imagem_slash(interaction: discord.Interaction, nome: str):
    await interaction.response.defer(ephemeral=True)
    _, texto = await remover_imagem(nome)
    await interaction.followup.send(texto)

@desbloquear_imagem_slash.autocomplete("nome")
async def autocompletar_imagens(interaction: discord.Interaction, atual: str):
    if not interaction.permissions.administrator:
        return []
    atual = atual.lower()
    nomes = sorted({e["nome"] for e in bot.imagens_registradas.values() if atual in e["nome"].lower()})
    return [app_commands.Choice(name=n[:100], value=n[:100]) for n in nomes[:25]]

@comando(name="listar_imagens", description="Mostra as imagens bloqueadas.")
@exige(administrator=True)
async def listar_imagens_slash(interaction: discord.Interaction):
    entradas = sorted(bot.imagens_registradas.values(), key=lambda e: e["quando"])
    linhas = [f"• **{e['nome']}** — <@{e['por']}> — <t:{e['quando']}:d>" for e in entradas]
    await interaction.response.send_message("\n".join(linhas) or "_Nenhuma imagem bloqueada._", ephemeral=True)

@comando(name="testar_imagem", description="Testa os hashes de uma imagem.")
@exige(administrator=True)
async def testar_imagem_slash(interaction: discord.Interaction, imagem: discord.Attachment):
    await interaction.response.defer(ephemeral=True)
    frames, achado, menor = await asyncio.get_running_loop().run_in_executor(None, avaliar_imagem, await imagem.read())
    if not frames:
        await interaction.followup.send("❌ Não consegui ler.")
        return
    h = frames[0]
    msg = f"```\naverage: {h['average']}\nphash:   {h['phash']}\ndhash:   {h['dhash']}\n```"
    msg += f"\n🚫 **Bloqueada:** `{achado[0]}` (dist {achado[2]})" if achado else f"\n✅ **Liberada** (mais próxima: {menor})"
    await interaction.followup.send(msg)

# ==================== OUTROS PAINÉIS E UTILIDADES ====================
@comando(name="painel_verificacao", description="Envia o painel de verificação.")
@exige(administrator=True)
async def painel_verificacao_slash(interaction: discord.Interaction):
    if not CARGO_VERIFICADO or interaction.guild.get_role(CARGO_VERIFICADO) is None:
        await interaction.response.send_message("❌ Preencha CARGO_VERIFICADO.", ephemeral=True)
        return
    embed = discord.Embed(title=f"✅ VERIFICAÇÃO - {NOME_SERVIDOR}", description="Clique abaixo para se verificar.", color=COR)
    await interaction.channel.send(embed=embed, view=ViewVerificar())
    await interaction.response.send_message("✅ Painel enviado!", ephemeral=True)

@comando(name="setup", description="Cria os canais de logs (privados).")
@exige(administrator=True)
async def setup_slash(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    criados = []
    for tipo in CANAIS_LOG:
        bot.falha_log.pop(tipo, None)
        if achar_canal_log(interaction.guild, tipo) is None:
            c = await obter_canal_log(interaction.guild, tipo, criar=True)
            if c:
                criados.append(c.mention)
    await interaction.followup.send("✅ Setup concluído!" + (f" Criados: {', '.join(criados)}" if criados else ""))

@comando(name="avatar", description="Mostra o avatar de alguém.")
async def avatar_slash(interaction: discord.Interaction, membro: Optional[discord.Member] = None):
    alvo = membro or interaction.user
    embed = discord.Embed(title=f"🖼️ Avatar de {alvo.display_name}", color=COR)
    embed.set_image(url=alvo.display_avatar.replace(size=1024).url)
    await interaction.response.send_message(embed=embed)

@comando(name="userinfo", description="Mostra informações de um membro.")
async def userinfo_slash(interaction: discord.Interaction, membro: Optional[discord.Member] = None):
    alvo = membro or interaction.user
    embed = discord.Embed(title=f"👤 {alvo.display_name}", color=alvo.color if alvo.color.value else discord.Colour(COR))
    embed.set_thumbnail(url=alvo.display_avatar.url)
    embed.add_field(name="🆔 ID", value=f"`{alvo.id}`", inline=True)
    embed.add_field(name="📅 Conta criada", value=discord.utils.format_dt(alvo.created_at, "R"), inline=True)
    registro = bot.banco.dados["xp"].get(str(alvo.id))
    if registro:
        embed.add_field(name="⭐ Nível", value=f"{calcular_nivel(registro[0])[0]} ({registro[0]} XP)", inline=True)
    await interaction.response.send_message(embed=embed)

@comando(name="serverinfo", description="Mostra informações do servidor.")
async def serverinfo_slash(interaction: discord.Interaction):
    g = interaction.guild
    embed = discord.Embed(title=f"🏰 {g.name}", color=COR)
    if g.icon:
        embed.set_thumbnail(url=g.icon.url)
    embed.add_field(name="👑 Dono", value=f"<@{g.owner_id}>", inline=True)
    embed.add_field(name="👥 Membros", value=str(g.member_count), inline=True)
    await interaction.response.send_message(embed=embed)

@comando(name="say", description="Faz o bot enviar uma mensagem.")
@exige(manage_messages=True)
async def say_slash(interaction: discord.Interaction, mensagem: app_commands.Range[str, 1, 1900], canal: Optional[discord.TextChannel] = None):
    destino = canal or interaction.channel
    await destino.send(mensagem.replace("\\n", "\n"), allowed_mentions=discord.AllowedMentions.none())
    await interaction.response.send_message(f"✅ Enviado em {destino.mention}.", ephemeral=True)

@comando(name="embed", description="Envia um embed personalizado.")
@exige(manage_messages=True)
async def embed_slash(interaction: discord.Interaction, titulo: str, descricao: str, cor: Optional[str] = None,
                      imagem: Optional[str] = None, canal: Optional[discord.TextChannel] = None):
    valor_cor = int(cor.strip().lstrip("#"), 16) if cor else COR
    embed = discord.Embed(title=titulo, description=descricao.replace("\\n", "\n"), color=valor_cor)
    if imagem and imagem.lower().startswith(("http://", "https://")):
        embed.set_image(url=imagem)
    await (canal or interaction.channel).send(embed=embed)
    await interaction.response.send_message("✅ Embed enviado!", ephemeral=True)

# ==================== /cargofixo ====================
cargofixo_grupo = app_commands.Group(
    name="cargofixo", description="Cargos que voltam quando a pessoa sai e entra", guild_only=True,
    default_permissions=discord.Permissions(manage_roles=True)
)

@cargofixo_grupo.command(name="adicionar", description="Adiciona um cargo à lista.")
@exige_exec(manage_roles=True)
async def cargofixo_adicionar(interaction: discord.Interaction, cargo: discord.Role):
    await interaction.response.defer(ephemeral=True)
    if not bot.banco_carregado or not cargo_seguro(interaction.guild, cargo):
        await interaction.followup.send("❌ Não posso usar esse cargo agora.")
        return
    lista = bot.banco.dados.setdefault("cargos_fixos", [])
    if cargo.id not in lista:
        lista.append(cargo.id)
        await bot.banco.salvar(interaction.guild)
    await interaction.followup.send(f"✅ {cargo.mention} adicionado.")

@cargofixo_grupo.command(name="listar", description="Mostra os cargos da lista.")
@exige_exec(manage_roles=True)
async def cargofixo_listar(interaction: discord.Interaction):
    lista = bot.banco.dados.setdefault("cargos_fixos", [])
    await interaction.response.send_message("\n".join(f"• <@&{i}>" for i in lista) or "Nenhum.", ephemeral=True)

@cargofixo_grupo.command(name="remover", description="Tira um cargo da lista.")
@exige_exec(manage_roles=True)
async def cargofixo_remover(interaction: discord.Interaction, cargo: discord.Role):
    await interaction.response.defer(ephemeral=True)
    lista = bot.banco.dados.setdefault("cargos_fixos", [])
    if cargo.id in lista:
        lista.remove(cargo.id)
        await bot.banco.salvar(interaction.guild)
    await interaction.followup.send(f"✅ {cargo.mention} removido.")

# ==================== COMANDOS POR PREFIXO ( ! e ? ) ====================
SEM_MOTIVO = "Sem motivo especificado"

async def responder(ctx, texto):
    try:
        await ctx.send(texto[:1900], allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass

async def pode_punir(ctx, alvo):
    erro = checar_hierarquia(SimpleNamespace(guild=ctx.guild, user=ctx.author), alvo)
    if erro:
        await responder(ctx, f"❌ {erro}")
    return not erro

@bot.command(name="mute", aliases=["mutar"])
@commands.guild_only()
@commands.has_permissions(moderate_members=True)
async def prefixo_mute(ctx, membro: discord.Member, tempo: str = "10m", *, motivo: str = ""):
    segundos = int(tempo) * 60 if tempo.isdecimal() else parse_duracao(tempo)
    if segundos is None:
        motivo, segundos = f"{tempo} {motivo}".strip(), 600
    if not await pode_punir(ctx, membro):
        return
    minutos = max(1, min(segundos // 60, 40320))
    ok = await aplicar_mute(ctx.guild, membro, ctx.author, minutos, motivo or SEM_MOTIVO, "Mute (Comando)")
    await responder(ctx, f"✅ {membro.mention} silenciado por {formatar_duracao(minutos)}." if ok else "❌ Falha ao silenciar.")

@bot.command(name="unmute", aliases=["desmutar"])
@commands.guild_only()
@commands.has_permissions(moderate_members=True)
async def prefixo_unmute(ctx, membro: discord.Member):
    if not await pode_punir(ctx, membro) or not membro.is_timed_out():
        return
    await membro.timeout(None, reason=f"{ctx.author.name} | Unmute")
    await responder(ctx, f"✅ {membro.mention} desmutado.")

@bot.command(name="kick", aliases=["expulsar"])
@commands.guild_only()
@commands.has_permissions(kick_members=True)
async def prefixo_kick(ctx, membro: discord.Member, *, motivo: str = SEM_MOTIVO):
    if await pode_punir(ctx, membro) and await executar_expulsao(ctx.guild, membro, ctx.author, motivo, "Expulsão (Comando)"):
        await responder(ctx, f"👢 {membro.mention} foi expulso.")
        await contar_acao_staff(ctx.guild, ctx.author, "kick", membro.id)

@bot.command(name="ban", aliases=["banir"])
@commands.guild_only()
@commands.has_permissions(ban_members=True)
async def prefixo_ban(ctx, usuario: discord.User, *, motivo: str = SEM_MOTIVO):
    alvo = ctx.guild.get_member(usuario.id) or usuario
    if await pode_punir(ctx, alvo) and await executar_banimento(ctx.guild, alvo, ctx.author, motivo, "Banimento (Comando)"):
        await responder(ctx, f"🔨 {usuario.mention} foi banido.")
        await contar_acao_staff(ctx.guild, ctx.author, "ban", usuario.id)

@bot.command(name="unban", aliases=["desbanir"])
@commands.guild_only()
@commands.has_permissions(ban_members=True)
async def prefixo_unban(ctx, usuario: discord.User, *, motivo: str = SEM_MOTIVO):
    await ctx.guild.unban(usuario, reason=f"{ctx.author.name} | {motivo}"[:480])
    await responder(ctx, f"✅ `{usuario.id}` foi desbanido.")

@bot.command(name="warn", aliases=["avisar"])
@commands.guild_only()
@commands.has_permissions(moderate_members=True)
async def prefixo_warn(ctx, membro: discord.Member, *, motivo: str):
    if not await pode_punir(ctx, membro):
        return
    await registrar_warn(ctx.guild, membro.id, ctx.author.id, motivo)
    total = len(warns_ativos(membro.id))
    extra = await escalar_warn(ctx.guild, membro, total)
    await responder(ctx, f"⚠️ {membro.mention} recebeu o warn **#{total}**.{extra}")

@bot.command(name="limpar", aliases=["clear"])
@commands.guild_only()
@commands.has_permissions(manage_messages=True)
async def prefixo_limpar(ctx, quantidade: int):
    if 1 <= quantidade <= 100:
        apagadas = await ctx.channel.purge(limit=quantidade + 1)
        await ctx.send(f"🧹 {max(0, len(apagadas) - 1)} apagada(s).", delete_after=5)

@bot.command(name="ajuda", aliases=["help"])
@commands.guild_only()
@commands.has_permissions(moderate_members=True)
async def prefixo_ajuda(ctx):
    await responder(ctx, f"🛡️ **Comandos {NOME_SERVIDOR} (! ou ?)**\n`?mute`, `?unmute`, `?kick`, `?ban`, `?unban`, `?warn`, `?limpar`")

# ==================== /temp cargo e /set cargo ====================
CARGOS_QUE_GERENCIAM = {1419480774964674660}

def pode_gerenciar_cargos():
    async def checar(interaction: discord.Interaction):
        return interaction.user.id == interaction.guild.owner_id or any(r.id in CARGOS_QUE_GERENCIAM for r in interaction.user.roles)
    return app_commands.check(checar)

temp_grupo = app_commands.Group(name="temp", description="Cargos temporários", guild_only=True)
set_grupo = app_commands.Group(name="set", description="Dar ou tirar cargos", guild_only=True)

def cargos_temp():
    return bot.banco.dados.setdefault("cargos_temp", {})

async def validar_cargo(interaction, membro, cargo):
    guild, autor = interaction.guild, interaction.user
    if not bot.banco_carregado or not cargo_seguro(guild, cargo):
        await interaction.followup.send("❌ Não posso usar esse cargo.")
        return False
    if autor.id != guild.owner_id and cargo >= autor.top_role:
        await interaction.followup.send("❌ Você só pode mexer em cargos abaixo do seu.")
        return False
    return True

@temp_grupo.command(name="cargo", description="Dá um cargo por um tempo determinado.")
@pode_gerenciar_cargos()
async def temp_cargo(interaction: discord.Interaction, membro: discord.Member, cargo: discord.Role, tempo: str):
    await interaction.response.defer(ephemeral=True)
    segundos = parse_duracao(tempo)
    if not segundos or not await validar_cargo(interaction, membro, cargo):
        return
    await membro.add_roles(cargo, reason=f"Cargo temporário por {interaction.user.name}")
    fim = int(time.time()) + segundos
    cargos_temp()[f"{membro.id}:{cargo.id}"] = fim
    await bot.banco.salvar(interaction.guild)
    await interaction.followup.send(f"✅ {membro.mention} recebeu {cargo.mention} até <t:{fim}:f>.")

@set_grupo.command(name="cargo", description="Dá um cargo permanente.")
@pode_gerenciar_cargos()
async def set_cargo(interaction: discord.Interaction, membro: discord.Member, cargo: discord.Role):
    await interaction.response.defer(ephemeral=True)
    if not await validar_cargo(interaction, membro, cargo):
        return
    await membro.add_roles(cargo, reason=f"/set cargo por {interaction.user.name}")
    await interaction.followup.send(f"✅ {membro.mention} recebeu {cargo.mention}.")

@set_grupo.command(name="remover", description="Tira um cargo.")
@pode_gerenciar_cargos()
async def set_remover(interaction: discord.Interaction, membro: discord.Member, cargo: discord.Role):
    await interaction.response.defer(ephemeral=True)
    if not await validar_cargo(interaction, membro, cargo):
        return
    await membro.remove_roles(cargo, reason=f"/set remover por {interaction.user.name}")
    await interaction.followup.send(f"✅ {cargo.mention} removido de {membro.mention}.")

bot.tree.add_command(temp_grupo, guild=GUILD_OBJ)
bot.tree.add_command(set_grupo, guild=GUILD_OBJ)
bot.tree.add_command(cargofixo_grupo, guild=GUILD_OBJ)

@tasks.loop(seconds=30)
async def vencer_cargos_temp():
    guild = bot.get_guild(GUILD_ID)
    if not bot.banco_carregado or guild is None:
        return
    for chave, fim in list(cargos_temp().items()):
        if fim > time.time():
            continue
        uid, cid = map(int, chave.split(":"))
        membro, cargo = guild.get_member(uid), guild.get_role(cid)
        if membro and cargo and cargo in membro.roles:
            try:
                await membro.remove_roles(cargo, reason="Cargo temporário venceu")
            except discord.HTTPException:
                continue
        cargos_temp().pop(chave, None)
        bot.banco.sujo = True

@bot.listen("on_ready")
async def iniciar_cargos_temp():
    if not vencer_cargos_temp.is_running():
        vencer_cargos_temp.start()

# ===================== INÍCIO =====================
if __name__ == "__main__":
    if not GUILD_ID:
        raise SystemExit("❌ Preencha o GUILD_ID (ID do servidor KNIGHT STORE) no topo do arquivo antes de ligar o bot.")
    TOKEN = os.getenv("TOKEN")
    if not TOKEN:
        raise SystemExit("❌ Variável de ambiente TOKEN não encontrada.")
    Thread(target=run_server, daemon=True).start()
    bot.run(TOKEN)
