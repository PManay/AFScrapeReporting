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
from threading import local

#>>>>>>>>>>>>>>>CONFIGS
PIWEBAPI = "https://michgpics01/piwebapi"
TARGET_DB_NAME = "AF1-RES"
TARGET_ELEM=r"Reporting"
MAX_WORKERS =5

REQ_DELAY = 0.2
REQ_TO = 30
MAX_ELEM = 100000

#>>>>>>>>>>>>>>>paths
base_dir = Path(__file__).parent.parent.parent
pypath = Path(__file__).parent

log_dir = pypath / "logs"

data_dir = base_dir  / "data"

logfile = log_dir / f"ScrapeAFall_{datetime.now():%Y%m%d_%H%M%S}.log"
outputfile = data_dir / "AF_01_08_new.json"
full_output_path = os.path.join(data_dir, outputfile)

# Disable SSL warnings if using self-signed certs
requests.packages.urllib3.disable_warnings()



#>>>>>>>>>>>>>>>local session
_thread_local = local()

def get_session():
    if not hasattr(_thread_local, "session"):
        session = requests.Session()
        retries = Retry(
            total=5, 
            backoff_factor=0.5, 
            status_forcelist=[500, 502, 503, 504]
            )
        session.mount('http://', HTTPAdapter(max_retries=retries))
        requests.packages.urllib3.disable_warnings()
        _thread_local.session = session
    return _thread_local.session


def rate_limited_get(url, params=None):
    time.sleep(REQ_DELAY)  # Delay to avoid overwhelming the server
    session = get_session()
    resp = session.get(
        url,
        params=params,
        verify=False,
        timeout=REQ_TO
    )
    resp.raise_for_status()
    return resp.json()

#>>>>>>>>>>>>>>>utility
def extract_fields(obj):
    return {
        "Id": obj.get("Id"),
        "WebId": obj.get("WebId"),
        "Name": obj.get("Name"),
        "Path": obj.get("Path"),
        "Description": obj.get("Description"),
        "Type": obj.get("Type"),
        "DataReferencePlugIn": obj.get("DataReferencePlugIn"),
        "Links": obj.get("Links", {})
        }   

#>>>>>>>>>>>>>>>walk elements
def get_db_root_elements(db_webid):
    url = f"{PIWEBAPI}/assetdatabases/{db_webid}/elements"
    data = rate_limited_get(url)
    return data.get("Items") or []


def walk_elements(elem, results, depth=0):
    elem_webid = elem.get("WebId")
    elem_path = elem.get("Path")

    if not elem_webid or not elem_path:
       return
    
    logging.info(f"{'  '*depth} Walking element: {elem_path}")

    #store element
    elem_record = extract_fields(elem)
    elem_record["Attributes"] = [] #filled in
    results.append(elem_record)

    #get child elements
    child_url = f"{PIWEBAPI}/elements/{elem_webid}/elements"
    try:
        child_data = rate_limited_get(child_url)
        children = child_data.get("Items") or []
    except requests.HTTPError:
        logging.error(f"Failed to fetch child elements for {elem_path}")
        return
    
    #recurse! recurse! (sung to the tune of the cha cha shuffle "Reverse! Reverse! (Reverse, reverse) Reverse! Reverse! (Reverse, reverse)")
    for child in children:
        walk_elements(child, results, depth=depth+1) 

def get_all_elem_recur(db_webid):
    results = []
    roots = get_db_root_elements(db_webid)
    
    logging.info(f"Found {len(roots)} root elements")

    for root in roots:
        walk_elements(root, results)

    logging.info(f"Total Elements fetched: {len(results)}")
    return results

#>>>>>>>>>>>>>>>fetch attributes with multithreading

def fetch_attributes_for_elements(elem):
    elem_webid = elem.get("WebId")
    elem_path = elem.get("Path")

    if not elem_webid or not elem_path:
        logging.warning(f"Skipping element with missing path or webid: {elem}.")
        return elem_webid, []

    url = f"{PIWEBAPI}/elements/{elem_webid}/attributes"
    params = {'searchFullHierarchy': 'true', 'maxCount': 10000}

    try:
        logging.info(f"Fetching attributes for element {elem_path}")
        data = rate_limited_get(url, params=params)
        attributes = [extract_fields(a) for a in data.get("Items", [])]
        logging.info(f"Fetched {len(attributes)} attributes for element {elem_path}")
        return elem_webid, attributes

    except requests.HTTPError as e:
        logging.error(f"Failed to fetch attributes for element {elem_path}: {e}")
        return elem_webid, []

def fetch_all_attributes(elements):
    attr_map = defaultdict(list)

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(fetch_attributes_for_elements, elem): elem
            for elem in elements
        }

        for i, future in enumerate(as_completed(futures), 1):
            elem_webid, attrs = future.result()
            attr_map[elem_webid].extend(attrs)

            if i % 100 == 0:
                logging.info(f"Fetched attributes for {i}/{len(elements)} elements")

    return attr_map



#>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>get dbs
def get_dbs(server_webid):

    url = f"{PIWEBAPI}/assetservers/{server_webid}/assetdatabases"
    data = rate_limited_get(url)
    dbs = data.get("Items") or []
    result = []


    for db in dbs:
        logging.info(f"Checking DB {db.get('Name')} for target match")
        if db.get("Name") != TARGET_DB_NAME:
            logging.info(
                f"DB compare: '{db.get('Name')}' == '{TARGET_DB_NAME}' -> "
                f"{db.get('Name') == TARGET_DB_NAME}"
            )
            continue

        db_data = extract_fields(db)
        logging.info(f"Rescursively scraping ONLY TEST db {db_data['Name']})")

        target_path = fr"\\michgpi01\{TARGET_DB_NAME}\{TARGET_ELEM}"
        target_elem_obj = rate_limited_get(f"{PIWEBAPI}/elements", params={"path": target_path})

        elements = []
        walk_elements(target_elem_obj, elements)

        attr_map = fetch_all_attributes(elements)

        for elem in elements:
            elem["Attribute"] = attr_map.get(elem.get("WebId"), [])
        
        total_attrs = sum(len(e["Attributes"]) for e in elements)
        print(f"Attached {total_attrs} attributes to {len(elements)} elements")
        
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
        logging.info(f"Fetching databases for server {server_data['Name']} ({server_data['WebId']})")
        server_data["Databases"] = get_dbs(server["WebId"])
        result.append(server_data)

    return result


#output json
def scrape_af():
    """
    Scrape PI AF and return server data as a Python object
    """
    logging.info("Starting AF scrape")
    result = get_servers()
    logging.info(f"Scrape complete: {len(result)} servers found")
    return result
    
if __name__ == "__main__":

    log_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)

    logging.info("=======Starting Scrape=======")

    with open(outputfile, "w") as f:
        json.dump(scrape_af(), f, indent=2)

    logging.info("=======Scrape Completed=======")
