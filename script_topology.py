import csv
import time
import subprocess
import os
import requests
from pathlib import Path

from email_sender import send_email_with_attachment
from arguments_parser import parser
from output_utils import (
    create_run_dir,
    csv_path,
    report_path,
    topo_disc_path,
)


def run_topology_discovery(controller_ip, controller_port, controller_name, rest_port, target_length, query_interval, consec_failures, iface, nolinks, env):
    if nolinks:
        cmd = ['python3', 'topology_discovery.py', '-ip', controller_ip, '-p', str(controller_port), '-n', controller_name, '-r', rest_port, '-l', str(target_length), '-q', str(query_interval), '-c', str(consec_failures), '-if', iface, '-k']
    else:
        cmd = ['python3', 'topology_discovery.py', '-ip', controller_ip, '-p', str(controller_port), '-n', controller_name, '-r', rest_port, '-l', str(target_length), '-q', str(query_interval), '-c', str(consec_failures), '-if', iface]
    print(cmd)
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, env=env)


def run_workload_simulation(controller_ip, controller_port, topology_type, topology_parameters, env):
    if topology_type == 'leaf-spine':
        cmd = ['python3', 'workload.py', '-ip', controller_ip, '-p', str(controller_port), '-t', topology_type, '--num-leafs', f'{topology_parameters[0]}', '--num-spines', f'{topology_parameters[1]}']
        print(cmd)
    elif topology_type == 'mesh':
        cmd = ['python3', 'workload.py', '-ip', controller_ip, '-p', str(controller_port), '-t', topology_type, '--num-switches', f'{topology_parameters}']
        print(cmd)
    elif topology_type == '3-tier':
        cmd = ['python3', 'workload.py', '-ip', controller_ip, '-p', str(controller_port), '-t', topology_type, '--num-cores', f'{topology_parameters[0]}', '--num-aggs', f'{topology_parameters[1]}', '--num-access', f'{topology_parameters[2]}']
        print(cmd)
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)


def write_to_csv(filename, data):
    with open(filename, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['num_nodes', 'avg_tdt', 'avg_ldt', 'avg_total', 'avg_lldp_len', 'avg_pkt_len', 'avg_lldp_count', 'avg_pkt_count', 'avg_cpu', 'avg_memory', 'avg_response_time', 'avg_link_up_time', 'avg_link_down_time', 'avg_host_up_time', 'avg_host_down_time'])
        writer.writerows(data)


def report(filename, args, run_data):
    report_text = ''
    for arg in vars(args):
        if getattr(args, arg) is not None:
            report_text += (f'{arg}: {getattr(args, arg)}\n')
    for lines in run_data:
        report_text += str(lines) + '\n'
    with open(filename, 'w', newline='') as f:
        f.write(report_text)


def get_target(topo, size, type='sep'):
    if topo == 'mesh':
        return size
    elif topo == 'leaf-spine':
        if type == 'sep':
            return size, size * 2
        else:
            return (size + size * 2)
    elif topo == '3-tier':
        if type == 'sep':
            return size, size, size
        else:
            return (size + size + size)


def measure_response_time(controller_name, controller_ip, rest_port, num_samples=5):
    """Measure average API response time."""
    total_time = 0
    successful_samples = 0

    for _ in range(num_samples):
        try:
            if controller_name == 'onos':
                url = f'http://{controller_ip}:{rest_port}/onos/v1/topology'
                headers = {'Accept': 'application/json'}
                start_time = time.time()
                response = requests.get(url, headers=headers, auth=('onos', 'rocks'), timeout=5)
                end_time = time.time()
                if response.status_code == 200:
                    total_time += (end_time - start_time)
                    successful_samples += 1
            elif controller_name == 'odl':
                url = f'http://{controller_ip}:{rest_port}/restconf/operational/opendaylight-inventory:nodes'
                headers = {'Accept': 'application/json'}
                start_time = time.time()
                response = requests.get(url, headers=headers, auth=('admin', 'admin'), timeout=5)
                end_time = time.time()
                if response.status_code == 200:
                    total_time += (end_time - start_time)
                    successful_samples += 1
            elif controller_name == 'floodlight':
                url = f'http://{controller_ip}:{rest_port}/wm/core/controller/switches/json'
                start_time = time.time()
                response = requests.get(url, timeout=5)
                end_time = time.time()
                if response.status_code == 200:
                    total_time += (end_time - start_time)
                    successful_samples += 1
        except Exception as e:
            print(f"Error measuring response time: {e}")
            continue

    if successful_samples > 0:
        return total_time / successful_samples
    return 0.0


