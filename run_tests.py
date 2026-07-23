#!/usr/bin/env python3
"""
run_tests.py — Interface interativa para benchmark SDN
Coloque este arquivo dentro da pasta tcc/ e execute com: sudo python3 run_tests.py
"""

import subprocess
import os
import sys
import time
from pathlib import Path

from output_utils import (
    BENCHMARK_CONTROLLERS,
    CSV_NAME,
    benchmark_status_for_topology,
    controller_from_run_dir,
    controller_label,
    discover_test_base_dirs,
    get_latest_run_with_csv,
    label_from_dir,
    list_runs_with_csv,
    parse_test_dir_name,
)
from plot_benchmark import ensure_matplotlib, run_benchmark_for_topology
from plot_benchmark_northbound import (
    run_benchmark_northbound,
    northbound_status_for_topology,
)

# ─────────────────────────────────────────────
#  CONFIGURAÇÕES POR CONTROLADOR
# ─────────────────────────────────────────────
CONTROLADORES = {
    "onos": {
        "label":     "ONOS",
        "ip":        "192.168.0.112",
        "name":      "onos",
        "rest_port": "8181",
        "of_port":   "6653",
        "cor":       "\033[1;36m",   # ciano
    },
    "odl": {
        "label":     "OpenDaylight",
        "ip":        "192.168.0.112",
        "name":      "odl",
        "rest_port": "8181",
        "of_port":   "6633",
        "cor":       "\033[1;33m",   # amarelo
    },
    "floodlight": {
        "label":     "Floodlight",
        "ip":        "192.168.0.112",
        "name":      "floodlight",
        "rest_port": "8080",
        "of_port":   "6653",
        "cor":       "\033[1;32m",   # verde
    },
}

DEFAULT_IFACE = "enp0s3"

# Cores ANSI
R   = "\033[1;31m"
G   = "\033[1;32m"
Y   = "\033[1;33m"
C   = "\033[1;36m"
M   = "\033[1;35m"
W   = "\033[1;37m"
DIM = "\033[2m"
RST = "\033[0m"

# Controlador ativo (definido no menu inicial)
sdn_ativo = None

# ─────────────────────────────────────────────
#  UTILITÁRIOS
# ─────────────────────────────────────────────
def clear():
    os.system("clear")

def banner():
    cfg = CONTROLADORES[sdn_ativo] if sdn_ativo else None
    cor = cfg["cor"] if cfg else C
    label = f"Controlador: {cfg['label']}  |  IP: {cfg['ip']}" if cfg else "Selecione um controlador"
    print(f"""
{cor}╔══════════════════════════════════════════════════════╗
║        SDN BENCHMARK                                 ║
║        {label:<46}{cor}║
╚══════════════════════════════════════════════════════╝{RST}
""")

def titulo(texto):
    print(f"\n{Y}{'─'*54}")
    print(f"  {texto}")
    print(f"{'─'*54}{RST}\n")

def entrada(prompt, default, descricao=None):
    """Pede um valor ao usuário. `descricao` é um resumo curto exibido
    logo abaixo do prompt, explicando o que a flag faz."""
    if descricao:
        print(f"  {DIM}{descricao}{RST}")
    val = input(f"  {W}{prompt}{RST} {DIM}[{default}]{RST}: ").strip()
    return val if val else default

def entrada_bool(prompt, default=False, descricao=None):
    """Pede uma resposta s/n ao usuário para flags booleanas (ex.: -k)."""
    if descricao:
        print(f"  {DIM}{descricao}{RST}")
    default_str = "s" if default else "n"
    r = input(f"  {W}{prompt}{RST} {DIM}[{default_str}]{RST}: ").strip().lower()
    if not r:
        return default
    return r in ("s", "sim", "y", "yes")

def confirmar(msg):
    r = input(f"\n  {Y}⚡ {msg} (s/n): {RST}").strip().lower()
    return r in ("s", "sim", "y", "yes", "")

