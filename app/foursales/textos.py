"""Normalização dos textos que vão no PDF (título, segmento, localização, modelo)."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

_UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB",
    "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}
_SEP = re.compile(r"\s+[-–|]\s+")
_SEGMENTO_MAX = 30


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def _parece_local(parte: str, cidades: set[str]) -> bool:
    p = parte.strip()
    if re.fullmatch(r"\(?[A-Z]{2}\)?", p) and p.strip("()") in _UFS:
        return True
    if re.search(r"\((?:%s)\)\s*$" % "|".join(_UFS), p):  # "Biguaçu (SC)"
        return True
    base = _sem_acento(re.sub(r"\(.*?\)", "", p)).strip(" ,/")
    return bool(base) and any(base == c or base.startswith(c) for c in cidades)


def limpar_titulo(cargo: str, localizacoes: list[str]) -> str:
    """Tira a localização que alguns cards colam no título.

    "Gerente Marketing - Biguaçu (SC)" → "Gerente Marketing"
    "Executivo(a) de Vendas B2B | Porto Alegre (RS)" → "Executivo(a) de Vendas B2B"
    "Gerente Regional de Vendas | SP" → "Gerente Regional de Vendas"
    "Executivo(a) de Vendas B2B | Gestão de Frotas Campo Grande/MS"
        → "Executivo(a) de Vendas B2B | Gestão de Frotas"
    "Gerente Comercial | Mato Grosso do Sul" → "Gerente Comercial"
    "Gerente de Vendas - Papel e Celulose" → mantém (não é local)
    """
    cidades = {_sem_acento(l.split(",")[0].split("|")[0]).strip() for l in localizacoes if l}
    original = re.sub(r"\s+", " ", cargo.strip())
    # 1º o título inteiro ("Executivo de Vendas em Campinas - SP"), depois trecho a trecho
    original = _tirar_local_do_fim(original, cidades) or original
    seps = _SEP.findall(original)
    partes = _SEP.split(original)
    while len(partes) > 1 and _parece_local(partes[-1], cidades):
        partes.pop()
    # local colado no fim do último trecho, sem separador ("Gestão de Frotas Campo Grande/MS")
    ultimo = _tirar_local_do_fim(partes[-1], cidades)
    if ultimo:
        partes[-1] = ultimo
    elif len(partes) > 1:
        partes.pop()
    titulo = partes[0]
    for sep, parte in zip(seps, partes[1:]):
        titulo += sep + parte  # mantém o separador original (" | " continua " | ")
    return titulo.strip() or cargo.strip()


@lru_cache(maxsize=1)
def _municipios() -> tuple[dict[str, set[str]], dict[str, str]]:
    """UF → cidades (sem acento) e nome do estado (sem acento) → UF, da lista do IBGE."""
    dados = json.loads((Path(__file__).with_name("municipios.json")).read_text(encoding="utf-8"))
    cidades = {uf: {_sem_acento(c) for c in d["cidades"]} for uf, d in dados.items()}
    estados = {_sem_acento(d["estado"]): uf for uf, d in dados.items()}
    return cidades, estados


_UF_FIM = re.compile(r"\s*(?:[/,\-–|]\s*|\(\s*|\s)(%s)\s*\)?\s*$" % "|".join(sorted(_UFS)))
_LIXO_FIM = " ,/-–|("


def _corta_fim(texto: str, nomes: set[str]) -> str | None:
    """Se `texto` termina (palavra inteira, sem acento/caixa) com um dos nomes, devolve o que sobra."""
    t = _sem_acento(texto)
    melhor = None
    for n in nomes:
        if n and t.endswith(n) and (len(t) == len(n) or not t[-len(n) - 1].isalnum()):
            if melhor is None or len(n) > len(melhor):
                melhor = n
    return None if melhor is None else texto[: len(texto) - len(melhor)]


def _sem_conector(s: str) -> str:
    """"Vendas em" / "Goiânia/GO e" / "Estado de" → tira a palavra de ligação que sobrou no fim."""
    s = s.rstrip(_LIXO_FIM)
    return re.sub(r"(?i)\s+(estado d[eo]s?|regi[aã]o d[eo]|e|em|no|na|nos|nas|de|do|da|para)$", "", s).rstrip(_LIXO_FIM)


def _tirar_local_do_fim(parte: str, cidades_vaga: set[str]) -> str:
    """Remove "Cidade/UF", "Cidade (UF)", "Cidade - UF", " UF", nome do estado ou cidade da vaga
    do fim do trecho. Cidade fora da vaga só sai quando vem colada numa UF (evita cortar
    palavras do cargo que também são nome de cidade). Pode devolver "" se o trecho era só local."""
    por_uf, estados = _municipios()
    s = parte.rstrip()
    for _ in range(3):  # "Campo Grande/MS - Mato Grosso do Sul" etc.
        antes = s
        m = _UF_FIM.search(s)
        if m and (m.start() > 0 or s.strip() == m.group(1)):
            uf = m.group(1)
            resto = s[: m.start()].rstrip(_LIXO_FIM)
            cortado = _corta_fim(resto, por_uf.get(uf, set()) | cidades_vaga)
            s = _sem_conector(cortado if cortado is not None else resto)
        else:
            cortado = _corta_fim(s, set(estados) | cidades_vaga)
            if cortado is not None:
                s = _sem_conector(cortado)
        if s == antes:
            break
    return s.strip()


def formatar_localizacao(loc: str) -> str:
    """"Taubaté | SP" / "Taubaté - SP" / "Taubaté (SP)" → "Taubaté, SP". "Remoto" fica igual."""
    s = re.sub(r"\s+", " ", loc).strip()
    m = re.match(r"^(.*?)\s*(?:[|/,-]|\()\s*([A-Za-z]{2})\)?$", s)
    if m and m.group(2).upper() in _UFS:
        return f"{m.group(1).strip()}, {m.group(2).upper()}"
    return s


def formatar_modelo(modelo: str | None) -> str | None:
    """Remoto / Híbrido / Presencial → "Modelo Remoto"…; vazio → None (linha omitida)."""
    if not modelo or not str(modelo).strip():
        return None
    m = str(modelo).strip()
    return m if _sem_acento(m).startswith("modelo") else f"Modelo {m[0].upper()}{m[1:]}"


def segmento_curto_local(segmento: str) -> str:
    """Fallback sem IA: limpa entidades/pontuação e corta no primeiro separador."""
    s = segmento.replace("&amp;", "&").strip().rstrip(".;")
    if len(s) <= _SEGMENTO_MAX:
        return s
    corte = re.split(r"[,;(/]| - ", s)[0].strip()
    return corte if len(corte) <= _SEGMENTO_MAX else corte[:_SEGMENTO_MAX].rsplit(" ", 1)[0]


def precisa_encurtar(segmento: str) -> bool:
    return len(segmento.replace("&amp;", "&").strip().rstrip(".;")) > _SEGMENTO_MAX
