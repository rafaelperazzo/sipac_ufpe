#!/usr/bin/env python3
"""Monitora o processo mais recente do Departamento de Nutrição no SIPAC/UFPE."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
import unicodedata
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup
import requests

PORTAL_URL = "https://sipac.ufpe.br/public/jsp/portal.jsf"
BASE_URL = "https://sipac.ufpe.br"
INTERESSADO_BUSCA = "Departamento de Nutrição"
EMAIL_DESTINOS = ("rafaelperazzo@gmail.com", "elidamara92@gmail.com")
PALAVRAS_CHAVE = ("convocacao", "concurso", "aposentadoria")
STATE_FILE = Path(__file__).resolve().parent / "ultimo_processo.txt"


@dataclass
class Processo:
    numero: str
    assunto: str
    interessado: str
    origem: str
    link: str


def normalizar_texto(texto: str) -> str:
    """Remove acentos e converte para minúsculas para comparação robusta."""
    sem_acentos = (
        unicodedata.normalize("NFKD", texto)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return sem_acentos.lower()


def contem_palavra_chave(assunto: str) -> list[str]:
    """Retorna as palavras-chave encontradas no assunto do processo."""
    assunto_norm = normalizar_texto(assunto)
    return [kw for kw in PALAVRAS_CHAVE if kw in assunto_norm]


def buscar_processo_mais_recente(timeout_s: int = 30) -> Processo:
    """Consulta o SIPAC/UFPE via HTTP direto (JSF POST) e retorna a primeira linha."""
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0"})

    resp_get = session.get(PORTAL_URL, timeout=timeout_s)
    resp_get.raise_for_status()

    encoding = resp_get.encoding or "iso-8859-1"
    soup = BeautifulSoup(resp_get.text, "html.parser")
    form = soup.find("form", id="processoForm")
    if form is None:
        raise RuntimeError("Formulário #processoForm não encontrado no portal.")

    data: dict[str, str] = {}
    for inp in form.find_all("input"):
        name = inp.get("name")
        if not name:
            continue
        itype = (inp.get("type") or "").lower()
        if itype == "checkbox":
            if name == "tipo_consulta_interessado":
                data[name] = inp.get("value") or "200"
        elif itype == "submit":
            if inp.get("value") == "Consultar Processo":
                data[name] = "Consultar Processo"
        else:
            data[name] = inp.get("value") or ""

    select = form.find("select")
    if select and select.get("name"):
        first_opt = select.find("option")
        data[select["name"]] = (first_opt.get("value") if first_opt else None) or "0"

    data["INTERESSADO"] = INTERESSADO_BUSCA

    action_url = urljoin(PORTAL_URL, form.get("action") or "")
    payload = urlencode(data, encoding=encoding)
    resp_post = session.post(
        action_url,
        data=payload,
        headers={"Content-Type": f"application/x-www-form-urlencoded; charset={encoding}"},
        timeout=timeout_s,
    )
    resp_post.raise_for_status()

    soup_res = BeautifulSoup(resp_post.text, "html.parser")
    tabela = soup_res.find("table", class_="listagem")
    if tabela is None:
        raise RuntimeError("Tabela de resultados (table.listagem) não encontrada.")

    primeira_linha = tabela.select_one("tbody tr")
    if primeira_linha is None:
        raise RuntimeError("Nenhuma linha encontrada na tabela de resultados.")

    celulas = primeira_linha.find_all("td")
    if len(celulas) < 5:
        raise RuntimeError("Estrutura inesperada nas colunas da tabela de resultados.")

    numero = celulas[0].get_text(strip=True)
    assunto = celulas[1].get_text(strip=True)
    interessado = celulas[2].get_text(strip=True)
    origem = celulas[3].get_text(strip=True)

    link_tag = celulas[4].find("a")
    href = link_tag.get("href", "") if link_tag else ""
    link = urljoin(BASE_URL, href) if href else PORTAL_URL

    return Processo(
        numero=numero,
        assunto=assunto,
        interessado=interessado,
        origem=origem,
        link=link,
    )


def enviar_email(processo: Processo, palavras_encontradas: list[str]) -> None:
    """Envia o alerta usando o comando `mail` do Linux."""
    if palavras_encontradas:
        assunto_email = (
            f"[SIPAC UFPE] Novo processo ({', '.join(palavras_encontradas)}): "
            f"{processo.numero}"
        )
        destaque = f"Palavras-chave detectadas: {', '.join(palavras_encontradas)}\n"
    else:
        assunto_email = f"[SIPAC UFPE] Novo processo: {processo.numero}"
        destaque = ""

    corpo = (
        f"Foi encontrado um novo processo no SIPAC/UFPE para '{INTERESSADO_BUSCA}'.\n"
        f"{destaque}\n"
        f"Número: {processo.numero}\n"
        f"Assunto: {processo.assunto}\n"
        f"Interessado: {processo.interessado}\n"
        f"Origem: {processo.origem}\n"
        f"Detalhes: {processo.link}\n"
    )
    subprocess.run(
        ["mail", "-s", assunto_email, *EMAIL_DESTINOS],
        input=corpo,
        text=True,
        check=True,
    )


def ler_ultimo_processo() -> str | None:
    if STATE_FILE.exists():
        return STATE_FILE.read_text(encoding="utf-8").strip() or None
    return None


def salvar_ultimo_processo(numero: str) -> None:
    STATE_FILE.write_text(f"{numero}\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verifica o processo mais recente no SIPAC/UFPE."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa a consulta e exibe o resultado sem enviar e-mail nem gravar estado.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ignora o controle de processo já verificado (ultimo_processo.txt).",
    )
    args = parser.parse_args()

    try:
        processo = buscar_processo_mais_recente()
    except requests.Timeout as exc:
        print(f"Erro de timeout ao consultar o SIPAC: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Erro ao consultar o SIPAC: {exc}", file=sys.stderr)
        return 1

    print(f"Mais recente: {processo.numero} | Assunto: {processo.assunto}")

    ultimo_visto = ler_ultimo_processo()
    if not args.force and ultimo_visto == processo.numero:
        print("Processo já verificado anteriormente. Nenhuma ação necessária.")
        return 0

    palavras = contem_palavra_chave(processo.assunto)
    if palavras:
        print(f"Palavras-chave encontradas: {', '.join(palavras)}")

    destinatarios = ", ".join(EMAIL_DESTINOS)
    if args.dry_run:
        print(f"[dry-run] E-mail seria enviado para {destinatarios}.")
    else:
        enviar_email(processo, palavras)
        print(f"E-mail enviado para {destinatarios}.")
        salvar_ultimo_processo(processo.numero)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