# ─────────────────────────────────────────────
#  RODAR COMANDO
# ─────────────────────────────────────────────
def rodar(cmd, descricao, env=None):
    print(f"\n{G}▶ Executando: {descricao}{RST}")
    print(f"{DIM}  {' '.join(cmd)}{RST}\n")
    try:
        proc = subprocess.run(cmd, check=False, env=env)
        if proc.returncode == 0:
            print(f"\n{G}✔ Concluído com sucesso!{RST}")
        else:
            print(f"\n{R}✘ Processo encerrado (código {proc.returncode}){RST}")
        return proc.returncode == 0
    except KeyboardInterrupt:
        print(f"\n{Y}⚠ Interrompido pelo usuário.{RST}")
        return False
    except FileNotFoundError:
        print(f"\n{R}✘ Erro: script não encontrado. Execute dentro da pasta tcc/{RST}")
        return False

def base_flags(ip, name, rest, of_port, iface, q, c, s, tr, d, maxsize, cl, no_links):
    """
    Monta a lista de flags comuns enviadas ao script_topology.py.
    Resumo de cada flag (ver argument_parser.py -> 'topology-script'):

      -ip   endereço IP do controlador SDN
      -n    nome do controlador (usado para nomear as saídas)
      -r    porta da API REST do controlador
      -p    porta OpenFlow do controlador
      -if   interface de rede usada para escutar o tráfego
      -q    intervalo (s) entre cada consulta de tamanho da topologia
      -c    nº de falhas consecutivas de topologia antes de parar
      -cl   nº de falhas consecutivas de descoberta de link antes de parar
      -s    tamanho inicial da topologia
      -tr   nº de tentativas por tamanho de topologia
      -d    incremento de tamanho a cada rodada
      -max  tamanho máximo de topologia a ser testado
      -k / --no_links  desabilita a contagem do tempo de descoberta de links
    """
    flags = [
        "-ip",  ip,
        "-n",   name,
        "-r",   rest,
        "-p",   of_port,
        "-if",  iface,
        "-q",   str(q),
        "-c",   str(c),
        "-s",   str(s),
        "-tr",  str(tr),
        "-d",   str(d),
        "-max", str(maxsize),
        "-cl",  str(cl),
    ]
    if no_links:
        flags.append("--no_links")
    return flags

# ─────────────────────────────────────────────
#  PARÂMETROS COMUNS
# ─────────────────────────────────────────────
def pedir_params_comuns():
    cfg = CONTROLADORES[sdn_ativo]
    titulo("Parâmetros do Teste")
    ip      = entrada("IP do controlador     ", cfg["ip"],
                       "-ip: endereço IP do controlador SDN")
    name    = entrada("Nome do controlador   ", cfg["name"],
                       "-n: nome do controlador (usado para nomear as saídas)")
    rest    = entrada("Porta REST            ", cfg["rest_port"],
                       "-r: porta da API REST do controlador")
    of_port = entrada("Porta OpenFlow        ", cfg["of_port"],
                       "-p: porta OpenFlow do controlador")
    iface   = entrada("Interface de rede     ", DEFAULT_IFACE,
                       "-if: interface de rede usada para escutar o tráfego")
    q       = entrada("Intervalo de consulta (-q) ", "3",
                       "-q: intervalo em segundos entre cada consulta de tamanho da topologia")
    c       = entrada("Falhas consecutivas   (-c) ", "50",
                       "-c: nº de falhas consecutivas (topologia) antes de parar de testar")
    cl      = entrada("Falhas de link consec.(-cl)", "50",
                       "-cl: nº de falhas consecutivas de descoberta de LINK antes de parar")
    tr      = entrada("Tentativas por tamanho(-tr)", "3",
                       "-tr: nº de tentativas (trials) para cada tamanho de topologia")
    d       = entrada("Incremento de tamanho (-d) ", "5",
                       "-d: incremento de tamanho da topologia a cada rodada")
    s       = entrada("Tamanho inicial       (-s) ", "5",
                       "-s: tamanho inicial da topologia (valor de i)")
    maxsize = entrada("Tamanho máximo        (-max)", "20",
                       "-max: tamanho máximo de topologia a ser testado")
    no_links = entrada_bool("Desabilitar contagem de descob. de links (-k)", False,
                             "-k/--no_links: se 'sim', desabilita a contagem do tempo de descoberta de links")
    return ip, name, rest, of_port, iface, int(q), int(c), int(s), int(tr), int(d), int(maxsize), int(cl), no_links

