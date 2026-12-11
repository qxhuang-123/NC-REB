"""Portable four-method CLI. Saved experiments are never overwritten."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime

ROOT = Path(__file__).resolve().parent
CODE = ROOT / "code"
sys.path.insert(0, str(CODE))
METHODS = {"CICA": "native", "Gurobi-MIP": "extensive", "Benders": "benders",
           "Benders-plus": "component_benders"}
CITIES = ("shenzhen", "beijing", "shanghai", "chongqing")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf8")
    os.replace(tmp, path)


def case(city, radius=800):
    from exact_fourcity_inputs import inputs
    from scipy.spatial import cKDTree
    import numpy as np
    data, raw, base, info = inputs(city)
    if radius != 800:
        with np.load(info["source"], allow_pickle=False) as n:
            cells = (n["cell_keys"] + .5) * 500
            pos = np.vstack((n["coordinates_m"], cells))
        data = dict(data, edges=cKDTree(pos).query_ball_point(cells, radius, return_sorted=True).tolist())
    expected = {"shenzhen": 876, "beijing": 3354, "shanghai": 2456, "chongqing": 5889}
    info.update(radius_m=radius, expected_objective=expected[city] if radius == 800 else None)
    info["service_edges"] = sum(map(len, data["edges"]))
    info["explicit_flow_variables"] = info["service_edges"] * len(raw)
    return data, raw, base, info


def worker(args):
    import exact_fourcity_worker as w
    import oracle
    captured = []
    original = oracle.LocalOracle
    if args.variant == "active":
        from aggregate_certificate import ActiveAggregateCertifier
        oracle.ReducedCertifier = ActiveAggregateCertifier
    if args.variant in ("M0", "M1", "M2", "M3"):
        from types import SimpleNamespace
        from certifier import Certifier

        def make(data, **kw):
            tree, flow = oracle.LaminarTree, oracle.ReducedCertifier
            if args.variant == "M0":
                oracle.LaminarTree = lambda *_: SimpleNamespace(laminar=False)
                oracle.ReducedCertifier = Certifier
            try:
                checker = original(data, cache=args.variant == "M3", prepared_tree=True,
                                   maximal_contracts=args.variant in ("M2", "M3"), telemetry=True)
            finally:
                oracle.LaminarTree, oracle.ReducedCertifier = tree, flow
            checker.phase = "search"
            captured.append(checker)
            return checker

        w.Planner.__init__.__globals__["LocalOracle"] = make
    w.inputs = lambda city: case(city, args.radius)
    w.DESTINATION = Path(args.output)
    w.run(argparse.Namespace(city=args.city, method=METHODS[args.method], replica=1, seconds=args.seconds))
    path = w.DESTINATION / f"{args.city}_{METHODS[args.method]}_r1" / "result.json"
    result = json.loads(path.read_text(encoding="utf8"))
    result["packaged_variant"] = args.variant
    if captured:
        result["certification"] = captured[-1].measurement()
    write(path, result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", choices=CITIES, default="shenzhen")
    parser.add_argument("--method", choices=tuple(METHODS), default="CICA")
    parser.add_argument("--seconds", type=float, default=120)
    parser.add_argument("--radius", type=int, default=800)
    parser.add_argument("--variant", choices=("standard", "active", "M0", "M1", "M2", "M3"), default="standard")
    parser.add_argument("--memory-gib", type=float, default=6)
    parser.add_argument("--minimum-system-free-gib", type=float, default=None)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check-inputs", action="store_true")
    parser.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.check_inputs:
        for city in CITIES:
            _, _, _, info = case(city, args.radius)
            print(json.dumps(info, ensure_ascii=False))
        return
    if args.seconds <= 0 or args.memory_gib <= 0:
        parser.error("Budgets must be positive.")
    if args.variant != "standard" and args.method != "CICA":
        parser.error("Certification variants apply to CICA only.")
    if args._worker:
        return worker(args)
    import psutil
    if args.output is None:
        args.output = ROOT / "outputs" / datetime.now().strftime("%Y%m%d_%H%M%S")
    args.output = args.output.resolve()
    folder = args.output / f"{args.city}_{METHODS[args.method]}_r1"
    if folder.exists():
        raise FileExistsError(f"Choose a new --output; a run exists: {folder}")
    folder.mkdir(parents=True)
    manifest = json.loads((ROOT / "data/inputs/manifest.json").read_text(encoding="utf8"))
    write(args.output / "protocol.json", dict(
        city=args.city, method=args.method, variant=args.variant, radius_m=args.radius,
        algorithm_budget_seconds=args.seconds, process_wall_guard_seconds=args.seconds + 60,
        private_memory_limit_gib=args.memory_gib,
        minimum_system_available_gib=args.minimum_system_free_gib,
        threads=1, seed=0, mip_relative_gap=0, mip_absolute_gap=0, cold_start=True,
        timing="Preprocessing excluded; build, search, and full-original verification included in total.",
        input_sha256=manifest[args.city]["sha256"],
        source_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(CODE.glob("*.py"))}))
    environment = dict(os.environ, PYTHONIOENCODING="utf8", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                       MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
    command = [sys.executable, "-X", "utf8", "-u", str(Path(__file__).resolve()), "--_worker",
               "--city", args.city, "--method", args.method, "--seconds", str(args.seconds),
               "--radius", str(args.radius), "--variant", args.variant, "--output", str(args.output)]
    start = time.perf_counter()
    peak_rss = peak_private = 0
    minimum_available = psutil.virtual_memory().available
    last_snapshot = -10
    stop = None
    with (folder / "run.log").open("w", encoding="utf8") as log:
        child = subprocess.Popen(command, cwd=ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT)
        write(args.output / "queue_state.json", dict(status="running", worker_pid=child.pid,
              started=datetime.now().isoformat(timespec="seconds"), city=args.city, method=args.method))
        process = psutil.Process(child.pid)
        while child.poll() is None:
            try:
                memory = process.memory_info()
                elapsed = time.perf_counter() - start
                available = psutil.virtual_memory().available
                peak_rss = max(peak_rss, memory.rss)
                peak_private = max(peak_private, getattr(memory, "private", memory.vms))
                minimum_available = min(minimum_available, available)
                if peak_private > args.memory_gib * 1024**3:
                    stop = "private_memory_guard"
                elif args.minimum_system_free_gib is not None and available < args.minimum_system_free_gib * 1024**3:
                    stop = "system_available_memory_guard"
                elif elapsed > args.seconds + 60:
                    stop = "wall_time_guard"
                if elapsed - last_snapshot >= 10:
                    write(folder / "live_resources.json", dict(elapsed_seconds=elapsed,
                          peak_rss_mib=peak_rss / 1024**2, peak_private_mib=peak_private / 1024**2,
                          available_gib=available / 1024**3))
                    last_snapshot = elapsed
                if stop:
                    child.kill()
                    break
            except psutil.NoSuchProcess:
                break
            time.sleep(.2)
        child.wait()
    write(folder / "resource.json", dict(process_wall_seconds=time.perf_counter() - start,
          returncode=child.returncode, guard_stop=stop, peak_rss_mib=peak_rss / 1024**2,
          peak_private_mib=peak_private / 1024**2, minimum_available_gib=minimum_available / 1024**3))
    result_path = folder / "result.json"
    result = json.loads(result_path.read_text(encoding="utf8")) if result_path.exists() else {}
    write(args.output / "queue_state.json", dict(status="complete" if result else "stopped",
          result_status=result.get("status"), reason=stop or result.get("reason"),
          finished=datetime.now().isoformat(timespec="seconds")))
    print(json.dumps(dict(status=result.get("status", "unfinished"), cost=result.get("cost"),
          reason=stop or result.get("reason"), output=str(folder)), ensure_ascii=False))
    if not result and not stop:
        raise RuntimeError(f"Worker failed; inspect {folder / 'run.log'}")


if __name__ == "__main__":
    main()
