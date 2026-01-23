import json
from pathlib import Path
import logging
from datetime import datetime

BASE_DIR = Path(__file__).parent.parent.parent
pypath = Path(__file__).parent
DATA_DIR = Path("AFScrape/data")
NEW_FILE = BASE_DIR / DATA_DIR / "AF_01_08_new.json"


LOG_DIR = pypath / "logs"
LOG_DIR.mkdir(exist_ok=True)

print(DATA_DIR)
print(NEW_FILE)
print(BASE_DIR)
print(f"{pypath}")
print(LOG_DIR)

#>>>>>>>>>>>>>>>logging
logfile = LOG_DIR / f"ScrapeAFall_{datetime.now():%Y%m%d_%H%M%S}.log"
logging.basicConfig(
   filename=logfile,
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - %(message)s'
    )
logger = logging.getLogger(__name__)

from ScrapeAFAll.AFScrapeAll import scrape_af
from DetectChanges.DetectChanges import detect


def flatten_attr(servers):
    flat = []

    logger.info(f"type(servers) = {type(servers)}")
    logger.info(f"servers[0].keys() = {servers[0].keys()}")

    for server in servers:
        for db in server.get("Databases", []):
            for elem in db.get("Elements", []):
                attrs = elem.get("Attributes", [])
                if not attrs:
                    continue
                flat.extend(attrs)
    return flat
                

#>>>>>>>>>>>>>>>>>do the thing
def main():
    logger.info("Starting AF pipe")
    servers = scrape_af()
    flat_attrs = flatten_attr(servers)

    if not flat_attrs:
        logger.warning("Warning: no attrs found - skipping diff")
    
    with open(NEW_FILE, "w", encoding="utf-8") as f:
        json.dump(servers, f, indent=2)
    
    logger.info(f"Wrote {len(flat_attrs,)} attributes to {NEW_FILE}")

    detect()
    logger.info("Change detection complete")

if __name__ == "__main__":
    main()