# ─────────────────────────────────────────────
#  TOPOLOGIAS
# ─────────────────────────────────────────────
def teste_mesh():
    clear(); banner()
    titulo("🔷  Topologia MESH")
    print(f"  {DIM}Todos os switches conectados entre si.{RST}\n")

    ip, name, rest, of_port, iface, q, c, s, tr, d, maxsize, cl, no_links = pedir_params_comuns()
    num_sw = entrada("Número de switches (--num-switches)", "10",
                      "--num-switches: quantidade de switches na topologia mesh")

    cmd = ["sudo", "python3", "script_topology.py",
           "-t", "mesh", "--num-switches", num_sw,
           ] + base_flags(ip, name, rest, of_port, iface, q, c, s, tr, d, maxsize, cl, no_links)

    if confirmar("Iniciar teste MESH?"):
        rodar(cmd, "Benchmark MESH")

def teste_leaf_spine():
    clear(); banner()
    titulo("🔶  Topologia LEAF-SPINE")
    print(f"  {DIM}Switches leaf conectados a spines centrais.{RST}\n")

    ip, name, rest, of_port, iface, q, c, s, tr, d, maxsize, cl, no_links = pedir_params_comuns()
    leafs  = entrada("Número de leafs  (--num-leafs) ", "4",
                      "--num-leafs: quantidade de switches leaf")
    spines = entrada("Número de spines (--num-spines)", "2",
                      "--num-spines: quantidade de switches spine")

    cmd = ["sudo", "python3", "script_topology.py",
           "-t", "leaf-spine", "--num-leafs", leafs, "--num-spines", spines,
           ] + base_flags(ip, name, rest, of_port, iface, q, c, s, tr, d, maxsize, cl, no_links)

    if confirmar("Iniciar teste LEAF-SPINE?"):
        rodar(cmd, "Benchmark LEAF-SPINE")

def teste_3tier():
    clear(); banner()
    titulo("🔺  Topologia 3-TIER")
    print(f"  {DIM}Camadas: core → aggregation → access.{RST}\n")

    ip, name, rest, of_port, iface, q, c, s, tr, d, maxsize, cl, no_links = pedir_params_comuns()
    cores  = entrada("Número de cores  (--num-cores) ", "2",
                      "--num-cores: quantidade de switches core")
    aggs   = entrada("Número de aggs   (--num-aggs)  ", "4",
                      "--num-aggs: quantidade de switches de agregação")
    access = entrada("Número de access (--num-access)", "8",
                      "--num-access: quantidade de switches de acesso")

    cmd = ["sudo", "python3", "script_topology.py",
           "-t", "3-tier", "--num-cores", cores, "--num-aggs", aggs, "--num-access", access,
           ] + base_flags(ip, name, rest, of_port, iface, q, c, s, tr, d, maxsize, cl, no_links)

    if confirmar("Iniciar teste 3-TIER?"):
        rodar(cmd, "Benchmark 3-TIER")

# ─────────────────────────────────────────────
#  NORTHBOUND API (mesh)
# ─────────────────────────────────────────────
NORTHBOUND_LOG_DIR = "northbound_logs"