def get_link_count(controller_name, controller_ip, rest_port):
    """Get current link count from controller."""
    try:
        if controller_name == 'onos':
            url = f'http://{controller_ip}:{rest_port}/onos/v1/topology'
            headers = {'Accept': 'application/json'}
            response = requests.get(url, headers=headers, auth=('onos', 'rocks'), timeout=5)
            if response.status_code == 200:
                data = response.json()
                return len(data.get('links', []))
        elif controller_name == 'odl':
            url = f'http://{controller_ip}:{rest_port}/restconf/operational/opendaylight-inventory:nodes'
            headers = {'Accept': 'application/json'}
            response = requests.get(url, headers=headers, auth=('admin', 'admin'), timeout=5)
            if response.status_code == 200:
                data = response.json()
                if 'node' in data['nodes']:
                    nodes = data['nodes']['node']
                    links = sum(len(node.get('node-connector', [])) for node in nodes)
                    return links - len(nodes)  # ODL adds one local link per switch
    except Exception as e:
        print(f"Error getting link count: {e}")
    return 0


def get_host_count(controller_name, controller_ip, rest_port):
    """Get current host count from controller."""
    try:
        if controller_name == 'onos':
            url = f'http://{controller_ip}:{rest_port}/onos/v1/hosts'
            headers = {'Accept': 'application/json'}
            response = requests.get(url, headers=headers, auth=('onos', 'rocks'), timeout=5)
            if response.status_code == 200:
                data = response.json()
                return len(data.get('hosts', []))
        elif controller_name == 'odl':
            url = f"http://{controller_ip}:{rest_port}/restconf/operational/network-topology:network-topology"
            headers = {'Accept': 'application/json'}
            response = requests.get(url, headers=headers, auth=('admin', 'admin'), timeout=5)
            if response.status_code == 200:
                data = response.json()
                host_count = 0
                if "network-topology" in data and "topology" in data["network-topology"]:
                    for topology in data["network-topology"]["topology"]:
                        if topology["topology-id"] == "flow:1":
                            nodes = topology.get("node", [])
                            for node in nodes:
                                if "node-id" in node and node["node-id"].startswith("host:"):
                                    host_count += 1
                return host_count
    except Exception as e:
        print(f"Error getting host count: {e}")
    return 0


