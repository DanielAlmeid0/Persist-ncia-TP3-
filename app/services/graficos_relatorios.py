import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from app.analises import Analise, SemDadosError
from app.database import db
from app.routers.consultas import CAMPOS_INDICADOR

PASTA_SAIDA = Path("relatorios")


def anos_disponiveis_no_recorte(
    indicador: str | None = None,
    localizacao: str | None = None,
    dependencia: str | None = None,
) -> list[int]:
    filtros: list[dict] = []
    if indicador and indicador in CAMPOS_INDICADOR:
        campo = CAMPOS_INDICADOR[indicador]
        filtros.append({campo: {"$exists": True, "$ne": None}})
    if localizacao and localizacao != "Total":
        filtros.append({"localizacao": localizacao})
    if dependencia and dependencia != "Total":
        filtros.append({"dependencia_administrativa": dependencia})

    query = {"$and": filtros} if filtros else {}
    anos = db["taxas_tdi"].distinct("ano_referencia", query)
    return sorted(int(a) for a in anos if a is not None)


def extrair_series_grafico(analise: Analise) -> tuple[list[str], list[float], str]:
    labels: list[str] = []
    valores: list[float] = []

    if analise.id == "regioes":
        for linha in analise.tabela:
            labels.append(str(linha.get("regiao", "")))
            valores.append(float(linha.get("media", 0.0)))
        return labels, valores, "Taxa média TDI (%)"

    if analise.id == "ufs":
        for linha in analise.tabela:
            rotulo = linha.get("uf") or str(linha.get("codigo", ""))
            labels.append(str(rotulo))
            valores.append(float(linha.get("media", 0.0)))
        return labels, valores, "Taxa média TDI (%)"

    if analise.id in ("urbana-rural", "publica-privada"):
        for linha in analise.tabela:
            if linha.get("media") is not None:
                labels.append(str(linha.get("categoria", "")))
                valores.append(float(linha["media"]))
        return labels, valores, "Taxa média TDI (%)"

    if analise.id == "series":
        for linha in analise.tabela:
            labels.append(str(linha.get("serie", "")))
            valores.append(float(linha.get("media", 0.0)))
        return labels, valores, "Taxa média TDI (%)"

    if analise.id == "maiores-menores":
        for linha in analise.tabela:
            nome = linha.get("nome") or str(linha.get("codigo_ibge", ""))
            uf = linha.get("uf_sigla") or ""
            grupo = linha.get("grupo", "")
            rotulo = f"{nome}/{uf} ({grupo})" if uf else f"{nome} ({grupo})"
            labels.append(rotulo)
            valores.append(float(linha.get("valor", 0.0)))
        return labels, valores, "Taxa TDI (%)"

    raise SemDadosError(f"Tipo de análise '{analise.id}' não suportado para gráfico.")


def gerar_grafico_png(
    analise: Analise,
    tipo: str = "comparacao",
    salvar_em_pasta: bool = False,
) -> bytes:
    if tipo == "tendencia":
        filtro = analise.filtro or {}
        anos = anos_disponiveis_no_recorte(
            indicador=filtro.get("indicador"),
            localizacao=filtro.get("localizacao"),
            dependencia=filtro.get("dependencia_administrativa"),
        )
        if len(anos) <= 1:
            raise ValueError(
                "Gráfico de tendência não gerado: há apenas um ano disponível para esse recorte."
            )

    labels, valores, eixo_y = extrair_series_grafico(analise)
    if not labels or not valores:
        raise SemDadosError("Não há valores numéricos suficientes para gerar o gráfico.")

    usar_horizontal = len(labels) > 7 or analise.id == "maiores-menores"
    fig, ax = plt.subplots(figsize=(10, 5.5))

    if usar_horizontal:
        y_pos = list(range(len(labels)))
        ax.barh(y_pos, valores, color="#2b6cb0")
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=9)
        ax.invert_yaxis()
        ax.set_xlabel(eixo_y, fontsize=10)
        ax.set_ylabel("Categorias", fontsize=10)
        ax.xaxis.set_major_formatter(PercentFormatter(decimals=1))
        for idx, val in enumerate(valores):
            ax.text(val, idx, f" {val:.2f}%", va="center", fontsize=8)
    else:
        x_pos = list(range(len(labels)))
        ax.bar(x_pos, valores, color="#2b6cb0")
        ax.set_xticks(x_pos)
        rotacao = 35 if len(labels) > 4 else 0
        ax.set_xticklabels(labels, rotation=rotacao, ha="right" if rotacao else "center", fontsize=9)
        ax.set_ylabel(eixo_y, fontsize=10)
        ax.set_xlabel("Categorias", fontsize=10)
        ax.yaxis.set_major_formatter(PercentFormatter(decimals=1))
        for idx, val in enumerate(valores):
            ax.text(idx, val, f"{val:.2f}%", ha="center", va="bottom", fontsize=8)

    ano = (analise.filtro or {}).get("ano_referencia")
    sufixo_ano = f" ({ano})" if ano else ""
    ax.set_title(f"{analise.pergunta}{sufixo_ano}", fontsize=11, fontweight="bold", pad=12)
    ax.grid(axis="x" if usar_horizontal else "y", linestyle="--", alpha=0.4)

    fig.tight_layout()

    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=150)
    plt.close(fig)
    buffer.seek(0)
    conteudo = buffer.getvalue()

    if salvar_em_pasta:
        pasta = PASTA_SAIDA / "graficos"
        pasta.mkdir(parents=True, exist_ok=True)
        nome_arquivo = f"{analise.id}_{ano or 'geral'}.png"
        (pasta / nome_arquivo).write_bytes(conteudo)

    return conteudo


def gerar_relatorio_texto(analise: Analise, salvar_em_pasta: bool = False) -> str:
    linhas = [
        f"# Relatório de Análise: {analise.id}",
        "",
        f"**Pergunta:** {analise.pergunta}",
        f"**Filtro:** {analise.filtro}",
        "",
        "## Conclusão",
        analise.conclusao,
        "",
        "## Destaques",
    ]

    if analise.destaques:
        for chave, valor in analise.destaques.items():
            linhas.append(f"- **{chave}:** {valor}")
    else:
        linhas.append("- Nenhum destaque adicional.")

    linhas.extend(["", "## Observações"])
    for obs in analise.observacoes:
        linhas.append(f"- {obs}")

    linhas.extend(["", "## Dados da Tabela"])
    for item in analise.tabela:
        linhas.append(f"- {item}")

    texto = "\n".join(linhas) + "\n"

    if salvar_em_pasta:
        PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
        ano = (analise.filtro or {}).get("ano_referencia")
        arquivo = PASTA_SAIDA / f"relatorio_{analise.id}_{ano or 'geral'}.md"
        arquivo.write_text(texto, encoding="utf-8")

    return texto