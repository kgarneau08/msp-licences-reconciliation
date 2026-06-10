import requests
import logging
import pyodbc
from azure.identity import DefaultAzureCredential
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

def datto_api_requests(public_key, secret_key, request_url):

    from requests.auth import HTTPBasicAuth

    auth_cred = HTTPBasicAuth(public_key, secret_key)

    try:
        response = requests.get(f"https://api.datto.com{request_url}", auth=auth_cred)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        logging.error(f"API request failed: {e}")
        return None

def get_organizations():

    public_key = os.getenv('DATTO_PUBLIC_KEY')
    secret_key = os.getenv('DATTO_SECRET_KEY')
    request_url = "/v1/saas/domains"

    logging.debug("Requestion organization list")
    data = datto_api_requests(public_key=public_key, secret_key=secret_key, request_url=request_url)
    if not data:
        logging.error("Failed to fetch organization list")
        return[]
    return data

def get_seats(org_id):

    logging.debug(f"Requesting billable seats for {org_id}")
    public_key = os.getenv('DATTO_PUBLIC_KEY')
    secret_key = os.getenv('DATTO_SECRET_KEY')
    data = datto_api_requests(public_key, secret_key, f"/v1/saas/{org_id}/seats")
    if not data:
        logging.warning(f"Failed to fetch seat details for {org_id}. Skipping")
        return []
    return data
  
def count_billable_seats(seat_list):
    
    count = 0
    for seat in seat_list:
        if seat.get('billable') == "1":
            count += 1
    return count

def database_entry_datto(license_data):
    import logging
    from datetime import datetime
    
    conn = None
    try:
        conn = get_conn()
        cursor = conn.cursor()

        def get_company_name(org_data):
            possible_keys = ['saasCustomerName', 'organizationName', 'name', 'customerName']
            
            for key in possible_keys:
                if key in org_data and org_data[key]:
                    return org_data[key]
            
            org_id = org_data.get('organizationId') or org_data.get('saasCustomerId') or 'Unknown'
            return f"Unknown_Organization_{org_id}"

        for company_data in license_data:
            company_name = get_company_name(company_data)
            snapshot_date = datetime.today().date().isoformat()
            license_count = company_data.get('billableSeatCount', 0)

            # First try to update existing record
            cursor.execute("""
                UPDATE MiscLicences
                SET license_count = ?
                WHERE vendor = ? 
                  AND company_name = ? 
                  AND license_type = ? 
                  AND snapshot_date = ?
            """, (
                license_count,
                "Datto",
                company_name,
                "SaaS", 
                snapshot_date
            ))
            
            # If no rows were updated, insert new record
            if cursor.rowcount == 0:
                cursor.execute("""
                    INSERT INTO MiscLicences 
                    (vendor, company_name, license_type, license_count, snapshot_date)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    "Datto",
                    company_name,
                    "SaaS",
                    license_count,
                    snapshot_date
                ))

        conn.commit()
        logging.info(f"Successfully processed {len(license_data)} Datto records")
        
    except Exception as e:
        logging.error(f"Database error in Datto function: {e}")
        if conn:
            conn.rollback()
        raise
    finally:
        if conn:
            conn.close()
    

def datto_report():
    
    org_list = get_organizations()
    if not org_list:
        logging.critical("Failed to fetch organizations. Exiting")
        return
    
    results = []
    org_seat_data = {}

    for org in org_list:
        org_id = org['saasCustomerId']
        org_name = org['saasCustomerName']

        seats_data = get_seats(org_id)
        org_seat_data[org_id] = seats_data

        billable_seats = count_billable_seats(seats_data)

        results.append({
            'organizationName': org_name,
            'organizationId': org_id,
            'billableSeatCount': billable_seats,
        })

    database_entry_datto(results)

    return results
    
if __name__ == "__main__":
    
    data = datto_report()

    
