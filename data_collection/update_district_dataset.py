from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fetch import update_dataset


if __name__ == "__main__":
    print(f"Updated dataset contains {update_dataset():,} records")