def teste_northbound_mesh():
    clear(); banner()
    titulo("📡  Northbound API — Mesh")
    print(f"  {DIM}Testa a API northbound (REST) do controlador numa topologia mesh.")
    print(f"  Os demais parâmetros seguem os valores padrão do passo a passo")
    print(f"  (mesmo IP/porta do controlador selecionado, -rt, -tp, -mr 100, -d 10, -i 10).")
    print(f"  -q (query_interval): intervalo em segundos entre consultas de tamanho")
    print(f"  de topologia — fixo em 5s, igual ao passo a passo.{RST}\n")

    cfg = CONTROLADORES[sdn_ativo]

    s  = entrada("Número de switches      (-s) ", "5",
                 "-s: tamanho da topologia mesh (quantidade de switches)")

    os.makedirs(NORTHBOUND_LOG_DIR, exist_ok=True)
    log_path = f"{NORTHBOUND_LOG_DIR}/{cfg['name']}_mesh_{s}.txt"

    cmd_parts = [
        "sudo", "python3", "northbound_api.py",
        "-ip", cfg["ip"],
        "-n",  cfg["name"],
        "-p",  cfg["of_port"],
        "-r",  cfg["rest_port"],
        "-t",  "mesh",
        "-s",  str(s),
        "-q",  "1",   
        "-nt", "30",
        "-rt", "-tp",
        "-mr", "100",
        "-d",  "10",
        "-i",  "10",
    ]
    cmd_str = " ".join(cmd_parts) + f" 2>&1 | tee {log_path}"

    print(f"\n{DIM}  {cmd_str}{RST}\n")

    if confirmar("Iniciar teste Northbound API (mesh)?"):
        print(f"\n{G}▶ Executando: Northbound API — Mesh{RST}\n")
        try:
            proc = subprocess.run(cmd_str, shell=True, check=False)
            if proc.returncode == 0:
                print(f"\n{G}✔ Concluído com sucesso! Log salvo em {log_path}{RST}")
            else:
                print(f"\n{R}✘ Processo encerrado (código {proc.returncode}){RST}")
        except KeyboardInterrupt:
            print(f"\n{Y}⚠ Interrompido pelo usuário.{RST}")
        print(f"\n{Y}  Lembrete: rode 'sudo mn -c' antes do próximo teste.{RST}")

# ─────────────────────────────────────────────
#  MENU DE TOPOLOGIAS
# ─────────────────────────────────────────────
def menu_topologias():
    opcoes = {
        "1": ("🔷  Mesh",                    teste_mesh),
        "2": ("🔶  Leaf-Spine",              teste_leaf_spine),
        "3": ("🔺  3-Tier",                  teste_3tier),
        "4": ("📡  Northbound API (mesh)",   teste_northbound_mesh),
        "0": ("↩  Voltar",                   None),
    }

    while True:
        clear()
        banner()
        print(f"  {W}Selecione a topologia:{RST}\n")
        for key, (label, _) in opcoes.items():
            cor = R if key == "0" else W
            print(f"  {cor}[{key}]{RST}  {label}")
        print()

        escolha = input(f"  {Y}▶ Opção: {RST}").strip()

        if escolha == "0":
            return

        if escolha in opcoes:
            _, fn = opcoes[escolha]
            fn()
            input(f"\n  {DIM}Enter para voltar ao menu de topologias...{RST}")
        else:
            print(f"\n  {R}Opção inválida.{RST}")
            time.sleep(1)

# ─────────────────────────────────────────────
#  BENCHMARK COMPARATIVO POR TOPOLOGIA
# ─────────────────────────────────────────────
TOPOLOGIAS_BENCH = {
    "1": ("Mesh", "mesh"),
    "2": ("Leaf-Spine", "leaf-spine"),
    "3": ("3-Tier", "3-tier"),
}


def listar_execucoes_topologia(topology: str):
    base = Path.cwd()
    run_dirs, found_names, missing = benchmark_status_for_topology(topology, base)

    print(f"\n  {W}Status dos controladores ({topology}):{RST}\n")
    for ctrl in BENCHMARK_CONTROLLERS:
        label = controller_label(ctrl)
        if ctrl in found_names:
            run_dir = run_dirs[found_names.index(ctrl)]
            print(f"  ✔  {label:<12}  {run_dir.parent.name}/{run_dir.name}")
        else:
            print(f"  ✗  {label:<12}  {Y}sem dados — rode o teste [{BENCHMARK_CONTROLLERS.index(ctrl) + 1}]{RST}")

    if missing:
        print(
            f"\n  {Y}Faltam testes de: {', '.join(controller_label(c) for c in missing)}.{RST}"
        )
        print(
            f"  {DIM}Execute as opções [1] ONOS, [2] ODL e [3] Floodlight "
            f"para a topologia {topology}.{RST}"
        )

    return run_dirs, missing


