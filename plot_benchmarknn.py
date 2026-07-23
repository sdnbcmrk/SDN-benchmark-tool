"""
plot_benchmark.py
=================
Gera os 7 gráficos do benchmark SDN (RFC 8456) a partir dos CSVs de saída
do projeto TCC (https://github.com/ArthurRabuske/tcc).

Estrutura esperada de diretórios (configurável em CONFIGS abaixo):
  output-onos-mesh/   -> CSV onos mesh
  output-odl-mesh/    -> CSV odl mesh
  output-floodlight-mesh/ -> CSV floodlight mesh
  output-onos-star/   ...
  etc.

Cada diretório contém subpastas de execução, dentro das quais existe um
arquivo CSV cujas colunas são:
  num_nodes, avg_tdt, avg_ldt, avg_total, avg_lldp_len, avg_pkt_len,
  avg_lldp_count, avg_pkt_count, avg_cpu, avg_memory, avg_response_time,
  avg_link_up_time, avg_link_down_time, avg_host_up_time, avg_host_down_time

Uso:
  python plot_benchmark.py

  Opcionalmente edite as seções BASE_DIR e CONFIGS no início do script.

Saída:
  graficos/  -> pasta com os 7 PNGs gerados
"""

import os
import glob
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

# ─── CONFIGURAÇÃO ────────────────────────────────────────────────────────────

# Diretório raiz onde ficam as pastas output-*
BASE_DIR = "."

# Timeout do benchmark — nós com avg_total >= TIMEOUT são descartados (limite máximo)
TIMEOUT = 300

# Mapeamento: (controlador, topologia) -> padrão glob para achar os CSVs
# Ajuste os caminhos se sua estrutura for diferente
CONFIGS = {
    ("onos",        "mesh"): "output-onos-mesh/*/*.csv",
    ("odl",         "mesh"): "output-odl-mesh/*/*.csv",
    ("floodlight",  "mesh"): "output-floodlight-mesh/*/*.csv",
    ("onos",        "star"): "output-onos-star/*/*.csv",
    ("odl",         "star"): "output-odl-star/*/*.csv",
    ("floodlight",  "star"): "output-floodlight-star/*/*.csv",
    ("onos",        "linear"): "output-onos-linear/*/*.csv",
    ("odl",         "linear"): "output-odl-linear/*/*.csv",
    ("floodlight",  "linear"): "output-floodlight-linear/*/*.csv",
}

# Cores por controlador
COLORS = {
    "onos":       "#2a78d6",
    "odl":        "#1baf7a",
    "floodlight": "#eda100",
}

# Marcadores por controlador
MARKERS = {
    "onos":       "o",
    "odl":        "s",
    "floodlight": "^",
}

# Pasta de saída dos gráficos
OUTPUT_DIR = "graficos"

# ─── FUNÇÕES AUXILIARES ───────────────────────────────────────────────────────

def load_csv(pattern: str, base: str = BASE_DIR) -> pd.DataFrame | None:
    """Carrega e concatena todos os CSVs que casam com o padrão glob."""
    files = glob.glob(os.path.join(base, pattern))
    if not files:
        return None
    dfs = []
    for f in files:
        try:
            df = pd.read_csv(f)
            dfs.append(df)
        except Exception as e:
            print(f"  [aviso] não consegui ler {f}: {e}")
    if not dfs:
        return None
    combined = pd.concat(dfs, ignore_index=True)
    # Média por num_nodes caso haja múltiplas execuções
    return combined.groupby("num_nodes", as_index=False).mean(numeric_only=True)


def load_all() -> dict:
    """Retorna dicionário {(controlador, topologia): DataFrame}."""
    data = {}
    for key, pattern in CONFIGS.items():
        df = load_csv(pattern)
        if df is not None:
            data[key] = df
            print(f"  ✓ {key[0]:12s} {key[1]:8s}  ({len(df)} linhas)")
        else:
            print(f"  – {key[0]:12s} {key[1]:8s}  (sem dados)")
    return data


