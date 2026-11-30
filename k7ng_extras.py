# -*- coding: utf-8 -*-
"""
K7NG EXTRAS  —  plug-in do bot.py (não precisa mexer no resto do código)

O QUE ELE ADICIONA / CORRIGE
  1) LOGS no estilo Loritta (mensagem editada/apagada, perfil com foto antiga x nova, cargos, canais,
     convites, emojis, voz, enquetes, eventos, AutoMod do Discord, webhooks...), cada um no seu canal,
     criados sozinhos dentro da categoria CATEGORIA_LOGS.
  2) AutoMod (do bot e do Discord): TUDO vai para o #logs-geral. Os canais de automod deixam de existir.
  3) SORTEIOS com painel de abas (igual Loritta): Aparência, Geral, Cargos, Entradas Extras,
     Requisitos (ex.: mínimo de mensagens enviadas HOJE) e Miscelânea. Participação por botão.
  4) SERVER STATS: categoria com canais de voz travados (data, membros, boosts, em call...).
  5) Remove o anti-spam de emoji e corrige o XP (faltavam as configurações dele no bot.py).

COMO LIGAR (2 linhas, no FINAL do bot.py, logo antes de `bot.run(TOKEN)`):
        import k7ng_extras
        k7ng_extras.instalar(globals())
"""
import asyncio
import datetime
import random
import re
import time
import unicodedata
from io import BytesIO
from typing import Optional

import discord
from discord import app_commands
from discord.ext import tasks
from PIL import Image, ImageDraw, ImageFont

# ======================================================================
# ⚙️ CONFIGURAÇÃO (é só aqui que você mexe)
# ======================================================================
# Categoria (ou qualquer canal dentro dela) onde o bot cria os canais de log novos.
CATEGORIA_LOGS = 1475143376973205726
CRIAR_CANAIS_AO_LIGAR = True      # True = ao ligar, o bot já cria os canais de log que faltam
TUDO_NO_GERAL = False             # True = TODOS os logs novos vão para o mesmo canal do "geral" (nenhum canal novo é criado)
CARTAO_MENSAGEM = True            # imagem estilo Loritta no fim dos logs de mensagem editada/apagada
RELATORIO_AO_LIGAR = True         # ao ligar, o bot manda no #logs-geral um relatório do que carregou (ou falhou)

LOG_MENSAGEM_SEM_CACHE = True     # avisa quando apagam mensagem antiga (que o bot não guardou o texto)
LOG_VOTOS_ENQUETE = True          # registra cada voto/remoção de voto nas enquetes

# tipo: (ID do canal, nome do canal, descrição). ID 0 = o bot acha pelo nome ou cria.
# Quer juntar vários logs num canal só? Coloque o mesmo ID em todos. (Os logs que já existiam no bot.py
# — ban, mute, geral, mensagens, membros, voz, servidor, ticket — continuam sendo configurados lá.)
LOGS_NOVOS = {
    "moderacao": (0, "logs-moderacao", "Limpezas, modo lento, lockdown, raid e outras ações de moderação."),
    "antinuke":  (0, "logs-antinuke",  "Anti-nuke, anti-raid, bots barrados e permissões perigosas bloqueadas."),
    "convites":  (0, "logs-convites",  "Convites criados e apagados."),
    "cargos":    (0, "logs-cargos",    "Cargos criados, editados (nome, cor, permissões) e apagados."),
    "canais":    (0, "logs-canais",    "Canais, tópicos (threads) e permissões de canais."),
    "emojis":    (0, "logs-emojis",    "Emojis, figurinhas e sons do servidor."),
    "eventos":   (0, "logs-eventos",   "Eventos agendados e palcos (stage)."),
    "enquetes":  (0, "logs-enquetes",  "Enquetes criadas, votos e resultados."),
    "webhooks":  (0, "logs-webhooks",  "Webhooks, integrações e apps."),
}
# Os 4 canais de automod antigos deixam de ser usados (apague os canais antigos à mão se quiser).
LOGS_ANTIGOS_REMOVIDOS = ("automod_all", "automod_spam", "automod_links", "automod_profile", "automod")

# ---------- Configurações do XP que estavam FALTANDO no bot.py (só valem se o bot.py não tiver as dele) ----------
XP_PADROES = {
    "XP_ATIVADO": True,
    "XP_POR_MENSAGEM": (15, 25),     # XP aleatório entre esses dois números
    "XP_COOLDOWN_SEG": 60,           # 1 mensagem por minuto rende XP
    "CANAIS_SEM_XP": set(),          # IDs de canais que não dão XP. Ex.: {123, 456}
    "RECOMPENSAS_NIVEL": {},         # {nível: ID do cargo}. Ex.: {5: 111, 10: 222}
    "SO_MAIOR_CARGO_NIVEL": True,    # True = fica só com o cargo do maior nível
}

# ---------- Sorteios ----------
SORTEIO_MSG_MIN_CARACTERES = 3       # mensagem só conta para o requisito "mensagens hoje" se tiver isso de letras (ou anexo)
SORTEIO_MAX_EXTRAS = 10              # máximo de cargos com entradas extras por sorteio
SORTEIO_COR_PADRAO = 0x29A6FE

# ---------- Server Stats ----------
STATS_TITULO = "📊 SERVER STATS 📊"
STATS_CONVITE = ""                   # Ex.: ".gg/k7ng". Vazio = usa o convite personalizado do servidor (se tiver) ou não cria
STATS_USAR_PRESENCAS = False         # 🟢 online / ⛔ ocupado / 🌙 ausente. Precisa ligar "Presence Intent" no Portal E no bot.py (veja o aviso)
STATS_AUTO_CRIAR = True               # cria a categoria de stats sozinho na primeira vez que o bot liga (depois use /stats)
STATS_INTERVALO_MIN = 10             # de quanto em quanto tempo atualiza (o Discord só deixa renomear canal ~2x a cada 10 min)

FUSO = datetime.timezone(datetime.timedelta(hours=-3))   # horário de Brasília

# ======================================================================
# 🔌 LIGAÇÃO COM O bot.py  (não mexa daqui para baixo)
# ======================================================================
_NOMES_DO_BOT = [
    "bot", "GUILD_ID", "GUILD_OBJ", "NOME_SERVIDOR", "COR", "COR_VERDE", "COR_AMARELA", "CARGO_VERIFICADO",
    "CANAL_TICKETS", "CANAL_SORTEIOS", "SORTEIO_PESO_BOOSTER", "EMOJI_SORTEIO", "CANAIS_LOG", "sorteio_grupo",
    "MAX_LINHAS", "MIN_LETRAS_CAPS", "MAX_CAPS_PCT", "REPETICAO_RE", "COMANDOS_SEM_LOG",
    "cortar", "bloco", "avatar_de", "parse_duracao", "achar_canal_texto", "obter_canal_log", "obter_canal_privado",
    "obter_categoria", "ids_canais_log", "calcular_nivel", "esquecer_registros_apagados", "_fonte", "exige",
]
_ORIG = {}   # funções originais do bot.py que a gente "embrulha" (dar_xp, finalizar_sorteio)
_NS = {}
_STATUS = {}   # etapa da instalação -> 'ok' ou o erro


def _injetar(ns):
    """Copia os nomes do bot.py para cá (assim as funções daqui enxergam bot, COR, cortar...)."""
    global _NS
    _NS = ns
    faltando = []
    for nome in _NOMES_DO_BOT:
        if nome in ns:
            globals()[nome] = ns[nome]
        else:
            faltando.append(nome)
    if faltando:
        print(f"[Extras] ⚠️ Não achei no bot.py: {', '.join(faltando)} (o que depender deles não vai funcionar)")


# ======================================================================
# 🧰 UTILIDADES
# ======================================================================
def _guild():
    return bot.get_guild(GUILD_ID)


def _dur_seg(seg):
    """86400 -> '1d' • 5400 -> '1h 30min' • 0 -> 'Nunca'."""
    seg = int(seg or 0)
    if seg <= 0:
        return "Nunca"
    partes = []
    for nome, v in (("d", 86400), ("h", 3600), ("min", 60), ("s", 1)):
        if seg >= v:
            q, seg = divmod(seg, v)
            partes.append(f"{q}{nome}")
    return " ".join(partes[:2])


def _dur_compacta(seg):
    """90000 -> '1d1h' (formato que o parse_duracao entende)."""
    seg, saida = int(seg), ""
    for suf, v in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        if seg >= v:
            q, seg = divmod(seg, v)
            saida += f"{q}{suf}"
    return saida or "1d"


def _ts(seg, estilo="R"):
    return f"<t:{int(seg)}:{estilo}>"


_PERMS_PT = {
    "administrator": "Administrador", "manage_guild": "Gerenciar servidor", "manage_roles": "Gerenciar cargos",
    "manage_channels": "Gerenciar canais", "manage_webhooks": "Gerenciar webhooks", "manage_messages": "Gerenciar mensagens",
    "manage_nicknames": "Gerenciar apelidos", "manage_threads": "Gerenciar tópicos", "manage_events": "Gerenciar eventos",
    "manage_expressions": "Gerenciar expressões", "manage_emojis_and_stickers": "Gerenciar emojis e figurinhas",
    "ban_members": "Banir membros", "kick_members": "Expulsar membros", "moderate_members": "Silenciar membros",
    "view_audit_log": "Ver registro de auditoria", "mention_everyone": "Mencionar @everyone", "view_channel": "Ver canal",
    "read_messages": "Ver canal", "send_messages": "Enviar mensagens", "send_messages_in_threads": "Enviar em tópicos",
    "embed_links": "Inserir links", "attach_files": "Anexar arquivos", "add_reactions": "Adicionar reações",
    "use_external_emojis": "Usar emojis externos", "external_emojis": "Usar emojis externos",
    "read_message_history": "Ver histórico de mensagens", "connect": "Conectar", "speak": "Falar", "stream": "Transmitir",
    "mute_members": "Silenciar em voz", "deafen_members": "Ensurdecer em voz", "move_members": "Mover membros",
    "use_voice_activation": "Detecção de voz", "priority_speaker": "Voz prioritária",
    "create_instant_invite": "Criar convites", "change_nickname": "Alterar apelido",
    "create_public_threads": "Criar tópicos públicos", "create_private_threads": "Criar tópicos privados",
    "use_application_commands": "Usar comandos de apps", "send_tts_messages": "Enviar TTS",
    "send_polls": "Criar enquetes", "send_voice_messages": "Enviar mensagens de voz",
}


def _perm_pt(nome):
    return _PERMS_PT.get(nome, nome.replace("_", " ").capitalize())


_ROTULOS = {
    "name": "Nome", "topic": "Tópico", "nsfw": "NSFW", "rate_limit_per_user": "Modo lento (s)", "slowmode_delay": "Modo lento (s)",
    "bitrate": "Bitrate", "user_limit": "Limite de usuários", "color": "Cor", "colour": "Cor", "hoist": "Exibir separado",
    "mentionable": "Mencionável", "icon": "Ícone", "description": "Descrição", "archived": "Arquivado", "locked": "Trancado",
    "auto_archive_duration": "Arquivar após (min)", "verification_level": "Nível de verificação", "afk_timeout": "Tempo AFK (s)",
    "afk_channel": "Canal AFK", "system_channel": "Canal do sistema", "rules_channel": "Canal de regras",
    "public_updates_channel": "Canal de atualizações", "default_notifications": "Notificações padrão",
    "explicit_content_filter": "Filtro de conteúdo", "preferred_locale": "Idioma", "vanity_url_code": "Convite personalizado",
    "banner": "Banner", "splash": "Splash", "owner": "Dono", "mfa_level": "2FA exigido", "rtc_region": "Região de voz",
    "video_quality_mode": "Qualidade de vídeo", "privacy_level": "Privacidade", "location": "Local", "status": "Status",
    "enabled": "Ativada", "invitable": "Aberto a convites", "available": "Disponível", "tags": "Tags", "default_auto_archive_duration": "Arquivamento padrão (min)",
}
_CHAVES_RUIDO = {"position", "id", "type", "flags"}


def _fmt_valor(chave, v):
    if v is None:
        return "`—`"
    if isinstance(v, bool):
        return "`Sim`" if v else "`Não`"
    if isinstance(v, discord.Colour):
        return f"`#{v.value:06x}`"
    if chave in ("color", "colour") and isinstance(v, int):
        return f"`#{v:06x}`"
    if isinstance(v, (list, tuple, set)):
        return "`" + cortar(", ".join(str(getattr(i, "name", i)) for i in v) or "—", 80) + "`"
    mencao = getattr(v, "mention", None)
    if mencao:
        return mencao
    nome = getattr(v, "name", None)
    if nome and not isinstance(v, str):
        return f"`{cortar(str(nome), 80)}`"
    return f"`{cortar(str(v), 80).replace('`', chr(39))}`"


def _descrever_mudancas(entry, limite=12):
    """Resume o que mudou numa entrada do Registro de Auditoria (antes ➜ depois), em português."""
    try:
        antes, depois = dict(entry.before), dict(entry.after)
    except Exception:
        return ""
    linhas = []
    for chave in dict.fromkeys(list(depois) + list(antes)):
        if chave in _CHAVES_RUIDO:
            continue
        a, d = antes.get(chave), depois.get(chave)
        if a == d:
            continue
        if chave == "overwrites":
            linhas.append("🔐 As permissões de cargos/membros no canal foram alteradas")
            continue
        if isinstance(a, discord.Permissions) or isinstance(d, discord.Permissions):
            pa = {k for k, v in (a if a is not None else discord.Permissions.none()) if v}
            pd = {k for k, v in (d if d is not None else discord.Permissions.none()) if v}
            ganhou = sorted(_perm_pt(p) for p in pd - pa)
            perdeu = sorted(_perm_pt(p) for p in pa - pd)
            if ganhou:
                linhas.append("➕ **Permissões:** " + ", ".join(ganhou))
            if perdeu:
                linhas.append("➖ **Permissões:** " + ", ".join(perdeu))
            continue
        rotulo = _ROTULOS.get(chave, chave.replace("_", " ").capitalize())
        linhas.append(f"**{rotulo}:** {_fmt_valor(chave, a)} ➜ {_fmt_valor(chave, d)}")
    return "\n".join(linhas[:limite])


def _nome_alvo(entry):
    for lado in (entry.after, entry.before):
        nome = getattr(lado, "name", None)
        if nome:
            return str(nome)
    return "?"


# ======================================================================
# 🎨 ENVIO DE LOGS NO ESTILO LORITTA
#     (autor no topo com foto + @usuario, frase com emoji, "**Rótulo:** valor", IDs no rodapé)
# ======================================================================
async def enviar_log(guild, tipo, titulo, descricao="", campos=None, cor=None, usuario=None, arquivo=None,
                     canal=None, ids=None, imagem=None, miniatura=None):
    """
    Substitui o enviar_log do bot.py (mesmos parâmetros, mais alguns opcionais).
      titulo  = a frase principal ("📝 @fulano editou uma mensagem de texto")
      campos  = [("Canal de texto", "#geral", True), ...]  -> viram linhas "**Canal de texto:** #geral"
      ids     = {"ID da mensagem": 123}  -> aparecem no rodapé
    """
    canal = canal or await obter_canal_log(guild, tipo)
    if canal is None:
        return None

    blocos = []
    if titulo:
        blocos.append(str(titulo))
    if descricao:
        blocos.append(str(descricao))
    ultimo_curto = False
    for item in (campos or []):
        nome, valor = item[0], item[1]
        valor = "—" if valor in (None, "") else str(valor)
        longo = "\n" in valor or len(valor) > 70 or valor.startswith("```")
        linha = f"**{nome}:**\n{valor}" if longo else f"**{nome}:** {valor}"
        if not longo and ultimo_curto and blocos:
            blocos[-1] += "\n" + linha        # linhas curtas ficam coladas (igual Loritta)
        else:
            blocos.append(linha)
        ultimo_curto = not longo

    embed = discord.Embed(description=cortar("\n\n".join(blocos), 4000) or None,
                          color=COR if cor is None else cor, timestamp=discord.utils.utcnow())
    rodape = []
    if usuario is not None:
        embed.set_author(name=f"@{getattr(usuario, 'name', usuario.id)}", icon_url=avatar_de(usuario))
        rodape.append(f"ID do usuário: {usuario.id}")
    for chave, valor in (ids or {}).items():
        rodape.append(f"{chave}: {valor}")
    embed.set_footer(text=cortar(" • ".join(rodape) or f"{NOME_SERVIDOR} • Logs", 2000),
                     icon_url=guild.icon.url if guild.icon else None)
    if imagem:
        embed.set_image(url=imagem)
    if miniatura:
        embed.set_thumbnail(url=miniatura)
    try:
        return await canal.send(embed=embed, file=arquivo, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"[Aviso] Não consegui enviar o log '{tipo}': {e}")
        return None


