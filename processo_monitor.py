#!/usr/bin/env python3
"""
Monitor de processos judiciais - Datajud API (CNJ)
Advogado: Luis Cláudio Vieira do Amaral, OAB/MA 12.192

Uso:
    python3 processo_monitor.py
    python3 processo_monitor.py --tribunais TJMA TRF1
    python3 processo_monitor.py --saida relatorios/

Agendamento automático a cada 10 dias: ver cron_10dias.sh
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------

API_KEY = "cDZHYzlZa0JadVREZDJCendQbXY6SkJlTzNjLV9TRENyQk1RdnFKZGRQdw=="

HEADERS = {
    "Authorization": f"APIKey {API_KEY}",
    "Content-Type": "application/json",
}

TRIBUNAIS_DISPONIVEIS = {
    "TJMA": "https://api-publica.datajud.cnj.jus.br/api_publica_tjma/_search",
    "TRF1": "https://api-publica.datajud.cnj.jus.br/api_publica_trf1/_search",
}

OAB_NUMERO = "12192"
OAB_ESTADO = "MA"
ADVOGADO_NOME = "Luis Cláudio Vieira do Amaral"

# ---------------------------------------------------------------------------
# Consulta à API
# ---------------------------------------------------------------------------

def _query_oab(oab_numero: str, oab_estado: str, from_: int = 0, size: int = 100) -> dict:
    return {
        "from": from_,
        "size": size,
        "query": {
            "bool": {
                "must": [
                    {
                        "nested": {
                            "path": "advocacia",
                            "query": {
                                "bool": {
                                    "must": [
                                        {"match": {"advocacia.oabAdvogado": oab_numero}},
                                        {"match": {"advocacia.estadoAdvogado": oab_estado}},
                                    ]
                                }
                            },
                        }
                    }
                ]
            }
        },
        "sort": [{"dataAjuizamento": {"order": "desc"}}],
    }


def buscar_todos_processos(url: str, oab_numero: str, oab_estado: str) -> list[dict]:
    """Busca todos os processos paginando até esgotar os resultados."""
    processos = []
    page_size = 100
    from_ = 0

    while True:
        query = _query_oab(oab_numero, oab_estado, from_=from_, size=page_size)
        try:
            resp = requests.post(url, headers=HEADERS, json=query, timeout=30)
            resp.raise_for_status()
        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response else "?"
            msg = e.response.text[:200] if e.response else str(e)
            raise RuntimeError(f"HTTP {status}: {msg}") from e
        except requests.exceptions.ConnectionError as e:
            raise RuntimeError(f"Erro de conexão: {e}") from e
        except requests.exceptions.Timeout:
            raise RuntimeError("Timeout na requisição") from None

        data = resp.json()
        hits = data.get("hits", {}).get("hits", [])
        processos.extend(hits)

        total = data.get("hits", {}).get("total", {})
        total_value = total.get("value", 0) if isinstance(total, dict) else int(total)

        if len(processos) >= total_value or not hits:
            break
        from_ += page_size

    return processos


# ---------------------------------------------------------------------------
# Análise de movimentos
# ---------------------------------------------------------------------------

def _parse_data(data_str: str) -> datetime | None:
    if not data_str:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(data_str[:26], fmt[:len(data_str[:26])]).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    try:
        return datetime.strptime(data_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def ultima_movimentacao(movimentos: list[dict]) -> tuple[datetime | None, str]:
    """Retorna (data_mais_recente, nome_do_movimento)."""
    melhor_dt = None
    melhor_nome = ""

    for mov in movimentos:
        dt = _parse_data(mov.get("dataHora") or mov.get("data", ""))
        if dt and (melhor_dt is None or dt > melhor_dt):
            melhor_dt = dt
            melhor_nome = mov.get("nome", "")

    return melhor_dt, melhor_nome


def dias_parado(dt: datetime | None) -> int | None:
    if dt is None:
        return None
    return (datetime.now(timezone.utc) - dt).days


# ---------------------------------------------------------------------------
# Geração do relatório por processo
# ---------------------------------------------------------------------------

def formatar_numero(numero: str) -> str:
    """Mantém apenas os últimos 20 chars do número CNJ para caber no relatório."""
    return numero[-20:] if len(numero) > 20 else numero


def gerar_linha_relatorio(processo: dict) -> str:
    """Gera linha de relatório com no máximo 100 caracteres."""
    src = processo.get("_source", {})

    numero = formatar_numero(src.get("numeroProcesso", "S/N"))
    classe = (src.get("classe") or {}).get("nome", "Fase desc.")[:22]

    movimentos = src.get("movimentos") or []
    dt_ult, nome_ult = ultima_movimentacao(movimentos)
    dias = dias_parado(dt_ult)

    nome_ult_curto = (nome_ult or "Sem mov.")[:25]

    if dias is None:
        tempo_str = "s/data"
    elif dias == 0:
        tempo_str = "hoje"
    elif dias == 1:
        tempo_str = "1d"
    else:
        tempo_str = f"{dias}d"

    linha = f"{numero} | {classe} | {nome_ult_curto} | {tempo_str}"
    return linha[:100]


def gerar_relatorio_completo(processo: dict) -> dict:
    """Retorna dicionário rico com todos os dados relevantes do processo."""
    src = processo.get("_source", {})
    movimentos = src.get("movimentos") or []
    dt_ult, nome_ult = ultima_movimentacao(movimentos)
    dias = dias_parado(dt_ult)

    assuntos = [a.get("nome", "") for a in (src.get("assunto") or [])]
    orgao = (src.get("orgaoJulgador") or {}).get("nome", "")

    return {
        "numeroProcesso": src.get("numeroProcesso", ""),
        "tribunal": src.get("tribunal", ""),
        "orgaoJulgador": orgao,
        "classe": (src.get("classe") or {}).get("nome", ""),
        "assuntos": assuntos,
        "dataAjuizamento": src.get("dataAjuizamento", "")[:10],
        "ultimaMovimentacao": {
            "data": dt_ult.strftime("%d/%m/%Y") if dt_ult else None,
            "nome": nome_ult,
            "diasParado": dias,
        },
        "resumo100": gerar_linha_relatorio(processo),
    }


# ---------------------------------------------------------------------------
# Saída
# ---------------------------------------------------------------------------

def imprimir_relatorio(resultados: dict) -> None:
    data_str = resultados["dataRelatorio"]
    print(f"\n{'='*70}")
    print(f"RELATÓRIO DE PROCESSOS  —  {data_str}")
    print(f"Advogado: {ADVOGADO_NOME}, OAB/MA {OAB_NUMERO}")
    print(f"{'='*70}")

    total = sum(len(v["processos"]) for v in resultados["tribunais"].values())
    print(f"Total de processos encontrados: {total}\n")

    for tribunal, dados in resultados["tribunais"].items():
        procs = dados["processos"]
        erro = dados.get("erro")

        if erro:
            print(f"  [{tribunal}] ERRO: {erro}")
            continue

        print(f"  [{tribunal}]  {len(procs)} processo(s)")
        print(f"  {'-'*66}")
        for p in procs:
            dias = p["ultimaMovimentacao"]["diasParado"]
            alerta = " !!!" if dias is not None and dias > 60 else ""
            print(f"  {p['resumo100']}{alerta}")
        print()

    # Destaque: processos mais parados
    todos = [
        (t, p)
        for t, d in resultados["tribunais"].items()
        for p in d.get("processos", [])
        if p["ultimaMovimentacao"]["diasParado"] is not None
    ]
    if todos:
        mais_parados = sorted(todos, key=lambda x: x[1]["ultimaMovimentacao"]["diasParado"], reverse=True)[:5]
        print(f"  {'─'*66}")
        print("  TOP 5 mais tempo sem movimentação:")
        for tribunal, p in mais_parados:
            dias = p["ultimaMovimentacao"]["diasParado"]
            num = p["numeroProcesso"][-20:]
            print(f"    {num}  [{tribunal}]  {dias} dia(s) parado")
    print()


def salvar_relatorio(resultados: dict, pasta_saida: Path) -> Path:
    pasta_saida.mkdir(parents=True, exist_ok=True)
    data_tag = datetime.now().strftime("%Y%m%d")
    arquivo = pasta_saida / f"relatorio_{data_tag}.json"
    with open(arquivo, "w", encoding="utf-8") as f:
        json.dump(resultados, f, ensure_ascii=False, indent=2)
    return arquivo


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Monitor de processos Datajud — OAB/MA 12.192"
    )
    p.add_argument(
        "--tribunais",
        nargs="+",
        choices=list(TRIBUNAIS_DISPONIVEIS.keys()),
        default=list(TRIBUNAIS_DISPONIVEIS.keys()),
        metavar="TRIBUNAL",
        help=f"Tribunais a consultar. Padrão: {' '.join(TRIBUNAIS_DISPONIVEIS)}",
    )
    p.add_argument(
        "--saida",
        default="relatorios",
        metavar="DIR",
        help="Pasta para salvar o relatório JSON (padrão: relatorios/)",
    )
    p.add_argument(
        "--sem-arquivo",
        action="store_true",
        help="Exibe o relatório mas não salva arquivo",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()

    resultados: dict = {
        "dataRelatorio": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "advogado": ADVOGADO_NOME,
        "oab": f"{OAB_NUMERO}/MA",
        "tribunais": {},
    }

    for nome in args.tribunais:
        url = TRIBUNAIS_DISPONIVEIS[nome]
        print(f"Consultando {nome}...", end=" ", flush=True)
        try:
            hits = buscar_todos_processos(url, OAB_NUMERO, OAB_ESTADO)
            processos = [gerar_relatorio_completo(h) for h in hits]
            resultados["tribunais"][nome] = {"processos": processos}
            print(f"{len(processos)} processo(s) encontrado(s).")
        except RuntimeError as e:
            resultados["tribunais"][nome] = {"processos": [], "erro": str(e)}
            print(f"ERRO — {e}")

    imprimir_relatorio(resultados)

    if not args.sem_arquivo:
        arquivo = salvar_relatorio(resultados, Path(args.saida))
        print(f"Relatório salvo em: {arquivo}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