def topologias_disponiveis(data: dict) -> list[str]:
    return sorted({k[1] for k in data})


def controladores_disponiveis(data: dict) -> list[str]:
    return sorted({k[0] for k in data})


def save(fig, name: str):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = os.path.join(OUTPUT_DIR, name)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    print(f"  → salvo: {path}")
    plt.close(fig)


def legend_patches(controladores):
    return [mpatches.Patch(color=COLORS[c], label=c.capitalize()) for c in controladores]


# ─── GRÁFICO 1 — Tamanho máximo de topologia suportado ───────────────────────

def grafico_max_topology(data: dict):
    """
    Para cada (controlador, topologia): o maior num_nodes onde avg_total < TIMEOUT.
    Apresentado como gráfico de barras agrupadas por topologia.
    """
    topos = topologias_disponiveis(data)
    ctrls = controladores_disponiveis(data)

    results = {}  # {(ctrl, topo): max_nodes}
    for (ctrl, topo), df in data.items():
        validos = df[df["avg_total"] < TIMEOUT]
        results[(ctrl, topo)] = int(validos["num_nodes"].max()) if not validos.empty else 0

    x = np.arange(len(topos))
    width = 0.25
    fig, ax = plt.subplots(figsize=(9, 5))

    for i, ctrl in enumerate(ctrls):
        vals = [results.get((ctrl, t), 0) for t in topos]
        bars = ax.bar(x + i * width, vals, width, label=ctrl.capitalize(),
                      color=COLORS[ctrl], edgecolor="white", linewidth=0.5)
        for bar, v in zip(bars, vals):
            if v > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.3,
                        str(v), ha="center", va="bottom", fontsize=9)

    ax.set_xticks(x + width)
    ax.set_xticklabels([t.capitalize() for t in topos])
    ax.set_ylabel("Nós")
    ax.set_title("Tamanho máximo de topologia suportado (timeout = 300 s)")
    ax.legend()
    ax.set_ylim(0, ax.get_ylim()[1] * 1.15)
    ax.grid(axis="y", linewidth=0.5, alpha=0.5)
    save(fig, "1_max_topology_size.png")


# ─── GRÁFICO 2 — Average topology discovery time ─────────────────────────────

def grafico_avg_discovery(data: dict):
    """avg_total (TDT + LDT) por num_nodes, uma linha por (controlador, topologia)."""
    topos = topologias_disponiveis(data)
    n_topos = len(topos)
    fig, axes = plt.subplots(1, n_topos, figsize=(6 * n_topos, 5), sharey=False)
    if n_topos == 1:
        axes = [axes]

    for ax, topo in zip(axes, topos):
        for (ctrl, t), df in data.items():
            if t != topo:
                continue
            valid = df[df["avg_total"] < TIMEOUT].copy()
            ax.plot(valid["num_nodes"], valid["avg_total"],
                    marker=MARKERS[ctrl], color=COLORS[ctrl],
                    linewidth=2, markersize=6, label=ctrl.capitalize())
        ax.set_title(f"Topologia {topo.capitalize()}")
        ax.set_xlabel("Número de nós")
        ax.set_ylabel("Tempo (s)")
        ax.legend()
        ax.grid(linewidth=0.4, alpha=0.5)

    fig.suptitle("Average topology discovery time (avg_total)", fontsize=13, y=1.01)
    save(fig, "2_avg_topology_discovery_time.png")


# ─── GRÁFICO 3 — Average response time (northbound API) ──────────────────────

