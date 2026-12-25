from pathlib import Path
import argparse
import sys

stress = Path(__file__).resolve().parents[2] / "cica" / "stress"
sys.path.insert(0, str(stress))
from worker import run

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Single-tree multi-cut B&BC (BBC-multi) entrypoint")
    p.add_argument("--level", choices=["observed", "shift4", "shift16", "shift64"], default="observed")
    p.add_argument("--access", type=int, default=100)
    p.add_argument("--growth", type=int, default=120)
    p.add_argument("--replica", type=int, default=1)
    p.add_argument("--seconds", type=float, default=600)
    args = p.parse_args()
    args.city = "chongqing"
    args.method = "BBC-multi"
    run(args)