def executar_benchmark_topologia(topology: str, label: str):
    clear()
    print(f"""
{M}╔══════════════════════════════════════════════════════╗
║        BENCHMARK — {label:<36}║
╚══════════════════════════════════════════════════════╝{RST}
""")

    run_dirs, missing = listar_execucoes_topologia(topology)
    if missing:
        print(
            f"\n  {Y}São necessários testes dos 3 controladores "
            f"(ONOS, ODL e Floodlight).{RST}"
        )
        print(
            f"  {DIM}Ex.: output-onos-{topology}/, output-odl-{topology}/ "
            f"e output-floodlight-{topology}/{RST}"
        )
        input(f"\n  {DIM}Enter para voltar...{RST}")
        return

    print(f"""
  {DIM}Será criada uma nova pasta em output-benchmarking-{topology}/<timestamp>/
  com gráficos comparando ONOS, ODL e Floodlight nesta topologia.{RST}
""")

    if not ensure_matplotlib():
        input(f"\n  {DIM}Enter para voltar...{RST}")
        return

    if not confirmar(f"Gerar benchmark comparativo — {label}?"):
        return

    try:
        written, outdir, _, _ = run_benchmark_for_topology(topology, Path.cwd())
        if not written or outdir is None:
            print(f"\n  {Y}Nenhum comparativo gerado.{RST}")
        else:
            print(f"\n  {G}✔ Resultado salvo em: {outdir}{RST}")
            for p in written:
                print(f"    • {p.name}")
    except PermissionError as exc:
        print(f"\n  {R}Erro de permissão: {exc}{RST}")
        print(f"  {DIM}Execute: sudo chown -R $USER output-benchmarking-*{RST}")
    except RuntimeError as exc:
        print(f"\n  {R}{exc}{RST}")
    except Exception as exc:
        print(f"\n  {R}Erro ao gerar comparativos: {exc}{RST}")

    input(f"\n  {DIM}Enter para voltar...{RST}")


def listar_execucoes_northbound(topology: str):
    df, found, missing = northbound_status_for_topology(topology, Path.cwd())

    print(f"\n  {W}Status Northbound API ({topology}):{RST}\n")
    for ctrl in BENCHMARK_CONTROLLERS:
        label = controller_label(ctrl)
        if ctrl in found:
            n = int((df["controller"] == ctrl).sum())
            tamanhos = sorted(df[df["controller"] == ctrl]["size"].unique())
            print(f"  ✔  {label:<12}  {n} tamanho(s): {', '.join(str(t) for t in tamanhos)}")
        else:
            print(f"  ✗  {label:<12}  {Y}sem dados — rode o teste Northbound API (mesh){RST}")

    if missing:
        print(
            f"\n  {Y}Faltam testes Northbound de: {', '.join(controller_label(c) for c in missing)}.{RST}"
        )
        print(
            f"  {DIM}Rode a opção [4] Northbound API (mesh) no menu de topologias para cada "
            f"controlador, depois gere/atualize northbound_summary.csv com "
            f"parse_northbound_logs.py.{RST}"
        )

    return df, missing


def executar_benchmark_northbound(topology: str, label: str):
    clear()
    print(f"""
{M}╔══════════════════════════════════════════════════════╗
║        BENCHMARK NORTHBOUND API —                    ║
╚══════════════════════════════════════════════════════╝{RST}
""")

    df, missing = listar_execucoes_northbound(topology)
    if df is None or df.empty or missing:
        print(f"\n  {Y}São necessários testes Northbound dos 3 controladores (ONOS, ODL e Floodlight).{RST}")
        input(f"\n  {DIM}Enter para voltar...{RST}")
        return

    print(f"""
  {DIM}Será criada uma nova pasta em output-benchmarking-northbound-{topology}/<timestamp>/
  com gráficos comparando ONOS, ODL e Floodlight na API northbound (tempo de
  resposta e throughput) desta topologia.{RST}
""")

    if not ensure_matplotlib():
        input(f"\n  {DIM}Enter para voltar...{RST}")
        return

    if not confirmar(f"Gerar benchmark Northbound API — {label}?"):
        return

    try:
        written, outdir, _, _ = run_benchmark_northbound(topology, Path.cwd())
        if not written or outdir is None:
            print(f"\n  {Y}Nenhum comparativo gerado.{RST}")
        else:
            print(f"\n  {G}✔ Resultado salvo em: {outdir}{RST}")
            for p in written:
                print(f"    • {p.name}")
    except PermissionError as exc:
        print(f"\n  {R}Erro de permissão: {exc}{RST}")
        print(f"  {DIM}Execute: sudo chown -R $USER output-benchmarking-northbound-*{RST}")
    except RuntimeError as exc:
        print(f"\n  {R}{exc}{RST}")
    except Exception as exc:
        print(f"\n  {R}Erro ao gerar comparativos: {exc}{RST}")

    input(f"\n  {DIM}Enter para voltar...{RST}")