def grafico_avg_response_time(data: dict):
    """avg_response_time por num_nodes, em ms, por topologia."""
    topos = topologias_disponiveis(data)
    n_topos = len(topos)
    fig, axes = plt.subplots(1, n_topos, figsize=(6 * n_topos, 5), sharey=False)
    if n_topos == 1:
        axes = [axes]

    for ax, topo in zip(axes, topos):
        for (ctrl, t), df in data.items():
            if t != topo:
                continue
            valid = df[df["avg_total"] < TIMEOUT].copy()
            # Converte para ms se o valor for muito pequeno (< 1 → provavelmente segundos)
            rt = valid["avg_response_time"]
            if rt.mean() < 1:
                rt = rt * 1000
            ax.plot(valid["num_nodes"], rt,
                    marker=MARKERS[ctrl], color=COLORS[ctrl],
                    linewidth=2, markersize=6, label=ctrl.capitalize())
        ax.set_title(f"Topologia {topo.capitalize()}")
        ax.set_xlabel("Número de nós")
        ax.set_ylabel("Tempo (ms)")
        ax.legend()
        ax.grid(linewidth=0.4, alpha=0.5)

    fig.suptitle("Average response time — northbound API request", fontsize=13, y=1.01)
    save(fig, "3_avg_response_time_nb.png")


# ─── GRÁFICO 4 — Quantidade de mensagens LLDP ────────────────────────────────

def grafico_lldp(data: dict):
    """avg_lldp_count por num_nodes por topologia."""
    topos = topologias_disponiveis(data)
    n_topos = len(topos)
    fig, axes = plt.subplots(1, n_topos, figsize=(6 * n_topos, 5), sharey=False)
    if n_topos == 1:
        axes = [axes]

    for ax, topo in zip(axes, topos):
        for (ctrl, t), df in data.items():
            if t != topo:
                continue
            valid = df[df["avg_total"] < TIMEOUT].copy()
            ax.plot(valid["num_nodes"], valid["avg_lldp_count"],
                    marker=MARKERS[ctrl], color=COLORS[ctrl],
                    linewidth=2, markersize=6, label=ctrl.capitalize())
        ax.set_title(f"Topologia {topo.capitalize()}")
        ax.set_xlabel("Número de nós")
        ax.set_ylabel("Mensagens LLDP")
        ax.legend()
        ax.grid(linewidth=0.4, alpha=0.5)

    fig.suptitle("Quantidade de mensagens LLDP na rede", fontsize=13, y=1.01)
    save(fig, "4_lldp_count.png")


# ─── GRÁFICO 5 — Link up detection time ──────────────────────────────────────

def grafico_link_up(data: dict):
    """avg_link_up_time por num_nodes por topologia.
    Se todos os valores forem 0 para um controlador, mostra aviso no gráfico."""
    topos = topologias_disponiveis(data)
    n_topos = len(topos)
    fig, axes = plt.subplots(1, n_topos, figsize=(6 * n_topos, 5), sharey=False)
    if n_topos == 1:
        axes = [axes]

    for ax, topo in zip(axes, topos):
        plotou = False
        for (ctrl, t), df in data.items():
            if t != topo:
                continue
            valid = df[df["avg_total"] < TIMEOUT].copy()
            col = valid["avg_link_up_time"]
            if col.sum() == 0:
                ax.text(0.5, 0.5, f"{ctrl.capitalize()}: sem dados",
                        transform=ax.transAxes, ha="center", va="center",
                        fontsize=9, color=COLORS[ctrl])
            else:
                ax.plot(valid["num_nodes"], col,
                        marker=MARKERS[ctrl], color=COLORS[ctrl],
                        linewidth=2, markersize=6, label=ctrl.capitalize())
                plotou = True
        ax.set_title(f"Topologia {topo.capitalize()}")
        ax.set_xlabel("Número de nós")
        ax.set_ylabel("Tempo (s)")
        if plotou:
            ax.legend()
        ax.grid(linewidth=0.4, alpha=0.5)

    fig.suptitle("Tempo de detecção de link up", fontsize=13, y=1.01)
    save(fig, "5_link_up_time.png")


# ─── GRÁFICO 6 — Link down detection time ────────────────────────────────────