if __name__ == '__main__':
    args = parser('topology-script')
    output_dir = create_run_dir(args.controller_name, args.topology)
    avg_file = csv_path(output_dir)
    report_file = report_path(output_dir)
    topo_disc_file = topo_disc_path(output_dir)

    env = os.environ.copy()
    env['SDNBM_OUTPUT_DIR'] = str(output_dir)

    print(f'Saída do teste: {output_dir}')

    data = []
    running_data = []
    running = True
    i = args.start
    while running and (get_target(args.topology, i, 'agg') < args.maxsize):
        ldt_sum, tdt_sum, lldp_sum, lldp_sum_count, pkt_sum, pkt_sum_count, count_cpu, count_mem = 0, 0, 0, 0, 0, 0, 0, 0
        response_time_sum, link_up_sum, link_down_sum, host_up_sum, host_down_sum = 0, 0, 0, 0, 0
        target_length = get_target(args.topology, i, 'agg')
        disc_stats, link_stats, pkt_stats = [], [], []
        print('Running for topo_length = {}'.format(target_length))
        trial_failed = False
        for j in range(0, args.trials):
            print('running topology.py')
            topology_proc = run_topology_discovery(
                args.controller_ip, args.controller_port, args.controller_name, args.rest_port,
                get_target(args.topology, i, 'agg'), args.query_interval, args.consec_failures,
                args.iface, args.no_links, env,
            )
            print('running workload.py')
            run_simulation_proc = run_workload_simulation(
                args.controller_ip, args.controller_port, args.topology,
                get_target(args.topology, i, 'sep'), env,
            )
            topology_proc.wait()
            print('finished topology.py')

            run_simulation_proc.stdin.flush()
            run_simulation_proc.communicate()
            run_simulation_proc.wait()
            print('finished workload.py')

            response_time = measure_response_time(args.controller_name, args.controller_ip, args.rest_port)
            response_time_sum += response_time
            print(f'Response time: {response_time}')

            link_up_time = 0.0
            link_down_time = 0.0
            host_up_time = 0.0
            host_down_time = 0.0

            link_up_sum += link_up_time
            link_down_sum += link_down_time
            host_up_sum += host_up_time
            host_down_sum += host_down_time

            # --- INÍCIO DA CORREÇÃO ---
            # Antes, o código assumia só dois cenários pra última linha do
            # arquivo de descoberta: (a) linha completa com 8 campos, ou
            # (b) linha vazia/1 campo (falha "limpa"). Uma linha PARCIAL
            # (mais de 1 campo, mas menos de 8) não era tratada e derrubava
            # o script inteiro com IndexError. Agora qualquer linha que não
            # tenha exatamente os 8 campos esperados é tratada como falha.
            topology_discovery_time = -1.0
            try:
                with open(topo_disc_file, 'r') as f:
                    lines = f.readlines()
                    last_line = lines[-1].strip()
                    values = last_line.split(",")
                    if len(values) == 8:
                        (topology_discovery_time, total_discovery_time, total_lldp,
                         count_lldp, total_pkt, count_pkt, avg_cpu, avg_memory) = (
                            float(values[0]), float(values[1]), float(values[2]),
                            float(values[3]), float(values[4]), float(values[5]),
                            float(values[6]), float(values[7]),
                        )
                        link_discovery_time = total_discovery_time - topology_discovery_time
                    else:
                        print(f'AVISO: linha de descoberta incompleta/mal-formada '
                              f'({len(values)} campo(s), esperado 8): {last_line!r} '
                              f'-- tratando como falha para topo_length={target_length}, trial={j}')
                        topology_discovery_time = -1.0
            except (FileNotFoundError, IndexError, ValueError) as e:
                print(f'AVISO: erro ao ler/parsear arquivo de descoberta '
                      f'({type(e).__name__}: {e}) -- tratando como falha para '
                      f'topo_length={target_length}, trial={j}')
                topology_discovery_time = -1.0
            # --- FIM DA CORREÇÃO ---

            if topology_discovery_time != -1.0:
                disc_stats.append(topology_discovery_time)
                pkt_stats.append([total_lldp, count_lldp, total_pkt, count_pkt])
                link_stats.append(link_discovery_time)
                print(disc_stats)
                tdt_sum += total_discovery_time
                ldt_sum += link_discovery_time
                lldp_sum += total_lldp
                lldp_sum_count += count_lldp
                pkt_sum += total_pkt
                pkt_sum_count += count_pkt
                count_cpu += avg_cpu
                count_mem += avg_memory
            else:
                running = False
                trial_failed = True
                break

        if trial_failed:
            # Nenhuma tentativa válida nesse tamanho de topologia: não escreve
            # linha no CSV para este target_length (dado incompleto), mas
            # preserva tudo que já foi coletado nos tamanhos anteriores.
            print(f'Tamanho {target_length} falhou -- encerrando testes. '
                  f'Nenhum dado será registrado para este tamanho.')
            break

        avg_tdt, avg_ldt, avg_lldp, avg_lldp_count, avg_pkt, avg_pkt_count, avg_cpu_final, avg_mem = (
            tdt_sum / args.trials, ldt_sum / args.trials, lldp_sum / args.trials,
            lldp_sum_count / args.trials, pkt_sum / args.trials, pkt_sum_count / args.trials,
            count_cpu / args.trials, count_mem / args.trials,
        )
        avg_response_time = response_time_sum / args.trials
        avg_link_up = link_up_sum / args.trials
        avg_link_down = link_down_sum / args.trials
        avg_host_up = host_up_sum / args.trials
        avg_host_down = host_down_sum / args.trials

        data.append([target_length, avg_tdt, avg_ldt, (avg_tdt + avg_ldt), avg_lldp, avg_pkt, avg_lldp_count, avg_pkt_count, avg_cpu_final, avg_mem, avg_response_time, avg_link_up, avg_link_down, avg_host_up, avg_host_down])
        running_data.append([target_length, disc_stats, link_stats, pkt_stats])
        print(data)
        i = i + args.diff

        write_to_csv(avg_file, data)
        report(report_file, args, running_data)

    if os.environ.get("SDNBM_SEND_EMAIL", "").strip() == "1":
        send_email_with_attachment(
            f'({args.controller_name}) Task completed',
            'Experiment finished successfully',
            [str(avg_file), str(report_file)],
        )
