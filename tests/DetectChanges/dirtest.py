from dotenv import load_dotenv
import os
from pathlib import Path

base_dir = Path(__file__).parent.parent.parent
pypath = Path(__file__).parent

log_dir = pypath / "logs"


data_dir = base_dir  / "data"

print("Base Directory:", base_dir)
print("Path Directory:", pypath)
print("Log Directory:", log_dir)
print("Data Directory:", data_dir)