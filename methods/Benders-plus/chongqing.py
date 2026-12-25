from pathlib import Path
import sys

cica = Path(__file__).resolve().parents[2] / "cica"
sys.path.insert(0, str(cica))
from run import main

if __name__ == "__main__":
    main(["--method", "Benders-plus", "--city", "chongqing", *sys.argv[1:]])
