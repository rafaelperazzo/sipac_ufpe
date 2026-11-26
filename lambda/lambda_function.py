#!/usr/bin/env python3
"""AWS Lambda (requests + BeautifulSoup + SES) para monitorar o SIPAC/UFPE."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
import unicodedata
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup
import requests

PORTAL_URL = "https://sipac.ufpe.br/public/jsp/portal.jsf"
BASE_URL = "https://sipac.ufpe.br"
INTERESSADO_BUSCA = "Departamento de Nutrição"
EMAIL_DESTINOS = ["rafaelperazzo@gmail.com", "elidamara92@gmail.com"]
PALAVRAS_CHAVE = ("convocacao", "concurso", "aposentadoria")
DEFAULT_SSM_PARAM = "/sipac_ufpe/ultimo_processo"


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


def ler_ultimo_processo(ssm_client, param_name: str) -> str | None:
    try:
        resp = ssm_client.get_parameter(Name=param_name)
        return resp["Parameter"]["Value"].strip() or None
    except ssm_client.exceptions.ParameterNotFound:
        return None


def salvar_ultimo_processo(ssm_client, param_name: str, numero: str) -> None:
    ssm_client.put_parameter(
        Name=param_name,
        Value=numero,
        Type="String",
        Overwrite=True,
    )


def enviar_email_ses(
    ses_client,
    remetente: str,
    processo: Processo,
    palavras_encontradas: list[str],
) -> None:
    """Envia a notificação via Amazon SES."""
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

    ses_client.send_email(
        Source=remetente,
        Destination={"ToAddresses": EMAIL_DESTINOS},
        Message={
            "Subject": {"Data": assunto_email, "Charset": "UTF-8"},
            "Body": {"Text": {"Data": corpo, "Charset": "UTF-8"}},
        },
    )


def lambda_handler(event, context):
    import boto3

    remetente = os.environ.get("SES_SENDER", EMAIL_DESTINOS[0])
    param_name = os.environ.get("SSM_PARAM_NAME", DEFAULT_SSM_PARAM)

    ssm_client = boto3.client("ssm")
    ses_client = boto3.client("ses")

    processo = buscar_processo_mais_recente()
    ultimo_visto = ler_ultimo_processo(ssm_client, param_name)

    if ultimo_visto == processo.numero:
        return {
            "status": "sem_novidades",
            "numero": processo.numero,
        }

    palavras = contem_palavra_chave(processo.assunto)
    enviar_email_ses(ses_client, remetente, processo, palavras)
    salvar_ultimo_processo(ssm_client, param_name, processo.numero)

    return {
        "status": "notificado",
        "numero": processo.numero,
        "assunto": processo.assunto,
        "palavras_chave": palavras,
        "destinatarios": EMAIL_DESTINOS,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Teste local da consulta HTTP direta (requests + BeautifulSoup)."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Consulta o SIPAC e exibe o resultado sem chamar AWS (SSM/SES).",
    )
    args = parser.parse_args()

    processo = buscar_processo_mais_recente()
    palavras = contem_palavra_chave(processo.assunto)

    print(f"Mais recente: {processo.numero} | Assunto: {processo.assunto}")
    print(f"Link: {processo.link}")
    if palavras:
        print(f"Palavras-chave encontradas: {', '.join(palavras)}")

    if args.dry_run:
        print(f"[dry-run] SES enviaria para {', '.join(EMAIL_DESTINOS)}.")
        return 0

    resultado = lambda_handler({}, None)
    print(resultado)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
