import requests

try:
    response = requests.get('http://127.0.0.1:5001/admin/reports/export?format=pdf&section=complaint&period=monthly', timeout=10)
    print(f'Status: {response.status_code}')
    print(f'Content-Type: {response.headers.get("Content-Type", "None")}')
    print(f'Content-Length: {len(response.content)} bytes')
    if response.status_code == 200:
        print('Export route is working!')
    else:
        print(f'Response text: {response.text[:200]}')
except Exception as e:
    print(f'Error: {e}')