def grafico_link_down(data: dict):
    topos = topologias_disponiveis(data)
    n_topos = len(topos)
    fig, axes = plt.subplots(1, n_topos, figsize=(6 * n_topos, 5), sharey=False)
    if n_topos == 1:
        axes = [axes]

    for ax, topo in zip(axes, topos):
        plotou = False
        for (ctrl, t), df in data.items():
            if t != topo:
                continue
            valid = df[df["avg_total"] < TIMEOUT].copy()
            col = valid["avg_link_down_time"]
            if col.sum() == 0:
                ax.text(0.5, 0.5, f"{ctrl.capitalize()}: sem dados",
                        transform=ax.transAxes, ha="center", va="center",
                        fontsize=9, color=COLORS[ctrl])
            else:
                ax.plot(valid["num_nodes"], col,
                        marker=MARKERS[ctrl], color=COLORS[ctrl],
                        linewidth=2, markersize=6, label=ctrl.capitalize())
                plotou = True
        ax.set_title(f"Topologia {topo.capitalize()}")
        ax.set_xlabel("Número de nós")
        ax.set_ylabel("Tempo (s)")
        if plotou:
            ax.legend()
        ax.grid(linewidth=0.4, alpha=0.5)

    fig.suptitle("Tempo de detecção de link down", fontsize=13, y=1.01)
    save(fig, "6_link_down_time.png")


# ─── GRÁFICO 7 — Host up/down detection time ─────────────────────────────────

def grafico_host(data: dict):
    """Dois subplots lado a lado: host_up e host_down, por topologia."""
    topos = topologias_disponiveis(data)
    n_topos = len(topos)

    for topo in topos:
        fig, (ax_up, ax_down) = plt.subplots(1, 2, figsize=(12, 5))

        for ax, col_name, titulo in [
            (ax_up,   "avg_host_up_time",   "Host UP"),
            (ax_down, "avg_host_down_time", "Host DOWN"),
        ]:
            plotou = False
            for (ctrl, t), df in data.items():
                if t != topo:
                    continue
                valid = df[df["avg_total"] < TIMEOUT].copy()
                col = valid[col_name]
                if col.sum() == 0:
                    ax.text(0.5, 0.5, f"{ctrl.capitalize()}: sem dados",
                            transform=ax.transAxes, ha="center", va="center",
                            fontsize=9, color=COLORS[ctrl])
                else:
                    ax.plot(valid["num_nodes"], col,
                            marker=MARKERS[ctrl], color=COLORS[ctrl],
                            linewidth=2, markersize=6, label=ctrl.capitalize())
                    plotou = True
            ax.set_title(titulo)
            ax.set_xlabel("Número de nós")
            ax.set_ylabel("Tempo (s)")
            if plotou:
                ax.legend()
            ax.grid(linewidth=0.4, alpha=0.5)

        fig.suptitle(f"Tempo de detecção de host — topologia {topo.capitalize()}",
                     fontsize=13, y=1.01)
        save(fig, f"7_host_up_down_time_{topo}.png")


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    print("\n=== Benchmark SDN — gerador de gráficos ===\n")
    print("Carregando CSVs...")
    data = load_all()

    if not data:
        print("\n[ERRO] Nenhum CSV encontrado.")
        print("Verifique se BASE_DIR e CONFIGS estão corretos.")
        print(f"BASE_DIR atual: {os.path.abspath(BASE_DIR)}")
        return

    print(f"\nGerando gráficos em ./{OUTPUT_DIR}/\n")

    print("[1/7] Tamanho máximo de topologia...")
    grafico_max_topology(data)

    print("[2/7] Average topology discovery time...")
    grafico_avg_discovery(data)

    print("[3/7] Average response time (northbound API)...")
    grafico_avg_response_time(data)

    print("[4/7] Quantidade de mensagens LLDP...")
    grafico_lldp(data)

    print("[5/7] Link up detection time...")
    grafico_link_up(data)

    print("[6/7] Link down detection time...")
    grafico_link_down(data)

    print("[7/7] Host up/down detection time...")
    grafico_host(data)

    print("\n✓ Todos os gráficos gerados!\n")


if __name__ == "__main__":
    main()