async def enviar_alerta(guild, titulo, descricao):
    """Alerta de segurança (raid, nuke, bot barrado, lockdown...) -> #logs-antinuke (se não der, vai para #logs-ban)."""
    canal = await obter_canal_log(guild, "antinuke") or await obter_canal_log(guild, "ban")
    await enviar_log(guild, "antinuke", titulo, str(descricao)[:4000], canal=canal)


# ---------- foto de perfil: cartão "ANTES ➜ DEPOIS" ----------
def desenhar_troca_avatar(antigo, novo):
    """Desenha um cartão com a foto antiga e a nova lado a lado. Roda numa thread separada."""
    largura, altura, tam = 820, 340, 210
    r0, g0, b0 = (COR >> 16) & 255, (COR >> 8) & 255, COR & 255
    fundo = Image.new("RGB", (largura, altura))
    desenho = ImageDraw.Draw(fundo)
    for y in range(altura):                       # degradê escuro com um toque da cor do servidor
        k = 0.30 * (1 - y / altura)
        desenho.line([(0, y), (largura, y)], fill=(int(20 + (r0 - 20) * k), int(20 + (g0 - 20) * k), int(26 + (b0 - 26) * k)))

    def circulo(dados, cx, cy):
        img = Image.open(BytesIO(dados)).convert("RGBA").resize((tam, tam))
        mascara = Image.new("L", (tam, tam), 0)
        ImageDraw.Draw(mascara).ellipse((0, 0, tam - 1, tam - 1), fill=255)
        anel = Image.new("L", (tam + 12, tam + 12), 0)
        ImageDraw.Draw(anel).ellipse((0, 0, tam + 11, tam + 11), fill=255)
        fundo.paste((255, 255, 255), (cx - tam // 2 - 6, cy - tam // 2 - 6), anel)
        fundo.paste(img, (cx - tam // 2, cy - tam // 2), mascara)

    cy = 140
    circulo(antigo, 190, cy)
    circulo(novo, largura - 190, cy)

    # seta no meio
    meio = largura // 2
    cor_seta = (255, 255, 255)
    desenho.rectangle((meio - 45, cy - 9, meio + 15, cy + 9), fill=cor_seta)
    desenho.polygon([(meio + 10, cy - 34), (meio + 55, cy), (meio + 10, cy + 34)], fill=cor_seta)

    fonte = _fonte(28)
    for texto, cx, cor_texto in (("ANTES", 190, (200, 200, 200)), ("DEPOIS", largura - 190, (255, 255, 255))):
        largura_texto = desenho.textlength(texto, font=fonte)
        desenho.text((cx - largura_texto / 2, cy + tam // 2 + 28), texto, font=fonte, fill=cor_texto)
    saida = BytesIO()
    fundo.save(saida, format="PNG")
    return saida.getvalue()


async def _ler_asset(asset):
    try:
        return await asset.replace(size=256, format="png").read()
    except Exception:
        return None


async def _log_troca_avatar(usuario, antigo, novo, titulo):
    """Manda o log de troca de foto com o cartão ANTES ➜ DEPOIS (se não der para desenhar, usa miniatura + imagem)."""
    guild = _guild()
    if guild is None:
        return
    bytes_antigo, bytes_novo = await _ler_asset(antigo), await _ler_asset(novo)
    arquivo = imagem = miniatura = None
    if bytes_antigo and bytes_novo:
        try:
            png = await asyncio.get_running_loop().run_in_executor(None, desenhar_troca_avatar, bytes_antigo, bytes_novo)
            arquivo = discord.File(BytesIO(png), filename="troca-avatar.png")
            imagem = "attachment://troca-avatar.png"
        except Exception as e:
            print(f"[Aviso] Não consegui desenhar o cartão de troca de avatar: {e!r}")
    if arquivo is None:
        miniatura, imagem = antigo.url, novo.url
    campos = [("Apelido", f"`{getattr(usuario, 'display_name', usuario.name)}`", True),
              ("Foto antiga", f"[abrir]({antigo.url})", True), ("Foto nova", f"[abrir]({novo.url})", True)]
    await enviar_log(guild, "membros", titulo, "", campos, COR_AMARELA, usuario=usuario, arquivo=arquivo,
                     imagem=imagem, miniatura=miniatura)


# ======================================================================
# 🖼️ CARTÃO DA MENSAGEM (a imagem que a Loritta põe no fim do log: mensagem + IDs)
# ======================================================================
def _fonte_normal(tamanho):
    for nome in ("DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Arial.ttf", "arial.ttf", "Helvetica.ttc"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except Exception:
            continue
    return _fonte(tamanho)


def _fonte_negrito(tamanho):
    for nome in ("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except Exception:
            continue
    return _fonte_normal(tamanho)   # sem negrito: usa a normal (que tem acento) em vez da fonte padrão


def _texto_cartao(texto):
    """Tira o que a fonte não desenha (emoji, caracteres invisíveis) e troca menções/emojis customizados por texto."""
    texto = re.sub(r'<a?:(\w+):\d+>', r':\1:', texto or "")
    texto = re.sub(r'<@[!&]?\d+>', '@alguém', texto)
    texto = re.sub(r'<#\d+>', '#canal', texto)
    texto = unicodedata.normalize("NFC", texto)
    return "".join(c for c in texto if c == "\n" or (ord(c) <= 0xFFFF and unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Mn")))


def _cortar_px(desenho, texto, fonte, largura):
    if desenho.textlength(texto, font=fonte) <= largura:
        return texto
    while len(texto) > 1 and desenho.textlength(texto + "…", font=fonte) > largura:
        texto = texto[:-1]
    return texto + "…"


def _quebrar_linhas(desenho, texto, fonte, largura, max_linhas):
    linhas = []
    for paragrafo in texto.split("\n"):
        atual = ""
        for palavra in paragrafo.split(" "):
            teste = (atual + " " + palavra) if atual else palavra
            if desenho.textlength(teste, font=fonte) <= largura:
                atual = teste
                continue
            if atual:
                linhas.append(atual)
            while desenho.textlength(palavra, font=fonte) > largura and len(palavra) > 1:
                i = len(palavra)
                while i > 1 and desenho.textlength(palavra[:i], font=fonte) > largura:
                    i -= 1
                linhas.append(palavra[:i])
                palavra = palavra[i:]
            atual = palavra
        linhas.append(atual)
    cortou = len(linhas) > max_linhas
    if cortou:
        linhas = linhas[:max_linhas]
        linhas[-1] = linhas[-1][:-1] + "…"
    return linhas, cortou


def _avatar_redondo(dados, tam):
    img = None
    if dados:
        try:
            img = Image.open(BytesIO(dados)).convert("RGBA").resize((tam, tam))
        except Exception:
            img = None
    if img is None:
        img = Image.new("RGBA", (tam, tam), (88, 101, 242, 255))
    mascara = Image.new("L", (tam, tam), 0)
    ImageDraw.Draw(mascara).ellipse((0, 0, tam - 1, tam - 1), fill=255)
    saida = Image.new("RGBA", (tam, tam), (0, 0, 0, 0))
    saida.paste(img, (0, 0), mascara)
    return saida


def desenhar_cartao_mensagem(avatar, nome, quando, texto, cabecalho, ids, cor):
    """Cartão escuro estilo Discord: cabeçalho, a mensagem numa caixa com foto/nome/hora e os IDs embaixo."""
    largura, margem, av = 780, 22, 44
    f_cab, f_nome, f_hora = _fonte_normal(15), _fonte_negrito(19), _fonte_normal(13)
    f_txt, f_rot, f_val = _fonte_normal(18), _fonte_negrito(13), _fonte_normal(15)
    medidor = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    x_texto = margem + 16 + av + 14
    larg_texto = largura - margem - 16 - x_texto
    linhas, _ = _quebrar_linhas(medidor, _texto_cartao(texto) or "(mensagem sem texto)", f_txt, larg_texto, 12)
    h_caixa = max(16 + av + 16, 44 + 24 * len(linhas) + 12)
    itens = list(ids.items())
    h_ids = ((len(itens) + 1) // 2) * 42
    altura = 6 + margem + 20 + 12 + h_caixa + 20 + h_ids + 30
    img = Image.new("RGB", (largura, altura), (30, 31, 34))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, largura, 5), fill=((cor >> 16) & 255, (cor >> 8) & 255, cor & 255))
    y = 6 + margem
    d.text((margem, y), _cortar_px(d, _texto_cartao(cabecalho).replace("\n", " "), f_cab, largura - 2 * margem),
           font=f_cab, fill=(148, 155, 164))
    y += 20 + 12
    d.rounded_rectangle((margem, y, largura - margem, y + h_caixa), radius=10, fill=(43, 45, 49))
    foto = _avatar_redondo(avatar, av)
    img.paste(foto, (margem + 16, y + 16), foto)
    nome_txt = _cortar_px(d, _texto_cartao(nome) or "usuário", f_nome, larg_texto - 170)
    d.text((x_texto, y + 14), nome_txt, font=f_nome, fill=(255, 255, 255))
    d.text((x_texto + d.textlength(nome_txt, font=f_nome) + 12, y + 19), quando, font=f_hora, fill=(148, 155, 164))
    for i, linha in enumerate(linhas):
        d.text((x_texto, y + 44 + i * 24), linha, font=f_txt, fill=(219, 222, 225))
    y += h_caixa + 20
    coluna = (largura - 2 * margem) // 2
    for i, (rotulo, valor) in enumerate(itens):
        cx, cy = margem + (i % 2) * coluna, y + (i // 2) * 42
        d.text((cx, cy), rotulo, font=f_rot, fill=(148, 155, 164))
        d.text((cx, cy + 17), str(valor), font=f_val, fill=(219, 222, 225))
    marca = "K7NG Security"
    d.text((largura - margem - d.textlength(marca, font=f_rot), altura - 24), marca, font=f_rot, fill=(100, 106, 115))
    saida = BytesIO()
    img.save(saida, format="PNG")
    return saida.getvalue()


async def _arquivo_cartao(msg, texto, rotulo, cor):
    """Gera o cartão da mensagem como anexo (ou None se não der: o log sai sem a imagem)."""
    if not CARTAO_MENSAGEM:
        return None
    try:
        avatar = await _ler_asset(msg.author.display_avatar)
        ids = {"ID do usuário": msg.author.id, "ID do servidor": msg.guild.id,
               "ID do canal": msg.channel.id, "ID da mensagem": msg.id}
        cabecalho = f"{rotulo} no servidor {msg.guild.name} no canal #{getattr(msg.channel, 'name', '?')}"
        quando = msg.created_at.astimezone(FUSO).strftime("%d/%m/%Y %H:%M")
        png = await asyncio.get_running_loop().run_in_executor(
            None, desenhar_cartao_mensagem, avatar, msg.author.display_name, quando, texto, cabecalho, ids, cor)
        return discord.File(BytesIO(png), filename="mensagem.png")
    except Exception as e:
        print(f"[Aviso] Não consegui desenhar o cartão da mensagem: {e!r}")
        return None


# ======================================================================
# 🔨 PUNIÇÕES (#logs-ban e #logs-mute)
# ======================================================================
def _icone_punicao(acao):
    a = acao.lower()
    if "desban" in a or "unban" in a:
        return "🔓", COR_VERDE
    if "desmut" in a or "unmute" in a:
        return "🔊", COR_VERDE
    if "ban" in a:
        return "🔨", COR
    if "expuls" in a or "kick" in a:
        return "👢", COR
    if "mute" in a or "silenc" in a:
        return "🔇", COR_AMARELA
    if "warn" in a:
        return "⚠️", COR_AMARELA
    if "imagem" in a:
        return "🖼️", COR
    return "🛡️", COR


async def log_punicao(guild, user, staff, acao, motivo, prova_url=None, prova_arquivo=None, prova_texto=None, tipo="ban"):
    canal = await obter_canal_log(guild, tipo)
    if not canal:
        return
    icone, cor = _icone_punicao(str(acao))
    campos = [
        ("Usuário", f"{user.mention} (`{user.id}`)", True),
        ("Staff", staff.mention, True),
        ("Ação", f"`{acao}`", True),
        ("Motivo", cortar(str(motivo), 900), False),
    ]
    if prova_texto:
        campos.append(("Mensagem", bloco(prova_texto, 600), False))
    arquivo = imagem = None
    if prova_arquivo:
        dados, nome = prova_arquivo       # a imagem vai ANEXADA (o link do Discord morre quando a mensagem é apagada)
        arquivo = discord.File(BytesIO(dados), filename=nome)
        imagem = f"attachment://{nome}"
    elif prova_url:
        imagem = prova_url
    ids = {"ID do staff": staff.id}
    enviado = await enviar_log(guild, tipo, f"{icone} **{acao}**", "", campos, cor, usuario=user, arquivo=arquivo,
                               canal=canal, ids=ids, imagem=imagem)
    if enviado is None and arquivo is not None:   # arquivo grande demais: manda sem anexar
        await enviar_log(guild, tipo, f"{icone} **{acao}**", "", campos, cor, usuario=user, canal=canal, ids=ids,
                         imagem=prova_url)


# ======================================================================
# 🤖 AUTOMOD (agora tudo no #logs-automod)
# ======================================================================
async def log_automod(guild, membro, motivo, canal=None, texto=None, acao="Mensagem apagada", categoria="geral"):
    rotulos = {"spam": "Spam / flood", "links": "Links, convites e golpes", "perfil": "Nome / apelido", "geral": "Geral"}
    campos = [
        ("Canal de texto", canal.mention if canal else "—", True),
        ("Categoria", rotulos.get(categoria, "Geral"), True),
        ("Ação", acao, False),
    ]
    if texto:
        campos.append(("Mensagem", bloco(texto, 800), False))
    await enviar_log(guild, "geral", f"🤖 {membro.mention} foi pego pelo automod: **{motivo}**", "", campos,
                     COR_AMARELA, usuario=membro, ids={"ID do canal": canal.id} if canal else None)


# ======================================================================
# 💬 MENSAGENS
# ======================================================================
async def log_mensagem_apagada(guild, msg):
    if msg is None or msg.author.bot:
        return
    if msg.id in bot.ignorar_delete:       # fomos nós que apagamos (o automod já registrou o motivo)
        bot.ignorar_delete.discard(msg.id)
        return
    if msg.channel.id in ids_canais_log():
        return
    campos = [("Canal de texto", msg.channel.mention, True)]
    if msg.attachments:
        campos.append(("Anexos", "\n".join(a.filename for a in msg.attachments[:10]), False))
    campos.append(("Mensagem", bloco(msg.content, 1500) if msg.content else "_(mensagem sem texto)_", False))
    enquete = getattr(msg, "poll", None)
    if enquete is not None:
        await enviar_log(guild, "enquetes", f"📊 Uma enquete de {msg.author.mention} foi apagada",
                         "", campos, COR, usuario=msg.author, ids={"ID da mensagem": msg.id, "ID do canal": msg.channel.id})
        return
    arquivo = await _arquivo_cartao(msg, msg.content, "Mensagem apagada", COR)
    await enviar_log(guild, "mensagens", f"🗑️ {msg.author.mention} teve uma mensagem de texto apagada", "", campos,
                     COR, usuario=msg.author, ids={"ID da mensagem": msg.id, "ID do canal": msg.channel.id},
                     arquivo=arquivo, imagem="attachment://mensagem.png" if arquivo else None)


async def _log_apagada_sem_cache(guild, payload):
    if payload.message_id in bot.ignorar_delete:
        bot.ignorar_delete.discard(payload.message_id)
        return
    if payload.channel_id in ids_canais_log():
        return
    campos = [
        ("Canal de texto", f"<#{payload.channel_id}>", True),
        ("Mensagem", "_Não consegui ver o conteúdo (mensagem antiga: foi enviada antes de o bot ligar)._", False),
    ]
    await enviar_log(guild, "mensagens", "🗑️ Uma mensagem de texto foi apagada", "", campos, COR,
                     ids={"ID da mensagem": payload.message_id, "ID do canal": payload.channel_id})


async def on_raw_message_delete(payload):
    """Substitui o evento do bot.py: agora também avisa quando a mensagem apagada era antiga (fora do cache)."""
    esquecer_registros_apagados([payload.message_id])
    if payload.guild_id != GUILD_ID:
        return
    guild = _guild()
    if guild is None:
        return
    try:
        if payload.cached_message is not None:
            await log_mensagem_apagada(guild, payload.cached_message)
        elif LOG_MENSAGEM_SEM_CACHE:
            await _log_apagada_sem_cache(guild, payload)
    except Exception as e:
        print(f"[Aviso] Erro no log de mensagem apagada: {e!r}")


async def log_mensagem_editada(antes, depois):
    if depois.author.bot or depois.channel.id in ids_canais_log():
        return
    ids = {"ID da mensagem": depois.id, "ID do canal": depois.channel.id}
    try:
        publicada = (not antes.flags.crossposted) and depois.flags.crossposted
    except Exception:
        publicada = False
    if publicada:
        await enviar_log(depois.guild, "mensagens", f"📣 Uma mensagem de {depois.author.mention} foi publicada",
                         "", [("Canal de texto", depois.channel.mention, True), ("Ir para a mensagem", f"[clique aqui]({depois.jump_url})", True)],
                         COR_VERDE, usuario=depois.author, ids=ids)
        return
    if not antes.content or antes.content == depois.content:
        return
    campos = [
        ("Canal de texto", depois.channel.mention, True),
        ("Ir para a mensagem", f"[clique aqui]({depois.jump_url})", True),
        ("Antiga mensagem", bloco(antes.content, 900), False),
        ("Nova mensagem", bloco(depois.content, 900), False),
    ]
    arquivo = await _arquivo_cartao(depois, depois.content, "Mensagem editada", COR_AMARELA)
    await enviar_log(depois.guild, "mensagens", f"📝 {depois.author.mention} editou uma mensagem de texto", "", campos,
                     COR_AMARELA, usuario=depois.author, ids=ids,
                     arquivo=arquivo, imagem="attachment://mensagem.png" if arquivo else None)


async def log_apagadas_em_massa(guild, canal_id, mensagens_cache, total):
    if canal_id in ids_canais_log():
        return
    linhas = [
        f"[{m.created_at:%d/%m/%Y %H:%M:%S}] {m.author} ({m.author.id}): {m.content}"
        for m in sorted(mensagens_cache, key=lambda m: m.created_at)
    ]
    arquivo = None
    if linhas:
        arquivo = discord.File(BytesIO("\n".join(linhas).encode("utf-8")), filename="mensagens_apagadas.txt")
    campos = [("Canal de texto", f"<#{canal_id}>", True), ("Mensagens apagadas", str(total), True),
              ("Guardadas no arquivo", str(len(linhas)), True)]
    await enviar_log(guild, "mensagens", "🧹 Mensagens apagadas em massa", "", campos, COR, arquivo=arquivo,
                     ids={"ID do canal": canal_id})


# ======================================================================
# 👥 MEMBROS
# ======================================================================
async def log_entrada(membro, convite=None):
    guild = membro.guild
    idade = (discord.utils.utcnow() - membro.created_at).days
    campos = [
        ("Conta criada", f"{discord.utils.format_dt(membro.created_at, 'F')} ({discord.utils.format_dt(membro.created_at, 'R')})", False),
        ("Membro nº", f"**{guild.member_count}**", True),
    ]
    if convite:
        autor = convite.get("autor")
        usos = convite.get("usos")
        texto = f"`{convite['codigo']}`"
        if autor:
            texto += f" de {autor.mention}"
        if usos is not None:
            texto += f" ({usos} uso(s))"
        campos.append(("Convite", texto, False))
    if idade < 7:
        campos.append(("Alerta", "⚠️ **Conta muito nova!**", False))
    await enviar_log(guild, "geral", f"📥 {membro.mention} entrou no servidor", "", campos, COR_VERDE, usuario=membro)


async def log_saida(membro):
    guild = membro.guild
    campos = []
    if membro.joined_at:
        campos.append(("Entrou", discord.utils.format_dt(membro.joined_at, "R"), True))
    campos.append(("Agora são", f"**{guild.member_count}** membros", True))
    if CARGO_VERIFICADO and membro.get_role(CARGO_VERIFICADO):
        campos.append(("Verificação", "✅ Era um membro verificado", False))
    cargos = [r.mention for r in membro.roles if not r.is_default()][:15]
    if cargos:
        campos.append(("Cargos", " ".join(cargos), False))
    await enviar_log(guild, "geral", f"📤 {membro.mention} saiu do servidor", "", campos, COR, usuario=membro)


async def log_apelido(antes, depois):
    if antes.nick == depois.nick:
        return
    campos = [("Antes", f"`{antes.nick}`" if antes.nick else "_(sem apelido)_", True),
              ("Depois", f"`{depois.nick}`" if depois.nick else "_(sem apelido)_", True)]
    await enviar_log(depois.guild, "membros", f"✏️ {depois.mention} alterou o apelido", "", campos, COR_AMARELA, usuario=depois)


async def log_usuario(antes, depois):
    """Mudou nome de usuário, nome de exibição ou foto de perfil (só vale para quem está no K7NG)."""
    guild = _guild()
    membro = guild.get_member(depois.id) if guild else None
    if membro is None:
        return
    if antes.name != depois.name:
        campos = [("Antes", f"`{antes.name}`", True), ("Depois", f"`{depois.name}`", True)]
        await enviar_log(guild, "membros", f"👤 {membro.mention} alterou o nome de usuário", "", campos, COR_AMARELA, usuario=membro)
    if getattr(antes, "global_name", None) != getattr(depois, "global_name", None):
        campos = [("Antes", f"`{antes.global_name}`" if antes.global_name else "_(nenhum)_", True),
                  ("Depois", f"`{depois.global_name}`" if depois.global_name else "_(nenhum)_", True)]
        await enviar_log(guild, "membros", f"🏷️ {membro.mention} alterou o nome de exibição", "", campos, COR_AMARELA, usuario=membro)
    if antes.avatar != depois.avatar:
        await _log_troca_avatar(membro, antes.display_avatar, depois.display_avatar,
                                f"🖼️ {membro.mention} trocou a foto de perfil")


async def _ao_atualizar_membro(antes, depois):
    """Listener EXTRA (soma-se ao do bot.py): foto do servidor, impulso e verificação."""
    if depois.guild.id != GUILD_ID:
        return
    if antes.guild_avatar != depois.guild_avatar:
        await _log_troca_avatar(depois, antes.display_avatar, depois.display_avatar,
                                f"🖼️ {depois.mention} trocou a foto de perfil **neste servidor**")
    if antes.premium_since != depois.premium_since:
        if depois.premium_since and not antes.premium_since:
            await enviar_log(depois.guild, "membros", f"💎 {depois.mention} começou a impulsionar o servidor", "", None,
                             0xF47FFF, usuario=depois)
        elif antes.premium_since and not depois.premium_since:
            await enviar_log(depois.guild, "membros", f"💔 {depois.mention} parou de impulsionar o servidor", "", None,
                             COR, usuario=depois)
    if CARGO_VERIFICADO:
        tinha, tem = antes.get_role(CARGO_VERIFICADO) is not None, depois.get_role(CARGO_VERIFICADO) is not None
        if tem and not tinha:
            await enviar_log(depois.guild, "membros", f"✅ {depois.mention} se verificou", "", None, COR_VERDE, usuario=depois)


# ======================================================================
# 🔊 VOZ
# ======================================================================
async def log_voz(membro, antes, depois):
    guild = membro.guild
    if antes.channel != depois.channel:
        ids = {"ID do canal": (depois.channel or antes.channel).id}
        if antes.channel is None:
            await enviar_log(guild, "voz", f"🔊 {membro.mention} entrou no canal de voz {depois.channel.mention}", "", None, COR_VERDE, usuario=membro, ids=ids)
        elif depois.channel is None:
            await enviar_log(guild, "voz", f"🔇 {membro.mention} saiu do canal de voz {antes.channel.mention}", "", None, COR, usuario=membro, ids=ids)
        else:
            campos = [("De", antes.channel.mention, True), ("Para", depois.channel.mention, True)]
            await enviar_log(guild, "voz", f"🔀 {membro.mention} trocou de canal de voz", "", campos, COR_AMARELA, usuario=membro, ids=ids)
        return
    canal = depois.channel
    if canal is None:
        return
    if antes.mute != depois.mute:
        txt = "silenciado" if depois.mute else "dessilenciado"
        await enviar_log(guild, "voz", f"🎙️ {membro.mention} foi {txt} (pelo servidor) em {canal.mention}", "", None, COR_AMARELA, usuario=membro)
    if antes.deaf != depois.deaf:
        txt = "ensurdecido" if depois.deaf else "desensurdecido"
        await enviar_log(guild, "voz", f"🎧 {membro.mention} foi {txt} (pelo servidor) em {canal.mention}", "", None, COR_AMARELA, usuario=membro)


# ======================================================================
# 🛠️ REGISTRO DE AUDITORIA (canais, cargos, emojis, convites, webhooks, tópicos, eventos...)
# ======================================================================
_TIPOS_CANAL = {"text": "Texto", "voice": "Voz", "category": "Categoria", "news": "Anúncios",
                "stage_voice": "Palco", "forum": "Fórum", "media": "Mídia", "public_thread": "Tópico público",
                "private_thread": "Tópico privado", "news_thread": "Tópico de anúncios"}


def _tipo_canal(entry):
    t = getattr(entry.after, "type", None)
    nome = getattr(t, "name", None)
    return _TIPOS_CANAL.get(nome, str(nome or "—"))


def _mencao_alvo(extra):
    m = getattr(extra, "mention", None)
    if m:
        return m
    return f"`{getattr(extra, 'name', None) or getattr(extra, 'id', '?')}`"


def _canal_de(diff):
    c = getattr(diff, "channel", None)
    if c is not None:
        return getattr(c, "mention", None) or f"<#{c.id}>"
    cid = getattr(diff, "channel_id", None)
    return f"<#{cid}>" if cid else "—"


def _perms_true(p):
    if isinstance(p, discord.Permissions):
        return {_perm_pt(k) for k, v in p if v}
    return set()


def _montar_auditoria(entry):
    """Devolve (canal_de_log, frase, campos, cor, miniatura) ou None se esse tipo de ação não é registrado."""
    n = entry.action.name
    quem = entry.user.mention if entry.user else (f"<@{entry.user_id}>" if entry.user_id else "alguém")
    nome = _nome_alvo(entry)
    alvo = entry.target_id

    # ---------- canais ----------
    if n == "channel_create":
        return "canais", f"📁 {quem} criou o canal <#{alvo}>", [("Nome", f"`{nome}`", True), ("Tipo", _tipo_canal(entry), True)], COR_VERDE, None
    if n == "channel_delete":
        return "canais", f"🗑️ {quem} apagou o canal `{nome}`", [("Tipo", _tipo_canal(entry), True)], COR, None
    if n == "channel_update":
        return "canais", f"🛠️ {quem} editou o canal <#{alvo}>", [("Mudanças", _descrever_mudancas(entry) or "—", False)], COR_AMARELA, None
    if n in ("overwrite_create", "overwrite_update", "overwrite_delete"):
        verbo = {"overwrite_create": "adicionou", "overwrite_update": "alterou", "overwrite_delete": "removeu"}[n]
        campos = [("Canal", f"<#{alvo}>", True), ("Para", _mencao_alvo(entry.extra), True)]
        ant_p, ant_n = _perms_true(getattr(entry.before, "allow", None)), _perms_true(getattr(entry.before, "deny", None))
        dep_p, dep_n = _perms_true(getattr(entry.after, "allow", None)), _perms_true(getattr(entry.after, "deny", None))
        linhas = []
        if n == "overwrite_create":
            if dep_p: linhas.append("✅ **Permitiu:** " + ", ".join(sorted(dep_p)))
            if dep_n: linhas.append("⛔ **Negou:** " + ", ".join(sorted(dep_n)))
        elif n == "overwrite_delete":
            if ant_p: linhas.append("✅ **Tinha permitido:** " + ", ".join(sorted(ant_p)))
            if ant_n: linhas.append("⛔ **Tinha negado:** " + ", ".join(sorted(ant_n)))
        else:
            if dep_p - ant_p: linhas.append("✅ **Passou a permitir:** " + ", ".join(sorted(dep_p - ant_p)))
            if ant_p - dep_p: linhas.append("↩️ **Deixou de permitir:** " + ", ".join(sorted(ant_p - dep_p)))
            if dep_n - ant_n: linhas.append("⛔ **Passou a negar:** " + ", ".join(sorted(dep_n - ant_n)))
            if ant_n - dep_n: linhas.append("↩️ **Deixou de negar:** " + ", ".join(sorted(ant_n - dep_n)))
        if linhas:
            campos.append(("Permissões", "\n".join(linhas), False))
        cor = COR_VERDE if n == "overwrite_create" else (COR if n == "overwrite_delete" else COR_AMARELA)
        return "canais", f"🔐 {quem} {verbo} permissões em <#{alvo}>", campos, cor, None

    # ---------- tópicos (threads) ----------
    if n == "thread_create":
        return "canais", f"🧵 {quem} criou o tópico <#{alvo}>", [("Nome", f"`{nome}`", True)], COR_VERDE, None
    if n == "thread_update":
        return "canais", f"🧵 {quem} editou o tópico <#{alvo}>", [("Mudanças", _descrever_mudancas(entry) or "—", False)], COR_AMARELA, None
    if n == "thread_delete":
        return "canais", f"🗑️ {quem} apagou o tópico `{nome}`", None, COR, None

    # ---------- cargos ----------
    if n == "role_create":
        return "cargos", f"🏷️ {quem} criou o cargo <@&{alvo}>", [("Nome", f"`{nome}`", True)], COR_VERDE, None
    if n == "role_delete":
        return "cargos", f"🗑️ {quem} apagou o cargo `{nome}`", None, COR, None
    if n == "role_update":
        return "cargos", f"🛠️ {quem} editou o cargo <@&{alvo}>", [("Mudanças", _descrever_mudancas(entry) or "—", False)], COR_AMARELA, None
    if n == "member_role_update":
        add = [f"<@&{r.id}>" for r in (getattr(entry.after, "roles", None) or [])]
        rem = [f"<@&{r.id}>" for r in (getattr(entry.before, "roles", None) or [])]
        campos = [("Membro", f"<@{alvo}>", True)]
        if add: campos.append(("Adicionou", ", ".join(add), False))
        if rem: campos.append(("Removeu", ", ".join(rem), False))
        return "membros", f"🏷️ {quem} alterou os cargos de <@{alvo}>", campos, COR_AMARELA, None

    # ---------- emojis / figurinhas / sons ----------
    if n.startswith("emoji_"):
        rot = {"emoji_create": "criou", "emoji_update": "editou", "emoji_delete": "apagou"}.get(n, "alterou")
        cor = COR_VERDE if n == "emoji_create" else (COR if n == "emoji_delete" else COR_AMARELA)
        campos = [("Nome", f"`{nome}`", True)]
        if n == "emoji_update":
            campos.append(("Mudanças", _descrever_mudancas(entry) or "—", False))
        return "emojis", f"😀 {quem} {rot} um emoji", campos, cor, f"https://cdn.discordapp.com/emojis/{alvo}.png?size=128"
    if n.startswith("sticker_"):
        rot = {"sticker_create": "criou", "sticker_update": "editou", "sticker_delete": "apagou"}.get(n, "alterou")
        cor = COR_VERDE if n == "sticker_create" else (COR if n == "sticker_delete" else COR_AMARELA)
        campos = [("Nome", f"`{nome}`", True)]
        if n == "sticker_update":
            campos.append(("Mudanças", _descrever_mudancas(entry) or "—", False))
        return "emojis", f"🏷️ {quem} {rot} uma figurinha", campos, cor, f"https://media.discordapp.net/stickers/{alvo}.png?size=160"
    if n.startswith("soundboard_sound_"):
        rot = {"soundboard_sound_create": "criou", "soundboard_sound_update": "editou", "soundboard_sound_delete": "apagou"}.get(n, "alterou")
        cor = COR_VERDE if n.endswith("create") else (COR if n.endswith("delete") else COR_AMARELA)
        return "emojis", f"🔉 {quem} {rot} um som do servidor", [("Nome", f"`{nome}`", True)], cor, None

    # ---------- convites ----------
    if n == "invite_create":
        codigo = getattr(entry.after, "code", None) or "?"
        usos = getattr(entry.after, "max_uses", 0)
        campos = [("Código", f"`{codigo}`", True), ("Canal", _canal_de(entry.after), True),
                  ("Usos máximos", str(usos) if usos else "Ilimitado", True),
                  ("Expira em", _dur_seg(getattr(entry.after, "max_age", 0)), True)]
        if getattr(entry.after, "temporary", False):
            campos.append(("Tipo", "Convite temporário (o membro sai ao desconectar)", False))
        return "convites", f"🔗 {quem} criou um convite", campos, COR_VERDE, None
    if n == "invite_delete":
        codigo = getattr(entry.before, "code", None) or "?"
        return "convites", f"🔗 {quem} apagou o convite `{codigo}`", [("Canal", _canal_de(entry.before), True), ("Usos", str(getattr(entry.before, "uses", "—")), True)], COR, None
    if n == "invite_update":
        codigo = getattr(entry.after, "code", None) or getattr(entry.before, "code", None) or "?"
        return "convites", f"🔗 {quem} editou o convite `{codigo}`", [("Mudanças", _descrever_mudancas(entry) or "—", False)], COR_AMARELA, None

    # ---------- webhooks / integrações / apps ----------
    if n in ("webhook_create", "webhook_update", "webhook_delete"):
        rot = {"webhook_create": "criou", "webhook_update": "editou", "webhook_delete": "apagou"}[n]
        cor = COR_VERDE if n == "webhook_create" else (COR if n == "webhook_delete" else COR_AMARELA)
        campos = [("Nome", f"`{nome}`", True), ("Canal", _canal_de(entry.after if n != "webhook_delete" else entry.before), True)]
        if n == "webhook_update":
            campos.append(("Mudanças", _descrever_mudancas(entry) or "—", False))
        return "webhooks", f"🪝 {quem} {rot} um webhook", campos, cor, None
    if n in ("integration_create", "integration_update", "integration_delete"):
        rot = {"integration_create": "criou", "integration_update": "editou", "integration_delete": "apagou"}[n]
        cor = COR_VERDE if n.endswith("create") else (COR if n.endswith("delete") else COR_AMARELA)
        return "webhooks", f"🧩 {quem} {rot} uma integração", [("Nome", f"`{nome}`", True)], cor, None
    if n == "bot_add":
        return "webhooks", f"🤖 {quem} adicionou o bot/app <@{alvo}>", None, COR_AMARELA, None
    if n == "app_command_permission_update":
        return "webhooks", f"🛡️ {quem} alterou as permissões dos comandos de um app", [("App", f"<@{alvo}>", True)], COR_AMARELA, None

    # ---------- servidor ----------
    if n == "guild_update":
        return "servidor", f"⚙️ {quem} editou as configurações do servidor", [("Mudanças", _descrever_mudancas(entry) or "—", False)], COR_AMARELA, None
    if n.startswith("onboarding_") or n.startswith("home_settings_"):
        return "servidor", f"🧭 {quem} alterou o onboarding/página inicial do servidor", [("Ação", f"`{n}`", True)], COR_AMARELA, None
    if n == "member_prune":
        extra = entry.extra
        qtd = getattr(extra, "members_removed", "?")
        dias = getattr(extra, "delete_member_days", "?")
        return "servidor", f"🧹 {quem} removeu membros inativos (prune)", [("Removidos", str(qtd), True), ("Inativos há", f"{dias} dia(s)", True)], COR, None

    # ---------- eventos / palcos ----------
    if n in ("scheduled_event_create", "scheduled_event_update", "scheduled_event_delete"):
        rot = {"scheduled_event_create": "criou", "scheduled_event_update": "editou", "scheduled_event_delete": "apagou"}[n]
        cor = COR_VERDE if n.endswith("create") else (COR if n.endswith("delete") else COR_AMARELA)
        campos = [("Nome", f"`{nome}`", True)]
        if n.endswith("update"):
            campos.append(("Mudanças", _descrever_mudancas(entry) or "—", False))
        return "eventos", f"📅 {quem} {rot} um evento", campos, cor, None
    if n in ("stage_instance_create", "stage_instance_update", "stage_instance_delete"):
        rot = {"stage_instance_create": "iniciou", "stage_instance_update": "editou", "stage_instance_delete": "encerrou"}[n]
        cor = COR_VERDE if n.endswith("create") else (COR if n.endswith("delete") else COR_AMARELA)
        topico = getattr(entry.after, "topic", None) or getattr(entry.before, "topic", None) or "—"
        return "eventos", f"🎙️ {quem} {rot} um palco (stage)", [("Tópico", f"`{cortar(str(topico), 100)}`", True), ("Canal", f"<#{alvo}>", True)], cor, None

    # ---------- AutoMod do Discord (regras) ----------
    if n in ("automod_rule_create", "automod_rule_update", "automod_rule_delete"):
        rot = {"automod_rule_create": "criou", "automod_rule_update": "editou", "automod_rule_delete": "apagou"}[n]
        cor = COR_VERDE if n.endswith("create") else (COR if n.endswith("delete") else COR_AMARELA)
        campos = [("Regra", f"`{nome}`", True)]
        if n.endswith("update"):
            campos.append(("Mudanças", _descrever_mudancas(entry) or "—", False))
        return "geral", f"🛡️ {quem} {rot} uma regra do AutoMod do Discord", campos, cor, None

    # ---------- mensagens fixadas ----------
    if n in ("message_pin", "message_unpin"):
        extra = entry.extra
        canal_id = getattr(getattr(extra, "channel", None), "id", None)
        msg_id = getattr(extra, "message_id", None)
        rot = "fixou" if n == "message_pin" else "desafixou"
        campos = []
        if canal_id:
            campos.append(("Canal de texto", f"<#{canal_id}>", True))
        if canal_id and msg_id:
            campos.append(("Ir para a mensagem", f"[clique aqui](https://discord.com/channels/{entry.guild.id}/{canal_id}/{msg_id})", True))
        return "mensagens", f"📌 {quem} {rot} uma mensagem de <@{alvo}>", campos, COR_AMARELA, None

    # ---------- voz (mover/desconectar membros) ----------
    if n == "member_move":
        canal_id = getattr(getattr(entry.extra, "channel", None), "id", None)
        qtd = getattr(entry.extra, "count", "?")
        return "voz", f"🔀 {quem} moveu {qtd} membro(s)" + (f" para <#{canal_id}>" if canal_id else ""), None, COR_AMARELA, None
    if n == "member_disconnect":
        qtd = getattr(entry.extra, "count", "?")
        return "voz", f"🔌 {quem} desconectou {qtd} membro(s) de canais de voz", None, COR, None
    return None


async def log_auditoria(entry):
    """Registra mudanças no servidor sempre dizendo QUEM fez (o que o próprio bot faz já tem log próprio)."""
    if entry.user_id == bot.user.id:
        return
    resultado = _montar_auditoria(entry)
    if resultado is None:
        return
    tipo, frase, campos, cor, miniatura = resultado
    campos = list(campos or [])
    if entry.reason:
        campos.append(("Motivo", cortar(entry.reason, 400), False))
    ids = {"ID do alvo": entry.target_id} if entry.target_id else None
    await enviar_log(entry.guild, tipo, frase, "", campos, cor, usuario=entry.user, miniatura=miniatura, ids=ids)


# ======================================================================
# ⌨️ COMANDOS DA STAFF
# ======================================================================
_CMDS_MODERACAO = {"limpar", "slowmode", "lockdown", "unlock", "raid", "bloquear_imagem", "desbloquear_imagem", "limpar_warns"}


async def log_comando(interaction, command):
    if interaction.guild is None or interaction.guild.id != GUILD_ID:
        return
    raiz = command.qualified_name.split()[0]
    if raiz in COMANDOS_SEM_LOG:
        return
    ns = vars(interaction.namespace) if interaction.namespace is not None else {}
    usuario, canal = interaction.user, interaction.channel
    onde = canal.mention if canal is not None else "—"
    alvo_canal = ns.get("canal")
    alvo_canal = alvo_canal.mention if alvo_canal is not None else onde

    if raiz in _CMDS_MODERACAO:
        campos = [("Canal de texto", onde, True)]
        if raiz == "limpar":
            frase = f"🧹 {usuario.mention} limpou mensagens em {onde}"
            campos.append(("Mensagens verificadas", str(ns.get("quantidade", "?")), True))
            if ns.get("membro") is not None:
                campos.append(("Só do membro", ns["membro"].mention, True))
        elif raiz == "slowmode":
            frase = f"🐢 {usuario.mention} mudou o modo lento de {alvo_canal}"
            campos = [("Canal de texto", alvo_canal, True), ("Novo valor", f"{ns.get('segundos', '?')}s", True)]
        elif raiz == "lockdown":
            frase = f"🔒 {usuario.mention} ativou o lockdown"
            campos = [("Alcance", alvo_canal if ns.get("canal") is not None else "servidor inteiro", True),
                      ("Motivo", cortar(str(ns.get("motivo", "—")), 300), False)]
        elif raiz == "unlock":
            frase = f"🔓 {usuario.mention} liberou o chat travado"
            campos = [("Alcance", alvo_canal if ns.get("canal") is not None else "tudo que estava travado", True)]
        elif raiz == "raid":
            acao = ns.get("acao")
            frase = f"🚨 {usuario.mention} usou o anti-raid: **{getattr(acao, 'name', acao)}**"
        else:
            frase = f"🛡️ {usuario.mention} usou `/{command.qualified_name}`"
        await enviar_log(interaction.guild, "moderacao", frase, "", campos, COR_AMARELA, usuario=usuario)
        return

    params = ", ".join(f"{k}={cortar(v, 40)}" for k, v in list(ns.items())[:6])
    campos = [("Canal de texto", onde, True)]
    if params:
        campos.append(("Parâmetros", f"`{cortar(params, 300)}`", False))
    await enviar_log(interaction.guild, "geral", f"⌨️ {usuario.mention} usou `/{command.qualified_name}`", "", campos, COR, usuario=usuario)


# ======================================================================
# 🧹 ANTI-SPAM: sem a regra de emoji
# ======================================================================
def achar_formatacao_abusiva(texto):
    """Linhas demais, caractere repetido, GRITARIA e texto 'zalgo'. (A regra de emoji foi REMOVIDA.)"""
    if not texto:
        return None
    if texto.count("\n") >= MAX_LINHAS:
        return "mensagem com linhas demais"
    if REPETICAO_RE.search(texto):
        return "caracteres repetidos demais"
    base = re.sub(r'<[^>]+>|https?://\S+', '', texto)
    letras = [c for c in base if c.isalpha()]
    if len(letras) >= MIN_LETRAS_CAPS and sum(1 for c in letras if c.isupper()) / len(letras) >= MAX_CAPS_PCT:
        return "excesso de letras maiúsculas"
    if sum(1 for c in unicodedata.normalize('NFC', texto) if unicodedata.category(c) == 'Mn') >= 10:
        return "texto com símbolos abusivos"
    return None


# ======================================================================
# 📊 ENQUETES e 🛡️ AUTOMOD DO DISCORD
# ======================================================================
def _texto_pergunta(poll):
    q = getattr(poll, "question", None)
    return q if isinstance(q, str) else str(getattr(q, "text", q))


async def _log_enquete_criada(message):
    poll = message.poll
    respostas = [str(getattr(a, "text", a)) for a in (getattr(poll, "answers", None) or [])]
    campos = [
        ("Canal de texto", message.channel.mention, True),
        ("Ir para a mensagem", f"[clique aqui]({message.jump_url})", True),
        ("Pergunta", f"`{cortar(_texto_pergunta(poll), 200)}`", False),
        ("Respostas", "\n".join(f"• {cortar(r, 100)}" for r in respostas[:10]) or "—", False),
        ("Múltipla escolha", "Sim" if getattr(poll, "multiple", False) else "Não", True),
    ]
    expira = getattr(poll, "expires_at", None)
    if expira:
        campos.append(("Termina", discord.utils.format_dt(expira, "R"), True))
    await enviar_log(message.guild, "enquetes", f"📊 {message.author.mention} criou uma enquete", "", campos, COR_VERDE,
                     usuario=message.author, ids={"ID da mensagem": message.id, "ID do canal": message.channel.id})


async def _voto_enquete(payload, adicionou):
    if not LOG_VOTOS_ENQUETE or payload.guild_id != GUILD_ID:
        return
    guild = _guild()
    canal = guild.get_channel_or_thread(payload.channel_id) if guild else None
    if canal is None:
        return
    pergunta = resposta = "?"
    link = f"https://discord.com/channels/{guild.id}/{payload.channel_id}/{payload.message_id}"
    try:
        msg = await canal.fetch_message(payload.message_id)
        if msg.poll is not None:
            pergunta = _texto_pergunta(msg.poll)
            resposta = str(getattr(msg.poll.get_answer(payload.answer_id), "text", "?"))
    except Exception:
        pass
    membro = guild.get_member(payload.user_id)
    mencao = membro.mention if membro else f"<@{payload.user_id}>"
    if adicionou:
        frase, cor = f"🗳️ {mencao} votou em **{cortar(resposta, 100)}**", COR_VERDE
    else:
        frase, cor = f"↩️ {mencao} removeu o voto de **{cortar(resposta, 100)}**", COR
    campos = [("Enquete", f"`{cortar(pergunta, 200)}`", False), ("Canal de texto", canal.mention, True),
              ("Ir para a enquete", f"[clique aqui]({link})", True)]
    await enviar_log(guild, "enquetes", frase, "", campos, cor, usuario=membro, ids={"ID da mensagem": payload.message_id})


async def _ao_voto_enquete(payload):
    await _voto_enquete(payload, True)


async def _ao_voto_enquete_removido(payload):
    await _voto_enquete(payload, False)


async def _ao_mensagem_extra(message):
    """Listener EXTRA: avisa quando uma enquete termina (o resultado chega como mensagem do sistema)."""
    if message.guild is None or message.guild.id != GUILD_ID:
        return
    tipo = getattr(discord.MessageType, "poll_result", None)
    if tipo is not None and message.type == tipo:
        campos = [("Canal de texto", message.channel.mention, True), ("Ver resultado", f"[clique aqui]({message.jump_url})", True)]
        await enviar_log(message.guild, "enquetes", "🏁 Uma enquete foi finalizada", "", campos, COR_AMARELA,
                         ids={"ID da mensagem": message.id, "ID do canal": message.channel.id})


_NOMES_REGRAS = {}
_ACOES_AUTOMOD = {"block_message": "Mensagem bloqueada", "send_alert_message": "Alerta enviado para a staff",
                  "timeout": "Membro silenciado", "block_member_interactions": "Interações do membro bloqueadas"}


async def _nome_regra(guild, regra_id):
    if not regra_id:
        return "—"
    if regra_id in _NOMES_REGRAS:
        return _NOMES_REGRAS[regra_id]
    try:
        nome = (await guild.fetch_automod_rule(regra_id)).name
    except Exception:
        nome = f"ID {regra_id}"
    if len(_NOMES_REGRAS) > 200:
        _NOMES_REGRAS.clear()
    _NOMES_REGRAS[regra_id] = nome
    return nome


async def _ao_automod_discord(execution):
    guild = execution.guild
    if guild is None or guild.id != GUILD_ID:
        return
    membro = execution.member or guild.get_member(execution.user_id)
    mencao = membro.mention if membro else f"<@{execution.user_id}>"
    tipo = getattr(getattr(execution.action, "type", None), "name", "")
    campos = [
        ("Regra", f"`{await _nome_regra(guild, execution.rule_id)}`", True),
        ("Ação", _ACOES_AUTOMOD.get(tipo, tipo or "—"), True),
        ("Canal de texto", f"<#{execution.channel_id}>" if execution.channel_id else "—", True),
    ]
    palavra = getattr(execution, "matched_keyword", None)
    if palavra:
        campos.append(("Palavra detectada", f"`{cortar(str(palavra), 100)}`", True))
    if execution.content:
        campos.append(("Mensagem", bloco(execution.content, 700), False))
    await enviar_log(guild, "geral", f"🛡️ {mencao} acionou o AutoMod do Discord", "", campos, COR_AMARELA, usuario=membro,
                     ids={"ID da regra": execution.rule_id})


# ======================================================================
# 📈 CONTAGEM DE MENSAGENS (para o requisito "mensagens enviadas hoje")
# ======================================================================
def _hoje():
    return datetime.datetime.now(FUSO).date()


def registrar_mensagem(message):
    """Conta +1 mensagem para o autor no dia de hoje (guarda só os últimos 8 dias)."""
    if not bot.banco_carregado:
        return
    texto = (message.content or "").strip()
    if len(texto) < SORTEIO_MSG_MIN_CARACTERES and not message.attachments:
        return
    dados = bot.banco.dados.setdefault("msgs", {})
    por_dia = dados.setdefault(_hoje().isoformat(), {})
    uid = str(message.author.id)
    por_dia[uid] = por_dia.get(uid, 0) + 1
    if len(dados) > 8:
        for antigo in sorted(dados)[:-8]:
            dados.pop(antigo, None)
    bot.banco.sujo = True


def contar_mensagens(uid, dias):
    """Quantas mensagens a pessoa mandou nos últimos `dias` dias (1 = só hoje)."""
    dados = bot.banco.dados.get("msgs", {})
    hoje = _hoje()
    return sum(dados.get((hoje - datetime.timedelta(days=i)).isoformat(), {}).get(str(uid), 0) for i in range(dias))


async def dar_xp(message):
    """Embrulha o dar_xp do bot.py: só mensagens LIMPAS chegam aqui (as apagadas pelo automod não contam)."""
    try:
        registrar_mensagem(message)
        if getattr(message, "poll", None) is not None:
            await _log_enquete_criada(message)
    except Exception as e:
        print(f"[Aviso] Extras (contagem/enquete): {e!r}")
    await _ORIG["dar_xp"](message)


# ======================================================================
# 📂 CANAIS DE LOG (criados dentro da categoria CATEGORIA_LOGS)
# ======================================================================
def _categoria_dos_logs(guild):
    ref = guild.get_channel(CATEGORIA_LOGS) if CATEGORIA_LOGS else None
    if isinstance(ref, discord.CategoryChannel):
        return ref
    return getattr(ref, "category", None) if ref is not None else None


async def criar_canal_log(guild, tipo):
    id_config, nome, categoria_nome, descricao = CANAIS_LOG[tipo]
    if id_config:
        print(f"[Aviso] Não achei o canal de log '{tipo}' (ID {id_config}). O bot não enxerga esse canal? Vou usar/criar #{nome}.")
    try:
        categoria = _categoria_dos_logs(guild) or await obter_categoria(guild, categoria_nome)
        return await obter_canal_privado(guild, nome, descricao, criar=True, categoria=categoria)
    except discord.HTTPException as e:
        print(f"[Aviso] Não consegui achar/criar o canal de log '{tipo}': {e}")
        return None


_JA_LIGOU = False
_BOTAO_PENDENTE = False


def _sorteio_antigo(comando):
    """True se o /sorteio criar que está no Discord ainda é o antigo (o antigo tinha a opção cargo_exigido)."""
    try:
        for sub in comando.options:
            if getattr(sub, "name", "") == "criar":
                return any(getattr(o, "name", "") == "cargo_exigido" for o in getattr(sub, "options", []))
    except Exception:
        pass
    return False


async def _verificar_comandos():
    """Confere no Discord se /stats e o /sorteio criar novo existem; se não, sincroniza de novo e conta o que aconteceu."""
    try:
        existentes = {c.name: c for c in await bot.tree.fetch_commands(guild=GUILD_OBJ)}
    except Exception as e:
        return f"⚠️ Não consegui conferir os comandos no Discord (`{type(e).__name__}`)"
    if "stats" in existentes and "sorteio" in existentes and not _sorteio_antigo(existentes["sorteio"]):
        return "✅ Comandos novos no Discord: `/stats` e `/sorteio criar`"
    try:
        await bot.tree.sync(guild=GUILD_OBJ)
        return ("🔄 Os comandos novos ainda não estavam no Discord, então sincronizei agora. "
                "**Feche e abra o Discord** (ou aperte Ctrl+R) para eles aparecerem.")
    except Exception as e:
        return f"❌ O Discord RECUSOU os comandos: `{cortar(repr(e), 300)}`"


async def _ao_ligar():
    """Roda uma vez quando o bot fica pronto: cria os canais de log, confere os comandos, liga o Server Stats e manda o relatório."""
    global _JA_LIGOU
    if _JA_LIGOU:
        return
    _JA_LIGOU = True
    if _BOTAO_PENDENTE:
        _registrar_botao_sorteio()
    guild = _guild()
    if guild is None:
        return
    relatorio = []
    for nome, estado in _STATUS.items():
        relatorio.append(f"✅ {nome}" if estado == "ok" else f"❌ {nome}: `{cortar(estado, 200)}`")
    painel = "estilo Loritta (V2)" if _HAS_V2 else "clássico — atualize o discord.py para 2.6 ou mais para ficar igual ao da Loritta"
    relatorio.append(f"🎛️ Painel de sorteio: {painel}")

    if CRIAR_CANAIS_AO_LIGAR:
        criados = 0
        for tipo in LOGS_NOVOS:
            try:
                bot.falha_log.pop(tipo, None)
                existia = achar_canal_log_seguro(guild, tipo)
                await obter_canal_log(guild, tipo, criar=True)
                criados += 0 if existia else 1
            except Exception as e:
                print(f"[Aviso] Extras: não consegui preparar o log '{tipo}': {e!r}")
            await asyncio.sleep(1)
        if criados:
            relatorio.append(f"📂 Criei {criados} canal(is) de log novo(s)")

    relatorio.append(await _verificar_comandos())

    if STATS_AUTO_CRIAR:
        for _ in range(45):                       # espera o banco de dados carregar (até 90 s)
            if bot.banco_carregado:
                break
            await asyncio.sleep(2)
        dados = bot.banco.dados
        if bot.banco_carregado and not dados.get("stats") and not dados.get("stats_auto"):
            try:
                await sincronizar_stats(guild)
                dados["stats_auto"] = True
                relatorio.append("📊 Server Stats criado automaticamente")
            except Exception as e:
                relatorio.append(f"❌ Server Stats não foi criado (`{type(e).__name__}`): o bot precisa de **Gerenciar Canais**")
    if not loop_stats.is_running():
        loop_stats.start()
    print("[Extras] " + " | ".join(r.replace("`", "") for r in relatorio))
    if RELATORIO_AO_LIGAR:
        await enviar_log(guild, "geral", "🧩 **K7NG Extras** carregado", "\n".join(relatorio), None, COR_VERDE)


def achar_canal_log_seguro(guild, tipo):
    try:
        return _NS["achar_canal_log"](guild, tipo)
    except Exception:
        return None


# ======================================================================
# 🎉 SORTEIOS COM ABAS (estilo Loritta) + REQUISITOS
# ======================================================================
REQ_PADRAO = {"msgs_hoje": 0, "msgs_semana": 0, "nivel": 0, "dias_servidor": 0, "idade_conta": 0}


def rascunho_novo(host_id, canal_id, premio, duracao, ganhadores):
    return {
        "modo": "botao", "premio": premio, "descricao": "", "imagem": "", "thumb": "", "cor": SORTEIO_COR_PADRAO,
        "canal": canal_id, "duracao": int(duracao), "ganhadores": int(ganhadores), "host": host_id, "fim": 0,
        "cargos_permitidos": [], "cargos_bloqueados": [], "cargos_ignoram": [],
        "extras": {}, "req": dict(REQ_PADRAO), "dm": True, "pode_sair": True, "ping_cargo": 0,
        "participantes": [], "encerrado": False, "vencedores": [], "ja_ganharam": [],
    }


def _cargos_txt(ids):
    return ", ".join(f"<@&{i}>" for i in ids) if ids else "*Nenhum*"


def _blocos_regras(s):
    """Os blocos de regras que aparecem na mensagem do sorteio (entradas extras, requisitos, cargos...)."""
    blocos = []
    linhas = [f"<@&{rid}>: **+{n}** entrada{'s' if int(n) != 1 else ''}" for rid, n in (s.get("extras") or {}).items()]
    if SORTEIO_PESO_BOOSTER and SORTEIO_PESO_BOOSTER > 1:
        linhas.append(f"💎 Booster do servidor: **{SORTEIO_PESO_BOOSTER}x** mais chances")
    if linhas:
        blocos.append("**Entradas Extras:**\n" + "\n".join(linhas))
    if s.get("cargos_permitidos"):
        blocos.append("Precisa ter o cargo: " + _cargos_txt(s["cargos_permitidos"]))
    req = s.get("req") or {}
    msgs = []
    if req.get("msgs_hoje"):
        msgs.append(f"• {req['msgs_hoje']} mensagens hoje")
    if req.get("msgs_semana"):
        msgs.append(f"• {req['msgs_semana']} mensagens nos últimos 7 dias")
    if msgs:
        blocos.append("Precisa ter enviado:\n" + "\n".join(msgs))
    outros = []
    if req.get("nivel"):
        outros.append(f"• nível {req['nivel']} ou mais")
    if req.get("dias_servidor"):
        outros.append(f"• {req['dias_servidor']} dia(s) ou mais no servidor")
    if req.get("idade_conta"):
        outros.append(f"• conta com {req['idade_conta']} dia(s) ou mais")
    if outros:
        blocos.append("Precisa ter:\n" + "\n".join(outros))
    if s.get("cargos_ignoram"):
        blocos.append("Cargos que ignoram requisitos: " + _cargos_txt(s["cargos_ignoram"]))
    if s.get("cargos_bloqueados"):
        blocos.append("Não deve ter o cargo: " + _cargos_txt(s["cargos_bloqueados"]))
    return blocos


def embed_sorteio(s, encerrado=False, vencedores="", total=0):
    desc = (s.get("descricao") or "").strip()
    if encerrado:
        partes = [desc] if desc else []
        partes.append(f"🏆 **Ganhador(es):** {vencedores or 'Ninguém participou 😢'}\n"
                      f"👥 **Participantes:** {total}\nOrganizado por: <@{s['host']}>")
        embed = discord.Embed(title=s["premio"], description=cortar("\n\n".join(partes), 4000), color=0x2B2D31)
        embed.set_footer(text=f"Sorteio encerrado • {NOME_SERVIDOR}")
    else:
        cabecalho = (f"Clique no botão {EMOJI_SORTEIO} para participar!\n"
                     f"Vencedores: **{s['ganhadores']}**\n"
                     f"Organizado por: <@{s['host']}>\n"
                     f"Término: {_ts(s['fim'])} ({_ts(s['fim'], 'f')})")
        partes = ([desc] if desc else []) + [cabecalho] + _blocos_regras(s)
        embed = discord.Embed(title=s["premio"], description=cortar("\n\n".join(partes), 4000), color=s.get("cor", SORTEIO_COR_PADRAO))
        data = datetime.datetime.fromtimestamp(s["fim"], FUSO).strftime("%d/%m/%Y")
        embed.set_footer(text=f"Termina em • {data}")
    if s.get("imagem"):
        embed.set_image(url=s["imagem"])
    if s.get("thumb"):
        embed.set_thumbnail(url=s["thumb"])
    return embed


# ---------- regras de participação ----------
def verificar_requisitos(membro, s):
    """(pode, motivo). Cargo bloqueado sempre barra; cargo que 'ignora requisitos' passa por todo o resto."""
    ids = {r.id for r in membro.roles}
    bloqueado = [i for i in s.get("cargos_bloqueados", []) if i in ids]
    if bloqueado:
        return False, f"Você tem o cargo <@&{bloqueado[0]}>, que não pode participar deste sorteio."
    if any(i in ids for i in s.get("cargos_ignoram", [])):
        return True, ""
    permitidos = s.get("cargos_permitidos", [])
    if permitidos and not any(i in ids for i in permitidos):
        return False, "Você precisa ter um destes cargos para participar: " + _cargos_txt(permitidos)
    req = s.get("req") or {}
    if req.get("msgs_hoje"):
        feitas = contar_mensagens(membro.id, 1)
        if feitas < req["msgs_hoje"]:
            return False, (f"Você precisa ter enviado **{req['msgs_hoje']} mensagens hoje** (você enviou **{feitas}**). "
                           f"Converse no servidor e tente de novo!")
    if req.get("msgs_semana"):
        feitas = contar_mensagens(membro.id, 7)
        if feitas < req["msgs_semana"]:
            return False, f"Você precisa ter enviado **{req['msgs_semana']} mensagens nos últimos 7 dias** (você enviou **{feitas}**)."
    if req.get("nivel"):
        xp = (bot.banco.dados["xp"].get(str(membro.id)) or [0, 0])[0]
        nivel = calcular_nivel(xp)[0]
        if nivel < req["nivel"]:
            return False, f"Você precisa ser **nível {req['nivel']}** ou mais (você é nível **{nivel}**)."
    if req.get("dias_servidor"):
        dias = (discord.utils.utcnow() - membro.joined_at).days if membro.joined_at else 0
        if dias < req["dias_servidor"]:
            return False, f"Você precisa estar há **{req['dias_servidor']} dia(s)** no servidor (você está há **{dias}**)."
    if req.get("idade_conta"):
        dias = (discord.utils.utcnow() - membro.created_at).days
        if dias < req["idade_conta"]:
            return False, f"Sua conta precisa ter **{req['idade_conta']} dia(s)** ou mais (a sua tem **{dias}**)."
    return True, ""


def _ainda_valido(membro, s):
    """Conferência na hora de sortear: continua sem cargo bloqueado e (se precisar) com o cargo exigido."""
    ids = {r.id for r in membro.roles}
    if any(i in ids for i in s.get("cargos_bloqueados", [])):
        return False
    if any(i in ids for i in s.get("cargos_ignoram", [])):
        return True
    permitidos = s.get("cargos_permitidos", [])
    return not permitidos or any(i in ids for i in permitidos)


def entradas_do_membro(membro, s):
    """1 entrada + as extras dos cargos que ele tem. Booster multiplica (SORTEIO_PESO_BOOSTER)."""
    total = 1
    for rid, n in (s.get("extras") or {}).items():
        if membro.get_role(int(rid)):
            total += int(n)
    if getattr(membro, "premium_since", None) and SORTEIO_PESO_BOOSTER and SORTEIO_PESO_BOOSTER > 1:
        total *= int(SORTEIO_PESO_BOOSTER)
    return max(1, min(total, 500))


def sortear_ponderado(pares, quantidade):
    """pares = [(membro, entradas)]. Sorteia sem repetir; mais entradas = mais chance."""
    pool, escolhidos = list(pares), []
    while pool and len(escolhidos) < quantidade:
        i = random.choices(range(len(pool)), weights=[max(1, p) for _, p in pool], k=1)[0]
        escolhidos.append(pool.pop(i)[0])
    return escolhidos


# ---------- botão "Participar" (continua funcionando depois que o bot reinicia) ----------
class ViewSair(discord.ui.View):
    def __init__(self, msg_id):
        super().__init__(timeout=60)
        self.msg_id = msg_id

    @discord.ui.button(label="Sair do sorteio", style=discord.ButtonStyle.danger, emoji="🚪")
    async def sair(self, interaction: discord.Interaction, button: discord.ui.Button):
        s = bot.banco.dados["sorteios"].get(str(self.msg_id))
        if s is None or s.get("encerrado"):
            await interaction.response.edit_message(content="❌ Esse sorteio já foi encerrado.", view=None)
            return
        if interaction.user.id in s.get("participantes", []):
            s["participantes"].remove(interaction.user.id)
            bot.banco.sujo = True
        await interaction.response.edit_message(content="🚪 Você saiu do sorteio.", view=None)


class BotaoSorteio(discord.ui.DynamicItem[discord.ui.Button], template=r"k7ng:sorteio:entrar"):
    def __init__(self):
        super().__init__(discord.ui.Button(label="Participar", emoji=EMOJI_SORTEIO, style=discord.ButtonStyle.primary,
                                           custom_id="k7ng:sorteio:entrar"))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls()

    async def callback(self, interaction: discord.Interaction):
        guild, membro = interaction.guild, interaction.user
        if guild is None or guild.id != GUILD_ID or not isinstance(membro, discord.Member):
            return
        if not bot.banco_carregado:
            await interaction.response.send_message("⏳ O bot ainda está ligando. Tente de novo em alguns segundos.", ephemeral=True)
            return
        s = bot.banco.dados["sorteios"].get(str(interaction.message.id))
        if s is None or s.get("encerrado") or s.get("modo") != "botao":
            await interaction.response.send_message("❌ Esse sorteio já foi encerrado.", ephemeral=True)
            return
        participantes = s.setdefault("participantes", [])
        if membro.id in participantes:
            if s.get("pode_sair", True):
                await interaction.response.send_message("✅ Você já está participando! Quer sair do sorteio?",
                                                        view=ViewSair(interaction.message.id), ephemeral=True)
            else:
                await interaction.response.send_message("✅ Você já está participando! Boa sorte! 🍀", ephemeral=True)
            return
        ok, motivo = verificar_requisitos(membro, s)
        if not ok:
            await interaction.response.send_message(f"❌ {motivo}", ephemeral=True,
                                                    allowed_mentions=discord.AllowedMentions.none())
            return
        participantes.append(membro.id)
        bot.banco.sujo = True
        await interaction.response.send_message(
            f"🎉 Você entrou no sorteio **{s['premio']}**! Suas entradas: **{entradas_do_membro(membro, s)}**. Boa sorte! 🍀",
            ephemeral=True)


# ---------- publicar e encerrar ----------
async def publicar_sorteio(guild, rascunho):
    """Posta o sorteio e guarda no banco. Devolve (mensagem, dados) ou (None, texto_do_erro)."""
    destino = guild.get_channel_or_thread(rascunho["canal"])
    if destino is None:
        return None, "❌ O canal escolhido não existe mais. Escolha outro na aba **Geral**."
    s = dict(rascunho)
    s["fim"] = int(time.time()) + int(s["duracao"])
    s["participantes"] = []
    view = discord.ui.View(timeout=None)
    view.add_item(BotaoSorteio())
    conteudo = f"<@&{s['ping_cargo']}>" if s.get("ping_cargo") else None
    try:
        msg = await destino.send(content=conteudo, embed=embed_sorteio(s), view=view,
                                 allowed_mentions=discord.AllowedMentions(roles=True))
    except discord.HTTPException as e:
        return None, (f"❌ Não consegui publicar em {destino.mention} ({type(e).__name__}). "
                      f"Confira se o bot pode enviar mensagens e inserir links nesse canal.")
    bot.banco.dados["sorteios"][str(msg.id)] = s
    bot.banco.sujo = True
    return msg, s


async def _finalizar_botao(guild, msg_id, rerolar=False, quantidade=None):
    s = bot.banco.dados["sorteios"].get(str(msg_id))
    if s is None:
        return "❌ Não achei esse sorteio.", False

    def encerrar():
        s["encerrado"] = True
        s["encerrado_em"] = int(time.time())
        bot.banco.sujo = True

    canal = guild.get_channel_or_thread(s["canal"])
    if canal is None:
        try:
            canal = await bot.fetch_channel(s["canal"])
        except discord.HTTPException:
            canal = None
    if canal is None:
        encerrar()
        return "❌ O canal desse sorteio não existe mais.", False
    try:
        mensagem = await canal.fetch_message(int(msg_id))
    except discord.NotFound:
        encerrar()
        return "❌ A mensagem desse sorteio foi apagada.", False
    except discord.HTTPException:
        return "❌ Não consegui ler a mensagem do sorteio agora (tento de novo em instantes).", False

    quantidade = quantidade or s["ganhadores"]
    excluir = set(s.get("ja_ganharam", [])) | (set(s.get("vencedores", [])) if rerolar else set())
    elegiveis = []
    for uid in s.get("participantes", []):
        if uid in excluir:
            continue
        membro = guild.get_member(uid)
        if membro is None or not _ainda_valido(membro, s):
            continue
        elegiveis.append((membro, entradas_do_membro(membro, s)))
    escolhidos = sortear_ponderado(elegiveis, quantidade)
    encerrar()
    s["vencedores"] = [m.id for m in escolhidos]
    s["ja_ganharam"] = list(set(s.get("ja_ganharam", [])) | set(s["vencedores"]))
    mencoes = ", ".join(m.mention for m in escolhidos)

    try:
        await mensagem.edit(embed=embed_sorteio(s, encerrado=True, vencedores=mencoes, total=len(elegiveis)), view=None)
    except discord.HTTPException:
        pass

    if escolhidos:
        resgate = achar_canal_texto(guild, CANAL_TICKETS, ("ticket", "atendimento", "suporte"))
        onde = f"em {resgate.mention}" if resgate else "no canal de tickets"
        anuncio = (f"🎉 Parabéns {mencoes}! Você ganhou **{s['premio']}**!\n"
                   f"🎫 Para resgatar, abra um ticket {onde} (setor **Resgatar Sorteios**).")
    else:
        anuncio = f"😢 O sorteio de **{s['premio']}** terminou sem nenhum participante válido."
    try:
        await canal.send(anuncio, reference=mensagem, allowed_mentions=discord.AllowedMentions(users=True))
    except discord.HTTPException:
        pass
    if s.get("dm", True):
        for membro in escolhidos:
            try:
                await membro.send(f"🎉 Você ganhou **{s['premio']}** no sorteio do **{NOME_SERVIDOR}**! "
                                  f"Abra um ticket no servidor para resgatar.")
            except Exception:
                pass
    return f"✅ Sorteio finalizado! Ganhador(es): {mencoes or 'ninguém'}", True


async def finalizar_sorteio(guild, msg_id, rerolar=False, quantidade=None):
    """Encerra qualquer sorteio: os novos (botão) com a conta de entradas, os antigos (reação) como antes."""
    s = bot.banco.dados["sorteios"].get(str(msg_id))
    if s is not None and s.get("modo") == "botao":
        return await _finalizar_botao(guild, msg_id, rerolar, quantidade)
    return await _ORIG["finalizar_sorteio"](guild, msg_id, rerolar, quantidade)


# ======================================================================
# 🎛️ PAINEL DE CONFIGURAÇÃO (as abas)
# ======================================================================
def _defaults(ids, guild, tipo):
    """Pré-seleciona no menu o que já está configurado (se a versão do discord.py não suportar, só não pré-seleciona)."""
    try:
        t = discord.SelectDefaultValueType.role if tipo == "role" else discord.SelectDefaultValueType.channel
        saida = []
        for i in ids:
            existe = guild.get_role(i) if tipo == "role" else guild.get_channel(i)
            if existe is not None:
                saida.append(discord.SelectDefaultValue(id=i, type=t))
        return saida
    except Exception:
        return []


def _erro(interaction, texto):
    return interaction.response.send_message(texto, ephemeral=True)


def _inteiro(txt, maximo=100000):
    txt = (txt or "").strip()
    if not txt:
        return 0
    if not txt.isdigit():
        return None
    n = int(txt)
    return n if n <= maximo else None


class SeletorCargos(discord.ui.RoleSelect):
    def __init__(self, painel, placeholder, linha, salvar, ids_atuais=(), maximo=25, minimo=0):
        kw = dict(placeholder=placeholder, min_values=minimo, max_values=maximo, row=linha)
        padrao = _defaults(list(ids_atuais), painel.guild, "role")
        try:
            if padrao:
                super().__init__(default_values=padrao, **kw)
            else:
                super().__init__(**kw)
        except TypeError:
            super().__init__(**kw)
        self.painel = painel
        self.salvar = salvar

    async def callback(self, interaction: discord.Interaction):
        self.salvar([r.id for r in self.values])
        await self.painel.atualizar(interaction)


class SeletorCanal(discord.ui.ChannelSelect):
    def __init__(self, painel, linha):
        kw = dict(channel_types=[discord.ChannelType.text, discord.ChannelType.news],
                  placeholder="Canal onde o sorteio será publicado", min_values=1, max_values=1, row=linha)
        padrao = _defaults([painel.s["canal"]], painel.guild, "channel")
        try:
            if padrao:
                super().__init__(default_values=padrao, **kw)
            else:
                super().__init__(**kw)
        except TypeError:
            super().__init__(**kw)
        self.painel = painel

    async def callback(self, interaction: discord.Interaction):
        self.painel.s["canal"] = self.values[0].id
        await self.painel.atualizar(interaction)


class ModalAparencia(discord.ui.Modal):
    def __init__(self, painel):
        super().__init__(title="Aparência do sorteio", timeout=600)
        self.painel = painel
        s = painel.s
        self.nome = discord.ui.TextInput(label="Nome do sorteio", default=s["premio"][:100], max_length=100)
        self.descricao = discord.ui.TextInput(label="Descrição do sorteio", style=discord.TextStyle.paragraph,
                                              default=s["descricao"] or None, required=False, max_length=1000)
        self.imagem = discord.ui.TextInput(label="Imagem da embed (link)", default=s["imagem"] or None, required=False, max_length=500)
        self.thumb = discord.ui.TextInput(label="Thumbnail da embed (link)", default=s["thumb"] or None, required=False, max_length=500)
        self.cor = discord.ui.TextInput(label="Cor da embed (hex, ex.: #29a6fe)", default=f"#{s['cor']:06x}", required=False, max_length=7)
        for item in (self.nome, self.descricao, self.imagem, self.thumb, self.cor):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        s = self.painel.s
        nome, imagem, thumb = self.nome.value.strip(), self.imagem.value.strip(), self.thumb.value.strip()
        if not nome:
            return await _erro(interaction, "❌ O nome do sorteio não pode ficar vazio.")
        for url in (imagem, thumb):
            if url and not url.lower().startswith(("http://", "https://")):
                return await _erro(interaction, "❌ Os links de imagem precisam começar com `http://` ou `https://`.")
        cor = s["cor"]
        texto_cor = self.cor.value.strip().lstrip("#")
        if texto_cor:
            try:
                cor = int(texto_cor, 16)
            except ValueError:
                cor = -1
            if not 0 <= cor <= 0xFFFFFF:
                return await _erro(interaction, "❌ Cor inválida. Use hexadecimal, tipo `#29a6fe`.")
        s.update(premio=nome, descricao=self.descricao.value.strip(), imagem=imagem, thumb=thumb, cor=cor)
        await self.painel.atualizar(interaction)


class ModalGeral(discord.ui.Modal):
    def __init__(self, painel):
        super().__init__(title="Duração e vencedores", timeout=600)
        self.painel = painel
        self.duracao = discord.ui.TextInput(label="Duração (ex.: 30m, 2h, 1d, 1d12h)", default=_dur_compacta(painel.s["duracao"]), max_length=20)
        self.ganhadores = discord.ui.TextInput(label="Quantidade de vencedores (1 a 20)", default=str(painel.s["ganhadores"]), max_length=2)
        self.add_item(self.duracao)
        self.add_item(self.ganhadores)

    async def on_submit(self, interaction: discord.Interaction):
        segundos = parse_duracao(self.duracao.value)
        if segundos is None or not 10 <= segundos <= 30 * 86400:
            return await _erro(interaction, "❌ Duração inválida. Use algo como `30m`, `2h`, `1d` ou `1d12h` (de 10 segundos até 30 dias).")
        ganhadores = _inteiro(self.ganhadores.value, 20)
        if not ganhadores:
            return await _erro(interaction, "❌ A quantidade de vencedores precisa ser de 1 a 20.")
        self.painel.s.update(duracao=segundos, ganhadores=ganhadores)
        await self.painel.atualizar(interaction)


class ModalRequisitos(discord.ui.Modal):
    CAMPOS = (("msgs_hoje", "Mensagens enviadas HOJE (mínimo)"), ("msgs_semana", "Mensagens nos últimos 7 dias (mínimo)"),
              ("nivel", "Nível mínimo (sistema de XP do bot)"), ("dias_servidor", "Dias mínimos no servidor"),
              ("idade_conta", "Idade mínima da conta (dias)"))

    def __init__(self, painel):
        super().__init__(title="Requisitos para participar", timeout=600)
        self.painel = painel
        self.entradas = {}
        for chave, rotulo in self.CAMPOS:
            atual = painel.s["req"].get(chave, 0)
            campo = discord.ui.TextInput(label=rotulo, default=str(atual) if atual else None, required=False,
                                         max_length=6, placeholder="0 = sem requisito")
            self.entradas[chave] = campo
            self.add_item(campo)

    async def on_submit(self, interaction: discord.Interaction):
        novos = {}
        for chave, rotulo in self.CAMPOS:
            n = _inteiro(self.entradas[chave].value)
            if n is None:
                return await _erro(interaction, f"❌ **{rotulo}**: use só números inteiros (0 = sem requisito).")
            novos[chave] = n
        self.painel.s["req"] = novos
        await self.painel.atualizar(interaction)


class ModalEntradas(discord.ui.Modal):
    def __init__(self, painel):
        super().__init__(title="Entradas extras do cargo", timeout=600)
        self.painel = painel
        atual = painel.s["extras"].get(str(painel.cargo_tmp))
        self.qtd = discord.ui.TextInput(label="Entradas extras (0 remove o cargo)", default=str(atual) if atual else None,
                                        max_length=3, placeholder="Ex.: 2")
        self.add_item(self.qtd)

    async def on_submit(self, interaction: discord.Interaction):
        n = _inteiro(self.qtd.value, 100)
        if n is None or not self.qtd.value.strip():
            return await _erro(interaction, "❌ Digite um número de 0 a 100.")
        chave, extras = str(self.painel.cargo_tmp), self.painel.s["extras"]
        if n == 0:
            extras.pop(chave, None)
        elif chave not in extras and len(extras) >= SORTEIO_MAX_EXTRAS:
            return await _erro(interaction, f"❌ Máximo de {SORTEIO_MAX_EXTRAS} cargos com entradas extras.")
        else:
            extras[chave] = n
        await self.painel.atualizar(interaction)


ABAS = (("aparencia", "Aparência", "🎨", 0), ("geral", "Geral", "⚙️", 0),
        ("cargos", "Cargos Permitidos/Bloqueados", "🛡️", 0), ("extras", "Entradas Extras", "➕", 0),
        ("req", "Requisitos", "📋", 1), ("misc", "Miscelânea", "🧩", 1))


def _embed_painel(p):
    s, guild, aba = p.s, p.guild, p.aba
    cor = s["cor"]
    if aba == "aparencia":
        embed = discord.Embed(title="🎨 Aparência", color=cor, description=(
            f"**Nome do Sorteio**\n{s['premio']}\n\n"
            f"**Descrição do Sorteio**\n{s['descricao'] or '*Sem descrição*'}\n\n"
            f"**Imagem da Embed**\n{s['imagem'] or '*Sem imagem*'}\n\n"
            f"**Thumbnail da Embed**\n{s['thumb'] or '*Sem thumbnail*'}\n\n"
            f"**Cor da Embed**\n#{s['cor']:06x}"))
    elif aba == "geral":
        canal = guild.get_channel_or_thread(s["canal"])
        embed = discord.Embed(title="⚙️ Geral", color=cor, description=(
            f"**Canal do Sorteio**\n{canal.mention if canal else '*Canal não encontrado*'}\n\n"
            f"**Duração**\n{_dur_seg(s['duracao'])}\n\n"
            f"**Quantidade de Vencedores**\n{s['ganhadores']}"))
    elif aba == "cargos":
        embed = discord.Embed(title="🛡️ Cargos Permitidos/Bloqueados", color=cor, description=(
            f"**Cargos Permitidos** (precisa ter um deles)\n{_cargos_txt(s['cargos_permitidos'])}\n\n"
            f"**Cargos Bloqueados** (não pode participar)\n{_cargos_txt(s['cargos_bloqueados'])}\n\n"
            f"**Cargos que Ignoram Requisitos**\n{_cargos_txt(s['cargos_ignoram'])}"))
    elif aba == "extras":
        linhas = [f"<@&{rid}>: **+{n}** entrada{'s' if int(n) != 1 else ''}" for rid, n in s["extras"].items()]
        escolhido = f"<@&{p.cargo_tmp}>" if p.cargo_tmp else "*Escolha um cargo no menu abaixo*"
        embed = discord.Embed(title="➕ Entradas Extras", color=cor, description=(
            f"**Cargos com entradas extras**\n{chr(10).join(linhas) if linhas else '*Nenhum*'}\n\n"
            f"**Cargo selecionado**\n{escolhido}\n\n"
            f"-# Escolha o cargo no menu e clique em **Definir entradas**."))
    elif aba == "req":
        req = s["req"]
        linhas = [f"• Mensagens hoje: **{req.get('msgs_hoje') or '—'}**",
                  f"• Mensagens nos últimos 7 dias: **{req.get('msgs_semana') or '—'}**",
                  f"• Nível mínimo: **{req.get('nivel') or '—'}**",
                  f"• Dias no servidor: **{req.get('dias_servidor') or '—'}**",
                  f"• Idade da conta (dias): **{req.get('idade_conta') or '—'}**"]
        embed = discord.Embed(title="📋 Requisitos", color=cor, description=(
            "\n".join(linhas) + "\n\n-# As mensagens são contadas a partir do momento em que o bot passou a contá-las. "
            "Cargos que ignoram requisitos pulam tudo isso."))
    else:
        ping = f"<@&{s['ping_cargo']}>" if s.get("ping_cargo") else "*Nenhum*"
        embed = discord.Embed(title="🧩 Miscelânea", color=cor, description=(
            f"**Avisar ganhadores no privado**\n{'Sim' if s.get('dm', True) else 'Não'}\n\n"
            f"**Participante pode sair do sorteio**\n{'Sim' if s.get('pode_sair', True) else 'Não'}\n\n"
            f"**Cargo mencionado ao publicar**\n{ping}"))
    embed.set_footer(text="Quando terminar, clique em ✅ Publicar • Painel só você vê")
    return embed


class PainelSorteio(discord.ui.View):
    def __init__(self, interacao, rascunho):
        super().__init__(timeout=840)
        self.interacao = interacao
        self.guild = interacao.guild
        self.dono_id = interacao.user.id
        self.s = rascunho
        self.aba = "aparencia"
        self.cargo_tmp = None
        self.montar()

    def embed(self):
        return _embed_painel(self)

    async def interaction_check(self, interaction: discord.Interaction):
        if interaction.user.id != self.dono_id:
            await interaction.response.send_message("❌ Esse painel é de quem usou o comando.", ephemeral=True)
            return False
        return True

    async def on_timeout(self):
        try:
            await self.interacao.edit_original_response(content="⌛ O painel expirou. Use `/sorteio criar` de novo.", embed=None, view=None)
        except Exception:
            pass

    async def atualizar(self, interaction):
        self.montar()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    def _botao(self, rotulo, emoji, callback, linha, estilo=discord.ButtonStyle.secondary, desativado=False):
        b = discord.ui.Button(label=rotulo, emoji=emoji, style=estilo, row=linha, disabled=desativado)
        b.callback = callback
        self.add_item(b)

    def _ir_para(self, chave):
        async def cb(interaction):
            self.aba = chave
            await self.atualizar(interaction)
        return cb

    def _salvar_lista(self, chave):
        def salvar(ids):
            self.s[chave] = ids[:25]
        return salvar

    def _salvar_ping(self, ids):
        self.s["ping_cargo"] = ids[0] if ids else 0

    def _salvar_tmp(self, ids):
        self.cargo_tmp = ids[0] if ids else None

    def _alternar(self, chave):
        async def cb(interaction):
            self.s[chave] = not self.s.get(chave, True)
            await self.atualizar(interaction)
        return cb

    def montar(self):
        self.clear_items()
        P, S = discord.ButtonStyle.primary, discord.ButtonStyle.secondary
        for chave, rotulo, emoji, linha in ABAS:
            self._botao(rotulo, emoji, self._ir_para(chave), linha, P if chave == self.aba else S, chave == self.aba)
        self._botao("Publicar", "✅", self._publicar, 1, discord.ButtonStyle.success)
        self._botao("Prévia", "👁️", self._previa, 1)
        self._botao("Cancelar", "❌", self._cancelar, 1, discord.ButtonStyle.danger)

        s = self.s
        if self.aba == "aparencia":
            self._botao("Editar aparência", "✏️", self._abrir_aparencia, 2, P)
        elif self.aba == "geral":
            self._botao("Editar duração e vencedores", "✏️", self._abrir_geral, 2, P)
            self.add_item(SeletorCanal(self, 3))
        elif self.aba == "cargos":
            self.add_item(SeletorCargos(self, "Cargos permitidos (precisa ter um deles)", 2, self._salvar_lista("cargos_permitidos"), s["cargos_permitidos"]))
            self.add_item(SeletorCargos(self, "Cargos bloqueados (não podem participar)", 3, self._salvar_lista("cargos_bloqueados"), s["cargos_bloqueados"]))
            self.add_item(SeletorCargos(self, "Cargos que ignoram os requisitos", 4, self._salvar_lista("cargos_ignoram"), s["cargos_ignoram"]))
        elif self.aba == "extras":
            self.add_item(SeletorCargos(self, "Escolha o cargo que vai ganhar entradas extras", 2, self._salvar_tmp,
                                        [self.cargo_tmp] if self.cargo_tmp else [], maximo=1, minimo=1))
            self._botao("Definir entradas", "➕", self._abrir_entradas, 3, P)
            self._botao("Remover cargo", "🗑️", self._remover_extra, 3)
            self._botao("Limpar tudo", "🧹", self._limpar_extras, 3, discord.ButtonStyle.danger)
        elif self.aba == "req":
            self._botao("Editar requisitos", "✏️", self._abrir_requisitos, 2, P)
            self._botao("Zerar requisitos", "🧹", self._zerar_requisitos, 2)
        else:
            self._botao(f"Avisar ganhadores no privado: {'sim' if s.get('dm', True) else 'não'}", "📩", self._alternar("dm"), 2)
            self._botao(f"Participante pode sair: {'sim' if s.get('pode_sair', True) else 'não'}", "🚪", self._alternar("pode_sair"), 2)
            self.add_item(SeletorCargos(self, "Cargo para mencionar ao publicar (opcional)", 3, self._salvar_ping,
                                        [s["ping_cargo"]] if s.get("ping_cargo") else [], maximo=1, minimo=0))

    # ----- ações -----
    async def _abrir_aparencia(self, interaction):
        await interaction.response.send_modal(ModalAparencia(self))

    async def _abrir_geral(self, interaction):
        await interaction.response.send_modal(ModalGeral(self))

    async def _abrir_requisitos(self, interaction):
        await interaction.response.send_modal(ModalRequisitos(self))

    async def _abrir_entradas(self, interaction):
        if not self.cargo_tmp:
            return await _erro(interaction, "❌ Escolha um cargo no menu primeiro.")
        await interaction.response.send_modal(ModalEntradas(self))

    async def _remover_extra(self, interaction):
        if not self.cargo_tmp or str(self.cargo_tmp) not in self.s["extras"]:
            return await _erro(interaction, "❌ Escolha, no menu, um cargo que já tenha entradas extras.")
        self.s["extras"].pop(str(self.cargo_tmp), None)
        await self.atualizar(interaction)

    async def _limpar_extras(self, interaction):
        self.s["extras"] = {}
        await self.atualizar(interaction)

    async def _zerar_requisitos(self, interaction):
        self.s["req"] = dict(REQ_PADRAO)
        await self.atualizar(interaction)

    async def _previa(self, interaction):
        previa = dict(self.s)
        previa["fim"] = int(time.time()) + int(previa["duracao"])
        await interaction.response.send_message("👁️ **Prévia** — é assim que o sorteio vai aparecer:", embed=embed_sorteio(previa), ephemeral=True)

    async def _cancelar(self, interaction):
        self.stop()
        await interaction.response.edit_message(content="❌ Criação do sorteio cancelada.", embed=None, view=None)

    async def _publicar(self, interaction):
        if self.guild.get_channel_or_thread(self.s["canal"]) is None:
            return await _erro(interaction, "❌ O canal escolhido não existe mais. Escolha outro na aba **Geral**.")
        await interaction.response.defer()
        msg, resultado = await publicar_sorteio(self.guild, self.s)
        if msg is None:
            await interaction.followup.send(resultado, ephemeral=True)
            return
        self.stop()
        await interaction.edit_original_response(
            content=f"✅ Sorteio publicado em {msg.channel.mention}! Termina {_ts(resultado['fim'])}. "
                    f"Para encerrar antes: `/sorteio encerrar` com o ID `{msg.id}`.",
            embed=None, view=None)


# ---------- Painel no visual da Loritta (Components V2: discord.py 2.6+) ----------
def _v_nome(s, v):
    v = v.strip()
    if not v:
        return "❌ O nome do sorteio não pode ficar vazio."
    s["premio"] = v


def _v_descricao(s, v):
    s["descricao"] = v.strip()


def _v_url(chave):
    def aplicar(s, v):
        v = v.strip()
        if v and not v.lower().startswith(("http://", "https://")):
            return "❌ O link precisa começar com `http://` ou `https://`."
        s[chave] = v
    return aplicar


def _v_cor(s, v):
    texto = v.strip().lstrip("#")
    if not texto:
        return None
    try:
        cor = int(texto, 16)
    except ValueError:
        cor = -1
    if not 0 <= cor <= 0xFFFFFF:
        return "❌ Cor inválida. Use hexadecimal, tipo `#29a6fe`."
    s["cor"] = cor


def _v_duracao(s, v):
    segundos = parse_duracao(v)
    if segundos is None or not 10 <= segundos <= 30 * 86400:
        return "❌ Duração inválida. Use algo como `30m`, `2h`, `1d` ou `1d12h` (de 10 segundos até 30 dias)."
    s["duracao"] = segundos


def _v_ganhadores(s, v):
    n = _inteiro(v, 20)
    if not n:
        return "❌ A quantidade de vencedores precisa ser de 1 a 20."
    s["ganhadores"] = n


def _v_req(chave):
    def aplicar(s, v):
        n = _inteiro(v)
        if n is None:
            return "❌ Use só números inteiros (0 = sem requisito)."
        s["req"][chave] = n
    return aplicar


# chave -> (título da janelinha, rótulo do campo, valor atual, parágrafo?, tamanho máximo, validador)
_CAMPOS = {
    "nome": ("Nome do sorteio", "Nome do sorteio", lambda s: s["premio"], False, 100, _v_nome),
    "descricao": ("Descrição do sorteio", "Descrição do sorteio", lambda s: s["descricao"], True, 1000, _v_descricao),
    "imagem": ("Imagem da embed", "Imagem da embed (link)", lambda s: s["imagem"], False, 500, _v_url("imagem")),
    "thumb": ("Thumbnail da embed", "Thumbnail da embed (link)", lambda s: s["thumb"], False, 500, _v_url("thumb")),
    "cor": ("Cor da embed", "Cor da embed (hex, ex.: #29a6fe)", lambda s: f"#{s['cor']:06x}", False, 7, _v_cor),
    "duracao": ("Duração do sorteio", "Duração (ex.: 30m, 2h, 1d, 1d12h)", lambda s: _dur_compacta(s["duracao"]), False, 20, _v_duracao),
    "ganhadores": ("Vencedores", "Quantidade de vencedores (1 a 20)", lambda s: str(s["ganhadores"]), False, 2, _v_ganhadores),
    "req_msgs_hoje": ("Mensagens hoje", "Mensagens enviadas HOJE (mínimo)", lambda s: str(s["req"].get("msgs_hoje") or ""), False, 6, _v_req("msgs_hoje")),
    "req_msgs_semana": ("Mensagens na semana", "Mensagens nos últimos 7 dias (mínimo)", lambda s: str(s["req"].get("msgs_semana") or ""), False, 6, _v_req("msgs_semana")),
    "req_nivel": ("Nível mínimo", "Nível mínimo (sistema de XP do bot)", lambda s: str(s["req"].get("nivel") or ""), False, 6, _v_req("nivel")),
    "req_dias_servidor": ("Dias no servidor", "Dias mínimos no servidor", lambda s: str(s["req"].get("dias_servidor") or ""), False, 6, _v_req("dias_servidor")),
    "req_idade_conta": ("Idade da conta", "Idade mínima da conta (dias)", lambda s: str(s["req"].get("idade_conta") or ""), False, 6, _v_req("idade_conta")),
}
_OBRIGATORIOS = {"nome", "duracao", "ganhadores"}


class ModalCampo(discord.ui.Modal):
    """Janelinha de UM campo só (o botão 'Alterar' de cada linha do painel)."""
    def __init__(self, painel, chave):
        titulo, rotulo, atual, longo, maximo, validador = _CAMPOS[chave]
        super().__init__(title=titulo[:45], timeout=600)
        self.painel, self.validador = painel, validador
        valor = atual(painel.s)
        self.campo = discord.ui.TextInput(
            label=rotulo[:45], style=discord.TextStyle.paragraph if longo else discord.TextStyle.short,
            default=(valor[:maximo] or None), required=chave in _OBRIGATORIOS, max_length=maximo)
        self.add_item(self.campo)

    async def on_submit(self, interaction: discord.Interaction):
        erro = self.validador(self.painel.s, self.campo.value)
        if erro:
            return await _erro(interaction, erro)
        await self.painel.atualizar(interaction)


_HAS_V2 = all(hasattr(discord.ui, n) for n in ("LayoutView", "Container", "Section", "TextDisplay", "ActionRow"))


def _layout_texto(texto):
    v = discord.ui.LayoutView(timeout=None)
    v.add_item(discord.ui.TextDisplay(texto))
    return v


if _HAS_V2:
    class PainelSorteioV2(discord.ui.LayoutView):
        """O mesmo painel, no visual da Loritta: caixa colorida, cada campo com o botão 'Alterar' do lado e as abas embaixo."""
        def __init__(self, interacao, rascunho):
            super().__init__(timeout=840)
            self.interacao = interacao
            self.guild = interacao.guild
            self.dono_id = interacao.user.id
            self.s = rascunho
            self.aba = "aparencia"
            self.cargo_tmp = None
            self.montar()

        async def interaction_check(self, interaction: discord.Interaction):
            if interaction.user.id != self.dono_id:
                await interaction.response.send_message("❌ Esse painel é de quem usou o comando.", ephemeral=True)
                return False
            return True

        async def on_timeout(self):
            try:
                await self.interacao.edit_original_response(view=_layout_texto("⌛ O painel expirou. Use `/sorteio criar` de novo."))
            except Exception:
                pass

        async def atualizar(self, interaction):
            self.montar()
            await interaction.response.edit_message(view=self)

        # ----- peças -----
        def _botao(self, rotulo, emoji, callback, estilo=None, desativado=False):
            b = discord.ui.Button(label=rotulo, emoji=emoji, style=estilo or discord.ButtonStyle.secondary, disabled=desativado)
            b.callback = callback
            return b

        def _linha(self, *itens):
            fila = discord.ui.ActionRow()
            for item in itens:
                fila.add_item(item)
            return fila

        def _modal(self, chave):
            async def cb(interaction):
                await interaction.response.send_modal(ModalCampo(self, chave))
            return cb

        def _ir_para(self, chave):
            async def cb(interaction):
                self.aba = chave
                await self.atualizar(interaction)
            return cb

        def _salvar_lista(self, chave):
            def salvar(ids):
                self.s[chave] = ids[:25]
            return salvar

        def _salvar_ping(self, ids):
            self.s["ping_cargo"] = ids[0] if ids else 0

        def _salvar_tmp(self, ids):
            self.cargo_tmp = ids[0] if ids else None

        def _alternar(self, chave):
            async def cb(interaction):
                self.s[chave] = not self.s.get(chave, True)
                await self.atualizar(interaction)
            return cb

        # ----- montagem das abas -----
        def montar(self):
            UI, s = discord.ui, self.s
            P, S, D = discord.ButtonStyle.primary, discord.ButtonStyle.secondary, discord.ButtonStyle.danger
            self.clear_items()
            try:
                caixa = UI.Container(accent_colour=discord.Colour(s["cor"]))
            except TypeError:
                caixa = UI.Container(accent_color=discord.Colour(s["cor"]))

            def titulo(texto):
                caixa.add_item(UI.TextDisplay(f"## {texto}"))

            def campo(rotulo, valor, chave_modal, texto_botao="Alterar", callback=None):
                caixa.add_item(UI.Section(UI.TextDisplay(f"**{rotulo}**\n{valor}"),
                                          accessory=self._botao(texto_botao, None, callback or self._modal(chave_modal), P)))

            aba = self.aba
            if aba == "aparencia":
                titulo("🎨 Aparência")
                campo("Nome do Sorteio", cortar(s["premio"], 200), "nome")
                campo("Descrição do Sorteio", cortar(s["descricao"], 300) or "*Sem descrição*", "descricao")
                campo("Imagem da Embed", cortar(s["imagem"], 120) or "*Sem imagem*", "imagem")
                campo("Thumbnail da Embed", cortar(s["thumb"], 120) or "*Sem thumbnail*", "thumb")
                campo("Cor da Embed", f"#{s['cor']:06x}", "cor")
            elif aba == "geral":
                titulo("⚙️ Geral")
                canal = self.guild.get_channel_or_thread(s["canal"])
                caixa.add_item(UI.TextDisplay(f"**Canal do Sorteio**\n{canal.mention if canal else '*Canal não encontrado*'}"))
                caixa.add_item(self._linha(SeletorCanal(self, None)))
                campo("Duração", _dur_seg(s["duracao"]), "duracao")
                campo("Quantidade de Vencedores", str(s["ganhadores"]), "ganhadores")
            elif aba == "cargos":
                titulo("🛡️ Cargos Permitidos/Bloqueados")
                for rotulo, chave, dica in (
                        ("Cargos Permitidos (precisa ter um deles)", "cargos_permitidos", "Escolha os cargos permitidos"),
                        ("Cargos Bloqueados (não podem participar)", "cargos_bloqueados", "Escolha os cargos bloqueados"),
                        ("Cargos que Ignoram Requisitos", "cargos_ignoram", "Escolha os cargos que ignoram os requisitos")):
                    caixa.add_item(UI.TextDisplay(f"**{rotulo}**\n{_cargos_txt(s[chave])}"))
                    caixa.add_item(self._linha(SeletorCargos(self, dica, None, self._salvar_lista(chave), s[chave])))
            elif aba == "extras":
                titulo("➕ Entradas Extras")
                linhas = [f"<@&{rid}>: **+{n}** entrada{'s' if int(n) != 1 else ''}" for rid, n in s["extras"].items()]
                caixa.add_item(UI.TextDisplay("**Cargos com entradas extras**\n" + ("\n".join(linhas) if linhas else "*Nenhum*")))
                escolhido = f"<@&{self.cargo_tmp}>" if self.cargo_tmp else "*Escolha um cargo no menu abaixo*"
                caixa.add_item(UI.TextDisplay(f"**Cargo selecionado**\n{escolhido}"))
                caixa.add_item(self._linha(SeletorCargos(self, "Escolha o cargo que vai ganhar entradas extras", None, self._salvar_tmp,
                                                         [self.cargo_tmp] if self.cargo_tmp else [], maximo=1, minimo=1)))
                caixa.add_item(self._linha(self._botao("Definir entradas", "➕", self._abrir_entradas, P),
                                           self._botao("Remover cargo", "🗑️", self._remover_extra),
                                           self._botao("Limpar tudo", "🧹", self._limpar_extras, D)))
            elif aba == "req":
                titulo("📋 Requisitos")
                req = s["req"]
                for rotulo, chave in (("Mensagens enviadas hoje", "msgs_hoje"), ("Mensagens nos últimos 7 dias", "msgs_semana"),
                                      ("Nível mínimo", "nivel"), ("Dias no servidor", "dias_servidor"), ("Idade da conta (dias)", "idade_conta")):
                    campo(rotulo, str(req.get(chave) or "Sem requisito"), "req_" + chave)
                caixa.add_item(self._linha(self._botao("Zerar requisitos", "🧹", self._zerar_requisitos)))
            else:
                titulo("🧩 Miscelânea")
                campo("Avisar ganhadores no privado", "Sim" if s.get("dm", True) else "Não", None, "Alternar", self._alternar("dm"))
                campo("Participante pode sair do sorteio", "Sim" if s.get("pode_sair", True) else "Não", None, "Alternar", self._alternar("pode_sair"))
                ping = f"<@&{s['ping_cargo']}>" if s.get("ping_cargo") else "*Nenhum*"
                caixa.add_item(UI.TextDisplay(f"**Cargo mencionado ao publicar**\n{ping}"))
                caixa.add_item(self._linha(SeletorCargos(self, "Cargo para mencionar ao publicar (opcional)", None, self._salvar_ping,
                                                         [s["ping_cargo"]] if s.get("ping_cargo") else [], maximo=1, minimo=0)))
            caixa.add_item(UI.TextDisplay("-# Quando terminar, clique em ✅ Publicar • só você vê este painel"))
            self.add_item(caixa)

            abas_1, abas_2 = [], []
            for chave, rotulo, emoji, linha in ABAS:
                b = self._botao(rotulo, emoji, self._ir_para(chave), P if chave == aba else S, chave == aba)
                (abas_1 if linha == 0 else abas_2).append(b)
            abas_2 += [self._botao("Publicar", "✅", self._publicar, discord.ButtonStyle.success),
                       self._botao("Prévia", "👁️", self._previa), self._botao("Cancelar", "❌", self._cancelar, D)]
            self.add_item(self._linha(*abas_1))
            self.add_item(self._linha(*abas_2))

        # ----- ações -----
        async def _abrir_entradas(self, interaction):
            if not self.cargo_tmp:
                return await _erro(interaction, "❌ Escolha um cargo no menu primeiro.")
            await interaction.response.send_modal(ModalEntradas(self))

        async def _remover_extra(self, interaction):
            if not self.cargo_tmp or str(self.cargo_tmp) not in self.s["extras"]:
                return await _erro(interaction, "❌ Escolha, no menu, um cargo que já tenha entradas extras.")
            self.s["extras"].pop(str(self.cargo_tmp), None)
            await self.atualizar(interaction)

        async def _limpar_extras(self, interaction):
            self.s["extras"] = {}
            await self.atualizar(interaction)

        async def _zerar_requisitos(self, interaction):
            self.s["req"] = dict(REQ_PADRAO)
            await self.atualizar(interaction)

        async def _previa(self, interaction):
            previa = dict(self.s)
            previa["fim"] = int(time.time()) + int(previa["duracao"])
            await interaction.response.send_message("👁️ **Prévia** — é assim que o sorteio vai aparecer:", embed=embed_sorteio(previa), ephemeral=True)

        async def _cancelar(self, interaction):
            self.stop()
            await interaction.response.edit_message(view=_layout_texto("❌ Criação do sorteio cancelada."))

        async def _publicar(self, interaction):
            if self.guild.get_channel_or_thread(self.s["canal"]) is None:
                return await _erro(interaction, "❌ O canal escolhido não existe mais. Escolha outro na aba **Geral**.")
            await interaction.response.defer()
            msg, resultado = await publicar_sorteio(self.guild, self.s)
            if msg is None:
                await interaction.followup.send(resultado, ephemeral=True)
                return
            self.stop()
            await interaction.edit_original_response(view=_layout_texto(
                f"✅ Sorteio publicado em {msg.channel.mention}! Termina {_ts(resultado['fim'])}.\n"
                f"-# Para encerrar antes: `/sorteio encerrar` com o ID `{msg.id}`."))


async def _abrir_painel_sorteio(interaction, premio, duracao, ganhadores, canal):
    if not bot.banco_carregado:
        await interaction.response.send_message("⏳ O bot ainda está ligando. Tente de novo em alguns segundos.", ephemeral=True)
        return
    segundos = 86400
    if duracao:
        segundos = parse_duracao(duracao)
        if segundos is None or not 10 <= segundos <= 30 * 86400:
            await interaction.response.send_message(
                "❌ Duração inválida. Use algo como `30m`, `2h`, `1d` ou `1d12h` (de 10 segundos até 30 dias).", ephemeral=True)
            return
    destino = canal or achar_canal_texto(interaction.guild, CANAL_SORTEIOS) or interaction.channel
    rascunho = rascunho_novo(interaction.user.id, destino.id, premio or "Novo sorteio", segundos, ganhadores)
    if _HAS_V2:
        try:
            await interaction.response.send_message(view=PainelSorteioV2(interaction, rascunho), ephemeral=True)
            return
        except Exception as e:
            print(f"[Extras] Painel estilo Loritta falhou, usando o clássico: {e!r}")
    painel = PainelSorteio(interaction, rascunho)
    if interaction.response.is_done():
        await interaction.followup.send(embed=painel.embed(), view=painel, ephemeral=True)
    else:
        await interaction.response.send_message(embed=painel.embed(), view=painel, ephemeral=True)


# ======================================================================
# 📊 SERVER STATS (categoria com canais de voz travados: todo mundo vê, ninguém entra)
# ======================================================================
_MESES = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez")
_DIAS = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")
STATS_ORDEM = ("data", "convite", "membros", "boosts", "voz", "presencas")


def _textos_stats(guild):
    """Nome de cada canal de estatística (chave -> texto)."""
    agora = datetime.datetime.now(FUSO)
    textos = {"data": f"📅 {_DIAS[agora.weekday()]}, {agora.day} {_MESES[agora.month - 1]}"}
    convite = STATS_CONVITE.strip() or (f".gg/{guild.vanity_url_code}" if getattr(guild, "vanity_url_code", None) else "")
    if convite:
        textos["convite"] = f"🔗 {convite}"
    textos["membros"] = f"👥 Membros: {guild.member_count}"
    textos["boosts"] = f"💎 Boosts: {guild.premium_subscription_count}"
    em_call = sum(len(c.members) for c in list(guild.voice_channels) + list(guild.stage_channels))
    textos["voz"] = f"🔊 Em call: {em_call}"
    if STATS_USAR_PRESENCAS and bot.intents.presences:
        online = ocupado = ausente = 0
        for m in guild.members:
            if m.bot:
                continue
            if m.status is discord.Status.online:
                online += 1
            elif m.status is discord.Status.dnd:
                ocupado += 1
            elif m.status is discord.Status.idle:
                ausente += 1
        textos["presencas"] = f"🟢 {online} ⛔ {ocupado} 🌙 {ausente}"
    return textos


def _overwrites_stats(guild):
    return {guild.default_role: discord.PermissionOverwrite(view_channel=True, connect=False)}


async def sincronizar_stats(guild):
    """Cria a categoria/canais que faltam e atualiza os nomes que mudaram (só mexe no que mudou)."""
    cfg = bot.banco.dados.setdefault("stats", {})
    categoria = guild.get_channel(cfg.get("categoria", 0))
    if not isinstance(categoria, discord.CategoryChannel):
        categoria = await guild.create_category(STATS_TITULO, overwrites=_overwrites_stats(guild), position=0,
                                                reason="Server Stats")
        cfg["categoria"], cfg["canais"], cfg["ultimo"] = categoria.id, {}, {}
    canais, ultimo = cfg.setdefault("canais", {}), cfg.setdefault("ultimo", {})
    textos = _textos_stats(guild)
    for chave in STATS_ORDEM:
        texto = textos.get(chave)
        if texto is None:
            continue
        canal = guild.get_channel(canais.get(chave, 0))
        if canal is None:
            canal = await guild.create_voice_channel(texto[:100], category=categoria, overwrites=_overwrites_stats(guild),
                                                     reason="Server Stats")
            canais[chave], ultimo[chave] = canal.id, texto
        elif ultimo.get(chave) != texto:
            await canal.edit(name=texto[:100], reason="Server Stats")
            ultimo[chave] = texto
    bot.banco.sujo = True


async def remover_stats(guild):
    cfg = bot.banco.dados.get("stats") or {}
    apagados = 0
    for cid in list((cfg.get("canais") or {}).values()) + [cfg.get("categoria", 0)]:
        canal = guild.get_channel(cid) if cid else None
        if canal is not None:
            try:
                await canal.delete(reason="Server Stats removido")
                apagados += 1
            except discord.HTTPException:
                pass
    bot.banco.dados["stats"] = {}
    bot.banco.sujo = True
    return apagados


@tasks.loop(minutes=STATS_INTERVALO_MIN)
async def loop_stats():
    if not bot.banco_carregado:
        return
    cfg = bot.banco.dados.get("stats")
    guild = _guild()
    if not cfg or not cfg.get("categoria") or guild is None:
        return
    if not isinstance(guild.get_channel(cfg["categoria"]), discord.CategoryChannel):
        bot.banco.dados["stats"] = {}      # apagaram a categoria na mão: entendemos como "remover"
        bot.banco.sujo = True
        return
    try:
        await sincronizar_stats(guild)
    except Exception as e:
        print(f"[Aviso] Erro ao atualizar o Server Stats: {e!r}")


@loop_stats.before_loop
async def _antes_do_stats():
    await bot.wait_until_ready()


# ======================================================================
# 🔧 COMANDOS NOVOS
# ======================================================================
def _registrar_cmd_sorteio():
    """/sorteio criar: troca o antigo (por reação) pelo novo, com painel de abas."""
    try:
        sorteio_grupo.remove_command("criar")
    except Exception:
        pass

    @sorteio_grupo.command(name="criar", description="Cria um sorteio com painel de abas (cargos, entradas extras, requisitos...).")
    @app_commands.describe(premio="Nome do sorteio (dá para mudar no painel)",
                           duracao="Ex.: 30m, 2h, 1d, 1d12h (padrão: 1d)",
                           ganhadores="Quantos ganhadores (1 a 20)", canal="Canal do sorteio (vazio = canal padrão)")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def sorteio_criar_v2(interaction: discord.Interaction, premio: Optional[app_commands.Range[str, 1, 100]] = None,
                               duracao: Optional[str] = None, ganhadores: app_commands.Range[int, 1, 20] = 1,
                               canal: Optional[discord.TextChannel] = None):
        await _abrir_painel_sorteio(interaction, premio, duracao, ganhadores, canal)


def _registrar_cmd_stats():
    """/stats: cria/atualiza ou remove a categoria de Server Stats."""
    @bot.tree.command(name="stats", description="Server Stats: categoria com canais de voz travados (membros, boosts, data...).",
                      guild=GUILD_OBJ)
    @app_commands.describe(acao="O que fazer")
    @app_commands.choices(acao=[
        app_commands.Choice(name="Criar / atualizar agora", value="criar"),
        app_commands.Choice(name="Remover a categoria de stats", value="remover"),
    ])
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def stats_slash(interaction: discord.Interaction, acao: app_commands.Choice[str]):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        if not bot.banco_carregado:
            await interaction.followup.send("⏳ O bot ainda está ligando. Tente de novo em alguns segundos.")
            return
        if acao.value == "remover":
            n = await remover_stats(guild)
            await interaction.followup.send(f"🧹 Server Stats removido ({n} canal(is)/categoria apagado(s)).")
            return
        try:
            await sincronizar_stats(guild)
        except discord.HTTPException as e:
            await interaction.followup.send(f"❌ Não consegui criar/atualizar ({type(e).__name__}). O bot precisa da permissão **Gerenciar Canais**.")
            return
        aviso = ""
        if STATS_USAR_PRESENCAS and not bot.intents.presences:
            aviso = ("\n⚠️ `STATS_USAR_PRESENCAS` está ligado, mas o bot não tem o *Presence Intent*. "
                     "Ligue no Portal do Desenvolvedor e coloque `intents.presences = True` no bot.py.")
        await interaction.followup.send(f"✅ Server Stats pronto! Os nomes se atualizam a cada {STATS_INTERVALO_MIN} min.{aviso}")


# ======================================================================
# 🚀 INSTALAÇÃO
# ======================================================================
def _registrar_botao_sorteio():
    """Registra o botão 'Participar' (persistente). Se a versão do discord.py não deixar antes de conectar, tenta no on_ready."""
    global _BOTAO_PENDENTE
    try:
        bot.add_dynamic_items(BotaoSorteio)
        _BOTAO_PENDENTE = False
    except Exception as e:
        _BOTAO_PENDENTE = True
        print(f"[Extras] Botão de sorteio será registrado quando o bot ficar pronto ({e!r})")


def instalar(ns):
    """Chame no final do bot.py:  import k7ng_extras; k7ng_extras.instalar(globals())"""
    _injetar(ns)

    def tentar(nome, funcao):
        try:
            funcao()
            _STATUS[nome] = "ok"
        except Exception as e:
            _STATUS[nome] = f"{type(e).__name__}: {e}"
            print(f"[Extras] ❌ Falha ao instalar '{nome}': {e!r}")

    def corrigir_xp():
        for chave, valor in XP_PADROES.items():
            ns.setdefault(chave, valor)

    def guardar_originais():
        _ORIG["dar_xp"] = ns["dar_xp"]
        _ORIG["finalizar_sorteio"] = ns["finalizar_sorteio"]

    def trocar_funcoes():
        for chave in LOGS_ANTIGOS_REMOVIDOS:       # automod: acabou, tudo vai pro geral
            CANAIS_LOG.pop(chave, None)
        geral_id = CANAIS_LOG["geral"][0] if "geral" in CANAIS_LOG else 0
        for tipo, (canal_id, nome, descricao) in LOGS_NOVOS.items():
            if TUDO_NO_GERAL and geral_id:
                canal_id = geral_id
            CANAIS_LOG[tipo] = (canal_id, nome, "LOGS", descricao)
        g = globals()
        for nome in ("enviar_log", "enviar_alerta", "log_punicao", "log_automod", "log_mensagem_apagada",
                     "log_mensagem_editada", "log_apagadas_em_massa", "log_entrada", "log_saida", "log_apelido",
                     "log_usuario", "log_voz", "log_auditoria", "log_comando", "criar_canal_log",
                     "achar_formatacao_abusiva", "finalizar_sorteio", "dar_xp"):
            ns[nome] = g[nome]

    def ligar_eventos():
        bot.event(on_raw_message_delete)
        bot.add_listener(_ao_atualizar_membro, "on_member_update")
        bot.add_listener(_ao_mensagem_extra, "on_message")
        bot.add_listener(_ao_voto_enquete, "on_raw_poll_vote_add")
        bot.add_listener(_ao_voto_enquete_removido, "on_raw_poll_vote_remove")
        bot.add_listener(_ao_automod_discord, "on_automod_action")
        bot.add_listener(_ao_ligar, "on_ready")
        _registrar_botao_sorteio()

    def avisos():
        if STATS_USAR_PRESENCAS and not bot.intents.presences:
            print("[Extras] ⚠️ STATS_USAR_PRESENCAS está ligado, mas o bot não tem o Presence Intent: a linha 🟢⛔🌙 não vai aparecer.")

    tentar("XP (configurações que faltavam)", corrigir_xp)
    tentar("Funções originais guardadas", guardar_originais)
    tentar("Logs estilo Loritta + anti-spam sem emoji", trocar_funcoes)
    tentar("Eventos (enquetes, AutoMod do Discord, foto do servidor...)", ligar_eventos)
    tentar("Comando /sorteio criar", _registrar_cmd_sorteio)
    tentar("Comando /stats", _registrar_cmd_stats)
    tentar("Avisos", avisos)
    falhas = [n for n, e in _STATUS.items() if e != "ok"]
    if falhas:
        print(f"[Extras] ⚠️ Instalado, mas COM {len(falhas)} FALHA(S): {', '.join(falhas)}")
    else:
        print("[Extras] Plug-in instalado sem erros.")
