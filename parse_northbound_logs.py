"""
Lê todos os .txt gerados por run_northbound_tests.sh (ou rodados manualmente
com nomes no padrão <controlador>_<topologia>_<tamanho>.txt) e compila os
resultados (Average Response Time, Max Throughput) em um CSV único.

Uso:
    python3 parse_northbound_logs.py --input northbound_logs --output northbound_summary.csv
"""
import argparse
import csv
import re
from pathlib import Path

RESPONSE_TIME_RE = re.compile(r"Average Response Time:\s*([0-9.eE+-]+)")
MAX_THROUGHPUT_RE = re.compile(r"Max Throughput:\s*([0-9.eE+-]+)\s*requests per second")
CONCURRENT_RE = re.compile(
    r"Concurrent Requests:\s*(\d+)\s*\|\s*Throughput:\s*([0-9.eE+-]+)\s*requests per second"
)
# nomes de arquivo esperados: <controlador>_<topologia>_<tamanho>.txt
NAME_RE = re.compile(r"^(?P<controller>[a-zA-Z]+)_(?P<topology>[a-zA-Z0-9-]+)_(?P<size>\d+)\.txt$")


def parse_log(path: Path):
    text = path.read_text(errors="ignore")

    m_meta = NAME_RE.match(path.name)
    controller = m_meta.group("controller") if m_meta else ""
    topology = m_meta.group("topology") if m_meta else ""
    size = m_meta.group("size") if m_meta else ""

    m_rt = RESPONSE_TIME_RE.search(text)
    avg_response_time = float(m_rt.group(1)) if m_rt else None

    m_tp = MAX_THROUGHPUT_RE.search(text)
    max_throughput = float(m_tp.group(1)) if m_tp else None

    concurrency_points = [
        (int(c), float(t)) for c, t in CONCURRENT_RE.findall(text)
    ]

    return {
        "file": path.name,
        "controller": controller,
        "topology": topology,
        "size": size,
        "avg_response_time_s": avg_response_time,
        "max_throughput_rps": max_throughput,
        "concurrency_points": concurrency_points,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="northbound_logs", help="Pasta com os .txt")
    ap.add_argument("--output", default="northbound_summary.csv", help="CSV de saída (resumo)")
    ap.add_argument(
        "--output-detail",
        default="northbound_throughput_detail.csv",
        help="CSV de saída (throughput por nível de concorrência)",
    )
    args = ap.parse_args()

    in_dir = Path(args.input)
    files = sorted(in_dir.glob("*.txt"))
    if not files:
        print(f"Nenhum .txt encontrado em {in_dir}")
        return

    rows = [parse_log(f) for f in files]

    # Resumo: 1 linha por arquivo
    with open(args.output, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["controller", "topology", "size", "avg_response_time_s", "max_throughput_rps", "file"])
        for r in rows:
            writer.writerow([
                r["controller"], r["topology"], r["size"],
                r["avg_response_time_s"], r["max_throughput_rps"], r["file"],
            ])

    # Detalhe: 1 linha por (arquivo, nível de concorrência)
    with open(args.output_detail, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["controller", "topology", "size", "concurrent_requests", "throughput_rps"])
        for r in rows:
            for concurrency, throughput in r["concurrency_points"]:
                writer.writerow([r["controller"], r["topology"], r["size"], concurrency, throughput])

    print(f"OK: resumo salvo em {args.output} ({len(rows)} arquivo(s))")
    print(f"OK: detalhe de throughput salvo em {args.output_detail}")


if __name__ == "__main__":
    main()
