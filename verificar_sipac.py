#!/usr/bin/env python3
"""Monitora o processo mais recente do Departamento de Nutrição no SIPAC/UFPE."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
import unicodedata
from urllib.parse import urljoin

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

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


def buscar_processo_mais_recente(timeout_ms: int = 30000) -> Processo:
    """Acessa o SIPAC/UFPE, consulta pelo interessado e retorna a primeira linha."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="pt-BR")
        page = context.new_page()
        page.set_default_timeout(timeout_ms)

        try:
            page.goto(PORTAL_URL, wait_until="networkidle")

            checkbox = page.locator("#interessado_p")
            if not checkbox.is_visible():
                page.locator("#l-processos").click()
                checkbox.wait_for(state="visible")

            if not checkbox.is_checked():
                checkbox.check()

            page.locator('#processoForm input[name="INTERESSADO"]').fill(INTERESSADO_BUSCA)
            page.locator(
                'form#processoForm input[type="submit"][value="Consultar Processo"]'
            ).click()

            primeira_linha = page.locator("table.listagem tbody tr").first
            primeira_linha.wait_for(state="visible")

            celulas = primeira_linha.locator("td")
            numero = celulas.nth(0).inner_text().strip()
            assunto = celulas.nth(1).inner_text().strip()
            interessado = celulas.nth(2).inner_text().strip()
            origem = celulas.nth(3).inner_text().strip()

            href = celulas.nth(4).locator("a").get_attribute("href") or ""
            link = urljoin(BASE_URL, href) if href else PORTAL_URL

            return Processo(
                numero=numero,
                assunto=assunto,
                interessado=interessado,
                origem=origem,
                link=link,
            )
        finally:
            browser.close()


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
    except PlaywrightTimeoutError as exc:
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
