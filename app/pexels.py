"""Busca de fotos via Pexels API — substitui o pool fixo do Google Drive.

A query de busca (em inglês) vem do GPT (openai_client.gerar_query_foto),
gerada a partir do cargo + contexto da vaga. Os resultados já são URLs
públicas do CDN da Pexels — sem credencial necessária no Chromium do render,
diferente do Drive (que exigia baixar o binário e embutir como data URI).
"""
import logging

import httpx
from tenacity import before_sleep_log, retry, stop_after_attempt, wait_exponential

from . import config

log = logging.getLogger("pexels")

_URL = "https://api.pexels.com/v1/search"
_RETRY = dict(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=1, max=8),
    before_sleep=before_sleep_log(log, logging.WARNING),
    reraise=True,
)


@retry(**_RETRY)
def buscar_fotos(query: str, per_page: int = 20) -> list[dict]:
    """Retorna [{'id', 'url', 'thumb'}, ...] para a query dada (orientação retrato).

    'url' (large2x) é a foto final usada no render; 'thumb' (medium, menor e
    mais rápida de baixar) é usada só pra detecção de rosto (rosto.py);
    'url_hd' (original reduzida a 2600px) é usada quando a capa precisa de mais resolução.
    """
    r = httpx.get(
        _URL,
        headers={"Authorization": config.PEXELS_API_KEY},
        params={"query": query, "per_page": per_page, "orientation": "portrait"},
        timeout=15,
    )
    r.raise_for_status()
    fotos = r.json().get("photos", [])
    return [
        {
            "id": str(f["id"]),
            "url": f["src"]["large2x"],
            "thumb": f["src"]["medium"],
            # versão em alta (lado maior ~2600px) pra capas grandes (Foursales)
            "url_hd": f["src"]["original"] + "?auto=compress&cs=tinysrgb&w=2600",
        }
        for f in fotos
    ]
