import requests
import json
import sys
from requests.exceptions import RequestException
import logging
from collections import Counter
from azure.identity import DefaultAzureCredential
import pyodbc
import struct
import os

def get_conn():
    credential = DefaultAzureCredential()
    connection_string = "Driver={ODBC Driver 18 for SQL Server};Server=tcp:sql-visiondb1.database.windows.net,1433;Database=DB-RapportLicences;Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"

    token_bytes = credential.get_token("https://database.windows.net/.default").token.encode("UTF-16-LE")
    token_struct = struct.pack(f'<I{len(token_bytes)}s', len(token_bytes), token_bytes)
    SQL_COPT_SS_ACCESS_TOKEN = 1256

    conn = pyodbc.connect(connection_string, attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct})
    return conn


def beevox_api_request(request_type):

    auth_token = os.getenv('BEEVOX_AUTH_TOKEN')

    url = f"https://client.beevox.com/api/v1.1/json/{request_type}?client_user_id=21367&auth_token={auth_token}"
    try:
        response = requests.get(url)
        return json.loads(response.text)
    
    except RequestException as e:
        logging.error(f"API request failed for {url}: {str(e)}")

def beevox_subaccount_to_name_mapping():

    response_data = beevox_api_request("get_subaccounts")
    
    # Check if the response has the expected structure
    if not response_data or 'subaccounts' not in response_data:
        logging.error("Invalid API response structure")
        return {}
    
    # Extract the subaccount details list
    subaccount_details = response_data['subaccounts']['subaccount_details']
    
    subaccount_to_name = {
        org['client_subaccount_id']: org['friendly_name']
        for org in subaccount_details  
    }
    return subaccount_to_name

def get_fax():

    response = beevox_api_request("get_fax_profiles")
    fax_profiles = response['fax_profiles']['fax_profile_details']
    subaccount_id = [profile['client_subaccount_id'] for profile in fax_profiles]
    profile_count = Counter(subaccount_id)
    return profile_count

def get_dids():

    response = beevox_api_request("get_dids")
    dids = response['dids']['did_details']
    subaccount_id = [did['client_subaccount_id'] for did in dids]
    did_count = Counter(subaccount_id)
    return did_count

def get_e911():

    response = beevox_api_request("get_e911")
    e911_data = response['client_endpoints']['client_endpoint_details']
    subaccount_id = [e911['client_subaccount_id'] for e911 in e911_data]
    e911_count = Counter(subaccount_id)
    return e911_count   

def database_entry_beevox(records):

    
    conn = None
    try:
        conn = get_conn()
        cursor = conn.cursor()

        for record in records:

            update_sql = """
            UPDATE beevox_services 
            SET fax = ?, did = ?, e911 = ?
            WHERE vendor = ? AND company_name = ? AND snapshot_date = ?
            """
            
            cursor.execute(update_sql, (
                record['fax'], record['did'], record['e911'],
                record['vendor'], record['company_name'], record['snapshot_date']
            ))
            

            if cursor.rowcount == 0:
                insert_sql = """
                INSERT INTO beevox_services 
                (vendor, company_name, fax, did, e911, snapshot_date)
                VALUES (?, ?, ?, ?, ?, ?)
                """
                
                cursor.execute(insert_sql, (
                    record['vendor'], record['company_name'], record['fax'], 
                    record['did'], record['e911'], record['snapshot_date']
                ))

        conn.commit()
        logging.info(f"Successfully processed {len(records)} records into beevox_services")
        
    except Exception as e:
        logging.error(f"Database error: {e}")
        if conn:
            conn.rollback()
        raise
    finally:
        if conn:
            conn.close()

def beevox_report():

    subaccount_to_name = beevox_subaccount_to_name_mapping()
    
    try:
        logging.debug("Making requests to the Beevox API")
        fax_count = get_fax()
        did_count = get_dids()
        e911_count = get_e911()
    except Exception as e:
        logging.error(f"Failed to make requests: {e}")
        sys.exit(1)

    from datetime import date
    today = date.today().isoformat()

    services_data = []

    all_subaccount_services = set(fax_count.keys()) | set(did_count.keys()) | set(e911_count.keys())

    for subaccount_id in all_subaccount_services:
        record = {
            'vendor': 'Beevox',
            'company_name': subaccount_to_name.get(subaccount_id, f"Unknown (ID: {subaccount_id})"),
            'fax': fax_count.get(subaccount_id, 0),
            'did': did_count.get(subaccount_id, 0),
            'e911': e911_count.get(subaccount_id, 0),
            'snapshot_date' : today
        }
        services_data.append(record)

    database_entry_beevox(services_data)


if __name__ == "__main__":
    beevox_report()