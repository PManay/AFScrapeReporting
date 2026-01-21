import json
import hashlib
from pathlib import Path
import logging
import os
import shutil
from datetime import datetime




PIWEBAPI = "https://michgpics01/piwebapi"
TARGET_DB_NAME = "DEV01"


base_dir = Path(__file__).parent.parent.parent
pypath = Path(__file__).parent

log_dir = pypath / "logs"


data_dir = base_dir  / "data"

logfile = log_dir / f"ScrapeAFall_{datetime.now():%Y%m%d_%H%M%S}.log"
outputfile = data_dir / "AF_01_08_new.json"

req_delay = 0.2
req_to = 30
max_elem = 100000


def setup_logging(
    log_dir= pypath / "logs",
    log_name="DetectChanges"
):
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d")
    log_file = log_dir / f"{log_name}_{ts}.log"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(message)s",
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler()
        ]
    )

    logging.info("==== AF attribute monitor started ====")

def diff_af_attribute_json(
        snapshot_path,
        new_path,
        *,
        key_fields=("Path", "Name"),
        ignore_fields=("WebId", "LastModified"),
        normalize_paths=True,
        promote_snapshot=True,
        backup_snapshot=True,
        backup_dir=base_dir / "backups",
        output_dir=None
    ):
    snapshot_path = Path(snapshot_path)
    new_path = Path(new_path)

    start = datetime.now()
    logging.info("Starting AF Diff")
    logging.info(f"Snapshot: {snapshot_path}")
    logging.info(f"New Data: {new_path}")

    def load(path):
        path =Path(path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path.resolve()}")
        logging.info(f"Loading data from {path}")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
        
    def normalize(value):
        if isinstance(value, str):
            return value.strip()
        return value
    
    def make_key(obj):
        parts = []
        for field in key_fields:
            val = obj.get(field, "")
            print(val)
            if normalize_paths and "path" in field.lower():
                val = val.replace("/", "\\").lower().strip()
            parts.append(str(val))
        return "|".join(parts)
    
    old_data = load(snapshot_path)
    new_data = load(new_path)

    logging.info(f"Snapshot attributes: {len(old_data)}")
    logging.info(f"New attributes: {len(new_data)}")

    old_index = {make_key(a): a for a in old_data}
    new_index = {make_key(a): a for a in new_data}

    added = {k: v for k, v in new_index.items() if k not in old_index}
    removed = {k: v for k, v in old_index.items() if k not in new_index}
    
    modified = {}

    for key in old_index.keys() & new_index.keys():
        old = old_index[key]
        new = new_index[key]

        diffs = {}
        for field, new_val in new.items():
            if field in ignore_fields:
                continue

            old_val = old.get(field)
            if normalize(old_val) != normalize(new_val):
                diffs[field] = {
                    "old": old_val,
                    "new": new_val
                }
        
        if diffs:
            modified[key] = diffs

    print("Old Keys:", list(old_index.keys())[:10])
    print("New Keys:", list(new_index.keys())[:10])

    changed = bool(added or removed or modified)

    logging.info(
        f"Diff results - Added {len(added)}, "
        f"Removed {len(removed)}, "
        f"Modified {len(modified)}, "
    )

    #>>>>>>>>>>>>>>Backup snapshot<<<<<<<<<<<<<<<<<<
    if changed and promote_snapshot and backup_snapshot:
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"{snapshot_path.stem}_{ts}{snapshot_path.suffix}"

        shutil.copy2(snapshot_path, backup_path)
        logging.info(f"Backed up snapshot to {backup_path}")
    
    
    #>>>>>>>>>>>>>>Write change files<<<<<<<<<<<<<<<<<<
    if changed and output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")

        (output_dir / f"af_added_{ts}.json").write_text(
            json.dumps(added, indent=2)
        )

        (output_dir / f"af_removed_{ts}.json").write_text(
            json.dumps(removed, indent=2)
        )
        (output_dir / f"af_modified_{ts}.json").write_text(
            json.dumps(modified, indent=2)
        )

    if changed and promote_snapshot:
        snapshot_path.write_text(
            json.dumps(new_data, indent=2)
        )

    return {
        "added": added,
        "removed": removed,
        "modified": modified,
        "changed": changed
}

def main():
    setup_logging()
    data_dir = base_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    result = diff_af_attribute_json(
        snapshot_path= data_dir / "AF_01_08_Library.json",
        new_path= data_dir / "AF_01_08_new.json",
        backup_dir=base_dir / "backups",
        output_dir= data_dir/ "changes"
    )

    if result["changed"]:
        logging.warning("Changes detected in AF attributes.")
    else:
        logging.info("No changes detected in AF attributes.")
    
if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("An error occurred during execution.")
        raise

