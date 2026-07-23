#!/usr/bin/env python3
"""
plot_benchmark_northbound.py
=============================
Gera gráficos comparativos (ONOS x ODL x Floodlight) da API Northbound,
a partir do `northbound_summary.csv` (e, se disponível, do
`northbound_throughput_detail.csv`) gerados por `parse_northbound_logs.py`.

Colunas esperadas em northbound_summary.csv:
  controller, topology, size, avg_response_time_s, max_throughput_rps, file

Colunas esperadas em northbound_throughput_detail.csv:
  controller, topology, size, concurrent_requests, throughput_rps

Uso via CLI:
  python3 plot_benchmark_northbound.py -t mesh

Uso programático (via run_tests.py):
  from plot_benchmark_northbound import run_benchmark_northbound
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from output_utils import (
    BENCHMARK_CONTROLLERS,
    NORTHBOUND_DETAIL_CSV,
    NORTHBOUND_SUMMARY_CSV,
    controller_color,
    controller_label,
    create_northbound_benchmark_run_dir,
)


def ensure_matplotlib() -> bool:
    from plot_benchmark import ensure_matplotlib as _ensure_matplotlib
    return _ensure_matplotlib()


def _load_csv(csv_path: Path):
    import pandas as pd

    if not csv_path.exists():
        return None
    try:
        df = pd.read_csv(csv_path)
    except Exception as exc:  # noqa: BLE001
        print(f"  [aviso] não consegui ler {csv_path}: {exc}", file=sys.stderr)
        return None
    if df.empty:
        return None
    return df


def load_summary(base: Optional[Path] = None):
    root = base or Path.cwd()
    df = _load_csv(root / NORTHBOUND_SUMMARY_CSV)
    if df is None:
        return None
    df = df.dropna(subset=["avg_response_time_s", "max_throughput_rps"])
    df["size"] = df["size"].astype(int)
    return df


def load_detail(base: Optional[Path] = None):
    root = base or Path.cwd()
    return _load_csv(root / NORTHBOUND_DETAIL_CSV)


def northbound_status_for_topology(
    topology: str,
    base: Optional[Path] = None,
    controllers: Tuple[str, ...] = BENCHMARK_CONTROLLERS,
):
    """
    Retorna (subset_df, controladores_ok, controladores_faltando) para uma
    topologia específica, lendo diretamente o northbound_summary.csv na raiz
    do projeto (não depende de pastas output-<ctrl>-<topo>/).
    """
    df = load_summary(base)
    if df is None:
        return None, [], list(controllers)

    subset = df[df["topology"] == topology]
    if subset.empty:
        return subset, [], list(controllers)

    found = [c for c in controllers if c in set(subset["controller"])]
    missing = [c for c in controllers if c not in found]
    return subset, found, missing


def plot_northbound_comparison(
    topology: str,
    df,
    outdir: Path,
    detail_df=None,
) -> List[Path]:
    if not ensure_matplotlib():
        raise RuntimeError("matplotlib não instalado")

    import numpy as np
    import matplotlib.pyplot as plt

    outdir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    def save(fig, filename: str) -> None:
        path = outdir / filename
        fig.tight_layout()
        fig.savefig(path, dpi=160)
        plt.close(fig)
        written.append(path)

    controllers = [c for c in BENCHMARK_CONTROLLERS if c in set(df["controller"])]
    sizes = sorted(df["size"].unique())

    # ── Gráfico 1 — tempo médio de resposta x tamanho da topologia (linhas) ──
    fig, ax = plt.subplots(figsize=(9, 5))
    for ctrl in controllers:
        sub = df[df["controller"] == ctrl].sort_values("size")
        ax.plot(
            sub["size"], sub["avg_response_time_s"], marker="o", linewidth=2,
            markersize=6, label=controller_label(ctrl), color=controller_color(ctrl),
        )
    ax.set_title(f"Tempo médio de resposta — Northbound API ({topology})")
    ax.set_xlabel("Tamanho da topologia (nº de switches)")
    ax.set_ylabel("Tempo de resposta (s)")
    ax.set_xticks(sizes)
    ax.grid(True, alpha=0.25)
    ax.legend()
    save(fig, "nb_avg_response_time.png")

    # ── Gráfico 2 — throughput máximo x tamanho da topologia (linhas) ────────
    fig, ax = plt.subplots(figsize=(9, 5))
    for ctrl in controllers:
        sub = df[df["controller"] == ctrl].sort_values("size")
        ax.plot(
            sub["size"], sub["max_throughput_rps"], marker="o", linewidth=2,
            markersize=6, label=controller_label(ctrl), color=controller_color(ctrl),
        )
    ax.set_title(f"Throughput máximo — Northbound API ({topology})")
    ax.set_xlabel("Tamanho da topologia (nº de switches)")
    ax.set_ylabel("Throughput (req/s)")
    ax.set_xticks(sizes)
    ax.grid(True, alpha=0.25)
    ax.legend()
    save(fig, "nb_max_throughput.png")

    # ── Gráfico 3 — comparativo em barras: tempo de resposta por tamanho ────
    x = np.arange(len(sizes))
    width = 0.8 / max(len(controllers), 1)
    fig, ax = plt.subplots(figsize=(9, 5))
    for i, ctrl in enumerate(controllers):
        sub = df[df["controller"] == ctrl].set_index("size").reindex(sizes)
        vals = sub["avg_response_time_s"].values
        ax.bar(
            x + (i - (len(controllers) - 1) / 2) * width, vals, width=width * 0.92,
            label=controller_label(ctrl), color=controller_color(ctrl),
        )
    ax.set_xticks(x)
    ax.set_xticklabels([str(s) for s in sizes])
    ax.set_title(f"Comparativo — tempo de resposta por tamanho ({topology})")
    ax.set_xlabel("Tamanho da topologia (nº de switches)")
    ax.set_ylabel("Tempo de resposta (s)")
    ax.grid(True, alpha=0.25, axis="y")
    ax.legend()
    save(fig, "nb_compare_response_time.png")

    # ── Gráfico 4 — comparativo em barras: throughput máximo por tamanho ───
    fig, ax = plt.subplots(figsize=(9, 5))
    for i, ctrl in enumerate(controllers):
        sub = df[df["controller"] == ctrl].set_index("size").reindex(sizes)
        vals = sub["max_throughput_rps"].values
        ax.bar(
            x + (i - (len(controllers) - 1) / 2) * width, vals, width=width * 0.92,
            label=controller_label(ctrl), color=controller_color(ctrl),
        )
    ax.set_xticks(x)
    ax.set_xticklabels([str(s) for s in sizes])
    ax.set_title(f"Comparativo — throughput máximo por tamanho ({topology})")
    ax.set_xlabel("Tamanho da topologia (nº de switches)")
    ax.set_ylabel("Throughput (req/s)")
    ax.grid(True, alpha=0.25, axis="y")
    ax.legend()
    save(fig, "nb_compare_throughput.png")

    # ── Gráfico 5 (opcional) — throughput x nº de requisições concorrentes ──
    # Um gráfico por tamanho de topologia, uma linha por controlador.
    if detail_df is not None and not detail_df.empty:
        detail_sub = detail_df[detail_df["topology"] == topology]
        for size in sizes:
            size_df = detail_sub[detail_sub["size"] == size]
            if size_df.empty:
                continue
            fig, ax = plt.subplots(figsize=(9, 5))
            plotou = False
            for ctrl in controllers:
                csub = size_df[size_df["controller"] == ctrl].sort_values("concurrent_requests")
                if csub.empty:
                    continue
                ax.plot(
                    csub["concurrent_requests"], csub["throughput_rps"], marker="o",
                    linewidth=2, markersize=5, label=controller_label(ctrl),
                    color=controller_color(ctrl),
                )
                plotou = True
            if not plotou:
                plt.close(fig)
                continue
            ax.set_title(f"Throughput x concorrência — {topology}, tamanho {size}")
            ax.set_xlabel("Requisições concorrentes")
            ax.set_ylabel("Throughput (req/s)")
            ax.grid(True, alpha=0.25)
            ax.legend()
            save(fig, f"nb_throughput_concurrency_size{size}.png")

    return written


def run_benchmark_northbound(
    topology: str,
    base: Optional[Path] = None,
) -> Tuple[List[Path], Optional[Path], List[str], List[str]]:
    """
    Gera os gráficos comparativos da API Northbound para uma topologia.
    Retorna (arquivos_gerados, pasta_saida, controladores_ok, controladores_faltando).
    """
    root = base or Path.cwd()
    df, found, missing = northbound_status_for_topology(topology, root)

    if df is None:
        return [], None, found, list(BENCHMARK_CONTROLLERS)
    if df.empty or missing:
        return [], None, found, missing

    if not ensure_matplotlib():
        raise RuntimeError("matplotlib não instalado")

    detail_df = load_detail(root)

    outdir = create_northbound_benchmark_run_dir(topology, root)
    written = plot_northbound_comparison(topology, df, outdir, detail_df)

    manifest = outdir / "benchmark_manifest.txt"
    lines = [
        f"Topologia (Northbound API): {topology}",
        f"Controladores comparados: {', '.join(found)}",
        f"Fonte: {NORTHBOUND_SUMMARY_CSV}",
        "",
        "Tamanhos testados:",
    ]
    for size in sorted(df["size"].unique()):
        lines.append(f"  - {size}")
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(manifest)

    return written, outdir, found, missing


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Gerar gráficos comparativos ONOS x ODL x Floodlight — Northbound API.",
    )
    parser.add_argument(
        "-t", "--topology",
        required=True,
        choices=["mesh", "leaf-spine", "3-tier"],
        help="Topologia a comparar.",
    )
    args = parser.parse_args()

    try:
        written, outdir, found, missing = run_benchmark_northbound(args.topology, Path.cwd())
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except PermissionError as exc:
        print(
            f"\nErro de permissão ao criar pasta de saída: {exc}\n"
            "Execute com sudo (mesmo usuário dos testes): sudo python3 "
            f"plot_benchmark_northbound.py -t {args.topology}\n"
            "Ou corrija permissões: sudo chown -R $USER output-benchmarking-northbound-*",
            file=sys.stderr,
        )
        return 1

    if not written or outdir is None:
        if missing:
            print(
                f"Nenhum comparativo gerado para '{args.topology}'.\n"
                f"Controladores faltando (Northbound API): {', '.join(missing)}.\n"
                "Rode os testes Northbound API para cada controlador nesta topologia "
                "(opção [4] no menu de topologias) e gere o CSV com "
                "parse_northbound_logs.py."
            )
        else:
            print(f"Nenhum comparativo gerado para '{args.topology}'. Sem dados no CSV.")
        return 1

    print(f"OK: {len(written)} gráfico(s) comparativo(s) em: {outdir}")
    for p in written:
        print(f"  - {p.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
