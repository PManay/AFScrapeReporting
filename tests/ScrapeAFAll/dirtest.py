from dotenv import load_dotenv
import os
from pathlib import Path

base_dir = Path(__file__).parent.parent.parent
pypath = Path(__file__).parent

log_dir = pypath / "logs"


data_dir = base_dir  / "data"

if base_dir.exists():
    print("base_dir exists:", base_dir)
if pypath.exists():
    print("pypath exists:", pypath)
if log_dir.exists():
    print("log_dir exists:", log_dir)
if data_dir.exists():
    print("data_dir exists:", data_dir)
else:
    print("data_dir does not exist:", data_dir)