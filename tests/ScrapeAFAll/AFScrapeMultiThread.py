import requests
import json
import logging
import os
import time
from datetime import datetime
from collections import defaultdict
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from pathlib import Path
from dotenv import load_dotenv
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock


PIWEBAPI = "https://michgpics01/piwebapi"
TARGET_DB_NAME = "DEV01"
MAX_WORKERS = 3

base_dir = Path(__file__).parent.parent.parent
pypath = Path(__file__).parent

log_dir = pypath / "logs"


data_dir = base_dir  / "data"

logfile = log_dir / f"ScrapeAFall_{datetime.now():%Y%m%d_%H%M%S}.log"
outputfile = data_dir / "AF_01_08_new.json"

req_delay = 0.2
req_to = 30
max_elem = 100000

#set up logging
logging.basicConfig(
    filename=logfile,
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - %(message)s'
    )
logger = logging.getLogger(__name__)

#request session
session = requests.Session()
retries = Retry(
    total=5, 
    backoff_factor=0.5, 
    status_forcelist=[500, 502, 503, 504]
    )
session.mount('http://', HTTPAdapter(max_retries=retries))
# Disable SSL warnings if using self-signed certs
requests.packages.urllib3.disable_warnings()

def rate_limited_get(url, params=None):
    time.sleep(req_delay)  # Delay to avoid overwhelming the server
    resp = session.get(
        url,
        params=params,
        verify=False,
        timeout=req_to
    )
    resp.raise_for_status()
    return resp.json()

def extract_fields(obj):
    return {
        "Id": obj.get("Id"),
        "WebId": obj.get("WebId"),
        "Name": obj.get("Name"),
        "Path": obj.get("Path"),
        "Description": obj.get("Description"),
        "Type": obj.get("Type"),
        "DataReferencePlugIn": obj.get("DataReferencePlugIn"),
        "Links": obj.get("Links,{}")
        }   

def getdbroot(db_webid):
    url = f"{PIWEBAPI}/assetdatabases/{db_webid}/elements"
    data = rate_limited_get(url)

    if not data:
        logger.warning(f"No elements found for database {db_webid}. Cannot determine root element.")
        return None
    
    return data.get("Items") or []

def get_db_root_elements(db_webid):
    url = f"{PIWEBAPI}/assetdatabases/{db_webid}/elements"
    data = rate_limited_get(url)
    return data.get("Items") or []

def walk_elements(elem, results, depth=0):
    elem_webid = elem.get("WebId")
    elem_path = elem.get("Path")

    if not elem_webid or not elem_path:
       return
    
    logger.info(f"{'  '*depth} Walking element: {elem_path}")

    #fetch attr for this element
    attr_url = f"{PIWEBAPI}/elements/{elem_webid}/attributes"
    try:
        attr_data = rate_limited_get(attr_url, params={"maxCount": 10000})
        attributes = [
            extract_fields(a)
            for a in attr_data.get("Items", [])
        ]
    except requests.HTTPError:
        logger.error(f"Failed to fetch attributes for element {elem_path}")
        attributes = []
    
    #store element
    elem_record = extract_fields(elem)
    elem_record["Attributes"] = attributes
    results.append(elem_record)

    #get child elements
    child_url = f"{PIWEBAPI}/elements/{elem_webid}/elements"
    try:
        child_data = rate_limited_get(child_url)
        children = child_data.get("Items") or []
    except requests.HTTPError:
        logger.error(f"Failed to fetch child elements for {elem_path}")
        return
    
    #recurse! recurse! (sung to the tune of the cha cha shuffle "Reverse! Reverse! (Reverse, reverse) Reverse! Reverse! (Reverse, reverse)")
    for child in children:
        walk_elements(child, results, depth=depth+1)


#paging helper
def paged_get(url, params=None):
    all_items = []
    next_url = url
    next_params = params or {}

    while next_url:
        data = rate_limited_get(next_url, params=next_params)
        items = data.get("Items") or []
        all_items.extend(items)

        next_url = data.get("Links", {}).get("Next")
        next_params = None  # Next already contains params

        logger.info(f"Fetched {len(all_items)} items so far")

    return all_items

#>>>>>>>>>>>>>>>attribute fetch in bulk
def get_all_attr(elements):
    attr_map = defaultdict(list)    
    failed_elements = []

    for i, elem in enumerate(elements, 1):
        elem_path = elem.get("Path")
        elem_webid = elem.get("WebId")

        if not elem_path or not elem_webid:
            logger.warning(f"Skipping element with missing path or webid: {elem}.")
            continue


        '''we would usually skip this but this method of pulling data doesn't pull referenced elements so we need to include all  
        if "OPC UA" in elem_path or "OPCUA" in elem_path:
            logger.info(f"Skipping OPC UA element: {elem_path}")
            continue
        '''
        url=f"{PIWEBAPI}/elements/{elem_webid}/attributes"
        params = {'searchFullHierarchy': 'true', 'maxCount': 10000}
        

        try:
            logger.info(f"Fetching attributes for element {elem_path} ({i}/{len(elements)})")
            data = rate_limited_get(url, params=params)
            items = data.get("Items") or []
            for attr in items:
                attr_data = extract_fields(attr)
                
                attr_map[elem_webid].append(attr_data)
        
        except requests.HTTPError as e:
            logger.error(f"Failed to fetch attributes for search path: {elem_path}")
            continue

        if i % 100 == 0:
            logger.info(f"Fetched attributes for {i}/{len(elements)} elements")
       
    return attr_map, failed_elements


#>>>>>>>>>>>>>>>>>>>>>>>>>>>>element fetch in bulk
def get_all_elem_recur(db_webid):
    results = []
    roots = get_db_root_elements(db_webid)
    
    logger.info(f"Found {len(roots)} root elements")

    for root in roots:
        walk_elements(root, results)

    logger.info(f"Total Elements fetched: {len(results)}")
    return results

#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>get dbs
def get_dbs(server_webid):
    url = f"{PIWEBAPI}/assetservers/{server_webid}/assetdatabases"
    data = rate_limited_get(url)
    dbs = data.get("Items") or []
    result = []

    for db in dbs:
        if db.get("Name") != TARGET_DB_NAME:
            continue

        db_data = extract_fields(db)
        logger.info(f"Rescursively scraping ONLY TEST db {db_data['Name']})")

        elements = get_all_elem_recur(db["WebId"])
        db_data["Elements"] = elements

        result.append(db_data)

    return result

def get_servers():
    url = f"{PIWEBAPI}/assetservers"
    data = rate_limited_get(url, params={"searchFullHierarchy": "true"})
    servers = data.get("Items") or []
    result = []

    for server in servers:
        server_data = extract_fields(server)
        logger.info(f"Fetching databases for server {server_data['Name']} ({server_data['WebId']})")
        server_data["Databases"] = get_dbs(server["WebId"])
        result.append(server_data)

    return result

#output json
if __name__ == "__main__":
    
    logger.info("=======Starting Scrape=======")

    servers = get_servers()
    
    os.makedirs(data_dir, exist_ok=True)
    full_output_path = os.path.join(data_dir, outputfile)

    with open(full_output_path, "w") as f:
        json.dump(servers, f, indent=2)

    logger.info(f"Saved {len(servers)} servers to {outputfile}")
    logger.info("=======Scrape Completed=======")