def menu_benchmarking():
    opcoes = {
        "1": ("🔷  Benchmark — Mesh", "mesh", "topologia"),
        "2": ("🔶  Benchmark — Leaf-Spine", "leaf-spine", "topologia"),
        "3": ("🔺  Benchmark — 3-Tier", "3-tier", "topologia"),
        "4": ("📡  Benchmark — Northbound API (mesh)", "mesh", "northbound"),
        "0": ("↩  Voltar", None, None),
    }

    while True:
        clear()
        print(f"""
{M}╔══════════════════════════════════════════════════════╗
║        BENCHMARKING COMPARATIVO                      ║
║        Escolha a topologia                           ║
╚══════════════════════════════════════════════════════╝{RST}
""")
        print(f"  {DIM}Cada execução gera pasta em output-benchmarking-<topo>/<timestamp>/{RST}")
        print(f"  {DIM}(ou output-benchmarking-northbound-<topo>/<timestamp>/ para a API northbound){RST}\n")

        for key, (label, _, _) in opcoes.items():
            cor = R if key == "0" else W
            print(f"  {cor}[{key}]{RST}  {label}")
        print()

        escolha = input(f"  {Y}▶ Opção: {RST}").strip()
        if escolha == "0":
            return
        if escolha in opcoes:
            label, topo, tipo = opcoes[escolha]
            if topo and tipo == "topologia":
                executar_benchmark_topologia(topo, label.replace("  ", " ").strip())
            elif topo and tipo == "northbound":
                executar_benchmark_northbound(topo, label.replace("  ", " ").strip())
        else:
            print(f"\n  {R}Opção inválida.{RST}")
            time.sleep(1)

# ─────────────────────────────────────────────
#  MENU INICIAL — ESCOLHA DO CONTROLADOR
# ─────────────────────────────────────────────
def menu_controlador():
    global sdn_ativo

    while True:
        clear()
        print(f"""
{C}╔══════════════════════════════════════════════════════╗
║              SDN BENCHMARK                           ║
║        Selecione o controlador SDN                   ║
╚══════════════════════════════════════════════════════╝{RST}
""")

        titulo("O que deseja fazer?")

        print(f"  {C}[1]{RST}  Teste ONOS")
        print(f"  {Y}[2]{RST}  Teste OpenDaylight")
        print(f"  {G}[3]{RST}  Teste Floodlight")
        print(f"  {M}[4]{RST}  Benchmark comparativo")
        print(f"  {R}[0]{RST}  🚪  Sair")
        print()

        escolha = input(f"  {Y}▶ Opção: {RST}").strip()

        if escolha == "0":
            clear()
            print(f"\n{G}  Até logo!{RST}\n")
            sys.exit(0)
        elif escolha == "1":
            sdn_ativo = "onos"
            menu_topologias()
            sdn_ativo = None
        elif escolha == "2":
            sdn_ativo = "odl"
            menu_topologias()
            sdn_ativo = None
        elif escolha == "3":
            sdn_ativo = "floodlight"
            menu_topologias()
            sdn_ativo = None
        elif escolha == "4":
            menu_benchmarking()
        else:
            print(f"\n  {R}Opção inválida.{RST}")
            time.sleep(1)

# ─────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────
if __name__ == "__main__":
    if os.geteuid() != 0:
        print(f"\n{Y}⚠  Execute com sudo: sudo python3 run_tests.py{RST}\n")
        sys.exit(1)
    menu_controlador()
