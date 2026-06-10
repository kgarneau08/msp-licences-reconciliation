import requests
import json
import sys
import logging
import os
from collections import Counter
from oauthlib.oauth2 import BackendApplicationClient
from requests_oauthlib import OAuth2Session
from requests.exceptions import RequestException
from json.decoder import JSONDecodeError
from datetime import datetime, date
from dotenv import load_dotenv
import pyodbc
from azure.identity import DefaultAzureCredential
import struct

load_dotenv()

def get_conn():
    credential = DefaultAzureCredential()
    connection_string = "Driver={ODBC Driver 18 for SQL Server};Server=tcp:sql-visiondb1.database.windows.net,1433;Database=DB-RapportLicences;Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"

    token_bytes = credential.get_token("https://database.windows.net/.default").token.encode("UTF-16-LE")
    token_struct = struct.pack(f'<I{len(token_bytes)}s', len(token_bytes), token_bytes)
    SQL_COPT_SS_ACCESS_TOKEN = 1256

    conn = pyodbc.connect(connection_string, attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct})
    return conn

def authenticate(client_id, client_secret):
    try:
        logging.debug("Initializing OAuth2 client")
        client = BackendApplicationClient(client_id=client_id)
        oauth = OAuth2Session(client=client, scope='monitoring')
        
        token = oauth.fetch_token(
            token_url='https://ca.ninjarmm.com/ws/oauth/token',
            client_id=client_id,
            client_secret=client_secret,
            scope='monitoring'
        )
        
        if 'access_token' not in token:
            logging.error("No access token in response")
            raise ValueError("Authentication failed")
            
        logging.debug("Successfully authenticated")
        return {
            'authorization': f'Bearer {token["access_token"]}',
            'content-type': 'application/json',
            'host': 'ca.ninjarmm.com'
        }
        
    except Exception as e:
        logging.critical(f"Authentication failed: {str(e)}", exc_info=True)
        raise

def api_request(url, headers):
    try:
        logging.debug(f"Making request to {url}")
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        return json.loads(response.text)
        
    except RequestException as e:
        logging.error(f"API request failed for {url}: {str(e)}")
        return None
    except JSONDecodeError as e:
        logging.error(f"Invalid JSON response from {url}: {str(e)}")
        return None

def database_entry_ninjarmm(license_data):
    with get_conn() as conn:
        cursor = conn.cursor()
        
        snapshot_date = date.today().isoformat()

        for company, count in license_data.items():
            cursor.execute("""
                MERGE MiscLicences AS target
                USING (VALUES (?, ?, ?, ?, ?)) AS source (vendor, company_name, license_type, license_count, snapshot_date)
                ON target.vendor = source.vendor 
                   AND target.company_name = source.company_name 
                   AND target.license_type = source.license_type
                   AND target.snapshot_date = source.snapshot_date
                WHEN MATCHED THEN
                    UPDATE SET license_count = source.license_count, snapshot_date = source.snapshot_date
                WHEN NOT MATCHED THEN
                    INSERT (vendor, company_name, license_type, license_count, snapshot_date)
                    VALUES (source.vendor, source.company_name, source.license_type, source.license_count, source.snapshot_date);
            """, (
                "NinjaOne",
                company,
                "RMM",
                count,
                snapshot_date
            ))

        conn.commit()

def ninja_report():
    try:
        # Get credentials from environment variables
        client_id = os.getenv('NINJA_CLIENT_ID')
        client_secret = os.getenv('NINJA_CLIENT_SECRET')
        
        if not client_id or not client_secret:
            logging.error("NINJA_CLIENT_ID or NINJA_CLIENT_SECRET environment variables not set")
            sys.exit(1)

        # Authentication
        try:
            headers = authenticate(client_id=client_id, client_secret=client_secret)
        except Exception:
            sys.exit(1)

        device_list = api_request('https://ca.ninjarmm.com/v2/devices', headers)
        if not device_list:
            sys.exit(1)

        org_list = api_request('https://ca.ninjarmm.com/v2/organizations', headers)
        if not org_list:
            sys.exit(1)

        try:
            org_ids = [device['organizationId'] for device in device_list]
            device_counts = Counter(org_ids)
            
            org_id_to_name = {
                org['id']: org['name']
                for org in org_list
            }
            
            final_count = {
                org_id_to_name.get(org_id, f"Unknown (ID: {org_id})"): count
                for org_id, count in device_counts.items()
                if count > 1
            }

        except KeyError as e:
            logging.error(f"Missing expected data field: {str(e)}")
            sys.exit(1)

        try:
            database_entry_ninjarmm(final_count)
        except Exception as e:
            logging.critical(f"Database error: {str(e)}", exc_info=True)
            sys.exit(1)
            
    except Exception as e:
        logging.critical(f"Unexpected error: {str(e)}", exc_info=True)
        sys.exit(1)

if __name__ == "__main__":
    ninja_report()