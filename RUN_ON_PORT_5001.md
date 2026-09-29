# How to Run NEMSU CCMS on Port 5001

## Quick Start (Recommended)

### Method 1: Python Direct (Easiest)
```bash
cd "c:\Users\Asus\PycharmProjects\Nemsu _CCMS"
python app.py
```

### Method 2: Using virtual environment
```bash
cd "c:\Users\Asus\PycharmProjects\Nemsu _CCMS"

# Create virtual environment (first time only)
python -m venv ccms_env

# Activate virtual environment
ccms_env\Scripts\activate

# Install dependencies (first time only)
pip install -r requirements.txt

# Run the app
python app.py
```

### Method 3: Using Flask CLI
```bash
cd "c:\Users\Asus\PycharmProjects\Nemsu _CCMS"

# Set Flask environment variable
set FLASK_APP=app.py

# Run with Flask CLI
flask run --host=0.0.0.0 --port=5001
```

## Windows-Specific Instructions

### Method 4: Command Prompt (cmd)
```cmd
# Navigate to project directory
cd "c:\Users\Asus\PycharmProjects\Nemsu _CCMS"

# Run the application
python app.py
```

### Method 5: PowerShell
```powershell
# Navigate to project directory
Set-Location "c:\Users\Asus\PycharmProjects\Nemsu _CCMS"

# Run the application
python app.py
```

### Method 6: Run with specific Python version
```cmd
# If you have multiple Python versions
py -3.11 app.py
# or
py -3.12 app.py
```

## Advanced Options

### Method 7: Custom Host and Port
```python
# Edit app.py last line to:
# app.run(debug=True, host='0.0.0.0', port=5001)

# Then run with custom settings:
python app.py --host=192.168.1.100 --port=5001
```

### Method 8: Background Service
```python
# Run in background (Windows)
start /B python app.py

# Keep the process running, server accessible
# To stop: Ctrl+C in terminal or close command prompt
```

## Troubleshooting

### Port Already in Use
```cmd
# Find what's using port 5001
netstat -ano | findstr :5001

# Kill the process (replace PID)
taskkill /PID [PROCESS_ID] /F

# Or use different port
python app.py --port=5002
```

### Firewall Issues (Windows)
```cmd
# Check Windows Firewall
netsh advfirewall firewall show rule name="Python Port 5001"

# Add firewall rule (run as Administrator)
netsh advfirewall firewall add rule name="Python Port 5001" dir=in action=allow protocol=TCP localport=5001

# Check if port is open
netsh advfirewall firewall show rule name="Python Port 5001"
```

### Network Configuration Check
```cmd
# Check your IP address
ipconfig
# Look for "IPv4 Address" under your active network adapter

# Test local connection
curl http://localhost:5001
# or
telnet localhost 5001
```

## IDE Integration

### Method 9: PyCharm
1. **Open app.py** in PyCharm
2. **Right-click** on the file
3. **Select "Run 'app'"**
4. **Configure** run/debug settings if needed
5. **Click the green play button** to start

### Method 10: VS Code
```bash
# Install Python extension for VS Code first
code --install-extension ms-python.python

# Open folder in VS Code
code "c:\Users\Asus\PycharmProjects\Nemsu _CCMS"

# Use integrated terminal (Ctrl+`)
# Run: python app.py
```

## Production Considerations

### Method 11: Production Server
```bash
# For production, use a proper WSGI server
pip install gunicorn

# Run with Gunicorn
gunicorn --bind 0.0.0.0:5001 app:app

# Or with Waitress
pip install waitress
waitress-serve --host=0.0.0.0 --port=5001 app:app
```

## Quick Verification

### Test Server is Running
1. **Check terminal**: Should show network configuration output
2. **Open browser**: Navigate to `http://localhost:5001`
3. **Check logs**: Look for "Starting NEMSU CCMS" message
4. **Mobile test**: Use phone on same WiFi to access `http://[YOUR_IP]:5001`

## Common Issues & Solutions

| Issue | Solution |
|--------|----------|
| "Port already in use" | Change port: `python app.py --port=5002` |
| "Permission denied" | Run as Administrator or check firewall |
| "Module not found" | Install dependencies: `pip install -r requirements.txt` |
| "Address already in use" | Kill process: `taskkill /IM python.exe /F` |

## Tips

1. **First time setup**: Run `pip install -r requirements.txt` before starting
2. **Virtual environment**: Recommended for development to avoid system conflicts
3. **Port selection**: Use any port from 5000-65535 if 5001 is busy
4. **Background mode**: Add `&` to run in background on Windows
5. **Debug mode**: Keep `debug=True` for development, change to `False` for production

## Server URLs Once Running

- **Local access**: http://localhost:5001
- **Network access**: http://[YOUR_COMPUTER_IP]:5001
- **Mobile access**: http://[YOUR_PHONE_WIFI_IP]:5001 (when on same network)

The application will automatically display your network configuration and available IP addresses when started.
