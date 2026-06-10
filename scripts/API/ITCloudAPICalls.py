import jwt
import datetime
from requests import get
from azure.identity import DefaultAzureCredential
import pyodbc
import struct
from datetime import date
import os
import base64

integration_code = '8369cef0-e4ef-49c2-9256-d2127f06b658'

def get_conn():
    credential = DefaultAzureCredential()
    connection_string = "Driver={ODBC Driver 18 for SQL Server};Server=tcp:sql-visiondb1.database.windows.net,1433;Database=DB-RapportLicences;Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"

    token_bytes = credential.get_token("https://database.windows.net/.default").token.encode("UTF-16-LE")
    token_struct = struct.pack(f'<I{len(token_bytes)}s', len(token_bytes), token_bytes)
    SQL_COPT_SS_ACCESS_TOKEN = 1256

    conn = pyodbc.connect(connection_string, attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct})
    return conn

def generate_jwt(integration_code):
    private_key_b64 = os.getenv('ITCLOUD_PRIVATE_KEY')
    
    if not private_key_b64:
        raise ValueError("ITCLOUD_PRIVATE_KEY environment variable is not set")
    
    # Decode the base64 key
    try:
        private_key = base64.b64decode(private_key_b64).decode('utf-8')
    except Exception as e:
        raise ValueError(f"Failed to decode private key: {e}")

    current_time = datetime.datetime.now(datetime.timezone.utc)
    exp_time = current_time + datetime.timedelta(minutes=10)
    payload = {
        'iss': integration_code,
        'aud': 'https://zone.itcloud.ca/api/partner',
        'iat': int(current_time.timestamp()),
        'exp': exp_time,
        'scope': 'report.read'
    }
    token = jwt.encode(payload, private_key, algorithm='RS256')
    return token

def make_api_request(jwt_token, api_url):
    headers = {
        'Authorization': f'Bearer {jwt_token}',
        'Content-Type': 'application/json',
        'accept-version':'1'
    }
    response = get(api_url, headers=headers)
    if response.status_code == 200:
        return response.json()
    else:
        return {'status_code': response.status_code, 'error': response.text}

def get_report(jwt_token):

    headers = {
        'Authorization': f'Bearer {jwt_token}',
        'Content-Type': 'application/json',
        'accept-version':'1'
    }

    response = get('https://zone.itcloud.ca/api/partner/services-report', headers=headers)
    if response.status_code == 200:
        return response.json()
    else:
        return {'status_code': response.status_code, 'error': response.text}
    
def get_O365(report):
    
    office365_items = [
        item for item in report.get('items', [])
        if item.get('productGroup') == 'Microsoft 365 New Commerce'
    ]
    
    result = [
        (item['clientCompany'], item['product'], item['quantity'])
        for item in office365_items
        if item.get('clientCompany') and item.get('product') and item.get('quantity', 0) > 0
    ]
    
    return result

def get_bitdefender(report):

    bitdefender_items = [
        item for item in report.get('items', [])
        if item.get('productGroup') == 'Bitdefender'
    ]

    result = [
        (item['clientCompany'], item['product'], item['quantity'])
        for item in bitdefender_items
        if item.get('clientCompany') and item.get('product') and item.get('quantity', 0) > 0
    ]

    return result

def get_backupenligne(report):

    backupenligne_items = [
        item for item in report.get('items', [])
        if item.get('productGroup') == 'BackupEnLigne'
    ]

    result = [
        (item['clientCompany'], item['product'], item['quantity'])
        for item in backupenligne_items
        if item.get('clientCompany') and item.get('product') and item.get('quantity', 0) > 0
    ]

    return result

def process_data(data):

    with get_conn() as conn:
        cursor = conn.cursor()
        
        snapshot_date = date.today().isoformat()

        cursor.execute(f"DELETE FROM ITCloud WHERE snapshot_date = ?", snapshot_date)

        aggregated_data = {}
        
        for item in data['items']:
            company_name = item.get('clientCompany')
            product_group = item.get('productGroup')
            product = item.get('product')
            
            if company_name and product:
                key = (company_name, product_group, product)
                
                if key not in aggregated_data:
                    aggregated_data[key] = {
                        'company_name': company_name,
                        'product_group': product_group,
                        'product': product,
                        'quantity': 0,
                        'total_cost': 0,
                        'commitment_end': item.get('commitmentEndDate')
                    }
                
                aggregated_data[key]['quantity'] += item.get('quantity', 0)
                aggregated_data[key]['total_cost'] += item.get('amount', 0)
                
                current_commitment = aggregated_data[key]['commitment_end']
                new_commitment = item.get('commitmentEndDate')
                if new_commitment and (not current_commitment or new_commitment > current_commitment):
                    aggregated_data[key]['commitment_end'] = new_commitment

        for key, data in aggregated_data.items():
            cursor.execute(f"""
                INSERT INTO ITCloud
                (company_name, product_group, product, quantity, total_cost, commitment_end, snapshot_date)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                data['company_name'],
                data['product_group'],
                data['product'],
                data['quantity'],
                data['total_cost'],
                data['commitment_end'],
                snapshot_date
            ))

        conn.commit()

def itcloud_report():

    jwt_token = generate_jwt('8369cef0-e4ef-49c2-9256-d2127f06b658')
    data = get_report(jwt_token)
    
    process_data(data)

if __name__ == "__main__":

    itcloud_report()
    