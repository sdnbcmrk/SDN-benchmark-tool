#!/usr/bin/env python3
"""Gera gráficos comparativos a partir das pastas output-<controlador>-<topologia>/."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from output_utils import (
    BENCHMARK_CONTROLLERS,
    CSV_NAME,
    controller_color,
    controller_from_run_dir,
    controller_key_from_run_dir,
    create_benchmark_run_dir,
    benchmark_status_for_topology,
)
from plot_results import Series, read_average_csv


def _fmt_tick(v: float) -> str:
    try:
        if float(v).is_integer():
            return str(int(v))
    except Exception:
        pass
    return str(v)


def _bar_compare(ax, series_list: List[Tuple[str, Series, str]], attr: str) -> None:
    """Desenha colunas agrupadas por controlador, uma categoria por tamanho de topologia.

    series_list: lista de (label, Series, ctrl_key). Controladores com listas de
    tamanho diferente (ex.: descoberta falhou antes) são truncados no menor comprimento
    em comum, para manter as categorias do eixo X alinhadas entre controladores.
    """
    import numpy as np

    n_points = min(len(s.x) for _, s, _ in series_list)
    x_vals = series_list[0][1].x[:n_points]
    positions = np.arange(n_points)
    n = len(series_list)
    width = 0.8 / max(n, 1)
    for i, (label, s, ctrl_key) in enumerate(series_list):
        data = getattr(s, attr)[:n_points]
        offset = (i - (n - 1) / 2) * width
        ax.bar(
            positions + offset, data, width=width * 0.92,
            label=label, color=controller_color(ctrl_key),
        )
    ax.set_xticks(positions)
    ax.set_xticklabels([_fmt_tick(v) for v in x_vals])


def _line_compare(ax, series_list: List[Tuple[str, Series, str]], attr: str) -> None:
    """Desenha uma linha por controlador, com os tamanhos de topologia no eixo X.

    Mesma lógica de truncamento do `_bar_compare`: controladores com listas de
    tamanho diferente são cortados no menor comprimento em comum.
    """
    n_points = min(len(s.x) for _, s, _ in series_list)
    x_vals = series_list[0][1].x[:n_points]
    for label, s, ctrl_key in series_list:
        data = getattr(s, attr)[:n_points]
        ax.plot(
            x_vals, data, marker="o", linewidth=2,
            label=label, color=controller_color(ctrl_key),
        )
    ax.set_xticks(x_vals)
    ax.set_xticklabels([_fmt_tick(v) for v in x_vals])


def ensure_matplotlib():
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/mplconfig-sdnbm")
    try:
        import matplotlib
        matplotlib.use("Agg")
        return True
    except ImportError:
        if os.geteuid() == 0:
            install_cmd = "sudo pip3 install --break-system-packages matplotlib"
        else:
            install_cmd = "pip3 install --user --break-system-packages matplotlib"
        print(
            f"\n  ERRO: biblioteca 'matplotlib' não instalada.\n"
            f"  Instale com:\n"
            f"    {install_cmd}\n"
            f"  ou:\n"
            f"    sudo pip3 install --break-system-packages -r requirements.txt\n",
            file=sys.stderr,
        )
        return False


def plot_topology_comparison(
    topology: str,
    run_dirs: List[Path],
    outdir: Path,
) -> List[Path]:
    if not ensure_matplotlib():
        raise RuntimeError("matplotlib não instalado")

    import matplotlib.pyplot as plt

    series_list: List[Tuple[str, Series, str]] = []
    for run_dir in run_dirs:
        csv_file = run_dir / CSV_NAME
        if not csv_file.exists():
            continue
        ctrl_key = controller_key_from_run_dir(run_dir)
        label = controller_from_run_dir(run_dir)
        series_list.append((label, read_average_csv(csv_file), ctrl_key))

    if len(series_list) < len(BENCHMARK_CONTROLLERS):
        return []

    min_points = min(len(s.x) for _, s, _ in series_list)
    if min_points < 2:
        print(
            f"  AVISO: dados com apenas {min_points} ponto(s) por controlador em '{topology}'. "
            "Reexecute os testes após atualizar o script_topology (correção do loop de iterações)."
        )

    outdir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    def save(fig, filename: str) -> None:
        path = outdir / filename
        fig.tight_layout()
        fig.savefig(path, dpi=160)
        plt.close(fig)
        written.append(path)

    fig, ax = plt.subplots(figsize=(10, 5))
    _line_compare(ax, series_list, "total")
    ax.set_title(f"Comparativo — tempo total de descoberta ({topology})")
    ax.set_xlabel("Tamanho da topologia (num_nodes)")
    ax.set_ylabel("Tempo (s)")
    ax.grid(True, alpha=0.25)
    ax.legend()
    save(fig, "compare_avg_total.png")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    _bar_compare(ax1, series_list, "tdt")
    _bar_compare(ax2, series_list, "ldt")
    ax1.set_title("TDT (switches)")
    ax2.set_title("LDT (links)")
    for ax in (ax1, ax2):
        ax.set_xlabel("num_nodes")
        ax.set_ylabel("Tempo (s)")
        ax.grid(True, alpha=0.25, axis="y")
        ax.legend()
    fig.suptitle(f"Comparativo TDT/LDT — {topology}", y=1.02)
    save(fig, "compare_tdt_ldt.png")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    _bar_compare(ax1, series_list, "cpu")
    _bar_compare(ax2, series_list, "mem")
    ax1.set_title("CPU (%)")
    ax2.set_title("Memória (%)")
    for ax in (ax1, ax2):
        ax.set_xlabel("num_nodes")
        ax.set_ylabel("Uso (%)")
        ax.grid(True, alpha=0.25, axis="y")
        ax.legend()
    fig.suptitle(f"Comparativo CPU/Mem — {topology}", y=1.02)
    save(fig, "compare_cpu_mem.png")

    fig, axs = plt.subplots(2, 2, figsize=(12, 8))
    metrics = [
        (axs[0, 0], "total", "avg_total (s)"),
        (axs[0, 1], "tdt", "avg_tdt (s)"),
        (axs[1, 0], "cpu", "avg_cpu (%)"),
        (axs[1, 1], "mem", "avg_memory (%)"),
    ]
    for ax, attr, ylabel in metrics:
        _bar_compare(ax, series_list, attr)
        ax.set_xlabel("num_nodes")
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.25, axis="y")
        ax.legend(fontsize=8)
    fig.suptitle(f"Resumo comparativo — {topology}", y=1.02)
    save(fig, "compare_summary.png")

    # New metrics: Response time
    fig, ax = plt.subplots(figsize=(10, 5))
    _bar_compare(ax, series_list, "response_time")
    ax.set_title(f"Comparativo — tempo de resposta da API ({topology})")
    ax.set_xlabel("Tamanho da topologia (num_nodes)")
    ax.set_ylabel("Tempo (s)")
    ax.grid(True, alpha=0.25, axis="y")
    ax.legend()
    save(fig, "compare_response_time.png")

    # New metrics: Link up/down time
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    _bar_compare(ax1, series_list, "link_up")
    _bar_compare(ax2, series_list, "link_down")
    ax1.set_title("Link Up Time (s)")
    ax2.set_title("Link Down Time (s)")
    for ax in (ax1, ax2):
        ax.set_xlabel("num_nodes")
        ax.set_ylabel("Tempo (s)")
        ax.grid(True, alpha=0.25, axis="y")
        ax.legend()
    fig.suptitle(f"Comparativo Link Up/Down — {topology}", y=1.02)
    save(fig, "compare_link_up_down.png")

    # New metrics: Host up/down time
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    _bar_compare(ax1, series_list, "host_up")
    _bar_compare(ax2, series_list, "host_down")
    ax1.set_title("Host Up Time (s)")
    ax2.set_title("Host Down Time (s)")
    for ax in (ax1, ax2):
        ax.set_xlabel("num_nodes")
        ax.set_ylabel("Tempo (s)")
        ax.grid(True, alpha=0.25, axis="y")
        ax.legend()
    fig.suptitle(f"Comparativo Host Up/Down — {topology}", y=1.02)
    save(fig, "compare_host_up_down.png")

    # New metrics: Total LLDP messages
    fig, ax = plt.subplots(figsize=(10, 5))
    _bar_compare(ax, series_list, "lldp_count")
    ax.set_title(f"Comparativo — total de mensagens LLDP ({topology})")
    ax.set_xlabel("Tamanho da topologia (num_nodes)")
    ax.set_ylabel("Quantidade de mensagens")
    ax.grid(True, alpha=0.25, axis="y")
    ax.legend()
    save(fig, "compare_lldp_messages.png")

    return written


def run_benchmark_for_topology(
    topology: str,
    base: Optional[Path] = None,
) -> Tuple[List[Path], Optional[Path], List[Path], List[str]]:
    root = base or Path.cwd()
    run_dirs, found_names, missing = benchmark_status_for_topology(topology, root)
    if missing:
        return [], None, run_dirs, missing

    if not ensure_matplotlib():
        raise RuntimeError("matplotlib não instalado")

    outdir = create_benchmark_run_dir(topology, root)
    written = plot_topology_comparison(topology, run_dirs, outdir)

    manifest = outdir / "benchmark_manifest.txt"
    lines = [
        f"Topologia: {topology}",
        f"Controladores comparados: {', '.join(found_names)}",
        "",
        "Execuções utilizadas:",
    ]
    for run_dir in run_dirs:
        lines.append(f"  - {run_dir.parent.name}/{run_dir.name}")
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    written.append(manifest)

    return written, outdir, run_dirs, missing


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Gerar gráficos comparativos ONOS x ODL x Floodlight por topologia.",
    )
    parser.add_argument(
        "-t", "--topology",
        required=True,
        choices=["mesh", "leaf-spine", "3-tier"],
        help="Topologia a comparar.",
    )
    args = parser.parse_args()

    try:
        written, outdir, run_dirs, missing = run_benchmark_for_topology(args.topology, Path.cwd())
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except PermissionError as exc:
        print(
            f"\nErro de permissão ao criar pasta de saída: {exc}\n"
            "Execute com sudo (mesmo usuário dos testes): sudo python3 plot_benchmark.py -t "
            f"{args.topology}\n"
            "Ou corrija permissões: sudo chown -R $USER output-benchmarking-*",
            file=sys.stderr,
        )
        return 1

    if not written or outdir is None:
        if missing:
            print(
                f"Nenhum comparativo gerado para '{args.topology}'.\n"
                f"Controladores faltando: {', '.join(missing)}.\n"
                "Execute os testes individuais para cada controlador nesta topologia "
                "(opções [1] ONOS, [2] ODL, [3] Floodlight no menu)."
            )
        else:
            print(
                f"Nenhum comparativo gerado para '{args.topology}'. "
                f"Execuções encontradas: {len(run_dirs)}."
            )
        return 1

    print(f"OK: {len(written)} gráfico(s) comparativo(s) em: {outdir}")
    for p in written:
        print(f"  - {p.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
