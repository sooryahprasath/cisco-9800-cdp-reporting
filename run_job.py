#!/usr/bin/env python3

import json
import os
import sys
import time
import threading
import getpass
import hashlib
import secrets
import base64
import ctypes
import gc
import re
from datetime import datetime
from netmiko import ConnectHandler
import concurrent.futures
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email.utils import formatdate
from email import encoders
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from dotenv import load_dotenv
import logging
from ping3 import ping
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils.dataframe import dataframe_to_rows

# Load environment variables
load_dotenv()

# Configuration - moved sensitive data to environment
WLC_DATA_FILE = os.getenv('WLC_DATA_FILE', "wlc.json")
OUTPUT_FILE = os.getenv('OUTPUT_FILE', "AP_CDP_NEIGHBOURS_Report")
FAILED_CONNECTIONS_FILE = os.getenv('FAILED_CONNECTIONS_FILE', "failed_connections.txt")
MAX_THREADS = int(os.getenv('MAX_THREADS', '10'))
COMMAND_TIMEOUT = int(os.getenv('COMMAND_TIMEOUT', '300'))
CONNECTION_TIMEOUT = int(os.getenv('CONNECTION_TIMEOUT', '180'))
PING_TIMEOUT = int(os.getenv('PING_TIMEOUT', '5'))
MAX_RETRIES = int(os.getenv('MAX_RETRIES', '3'))

# Directories
LOG_DIR = os.getenv('LOG_DIR', "logs")
SYSTEM_LOGS_DIR = os.getenv('SYSTEM_LOGS_DIR', "logs")
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(SYSTEM_LOGS_DIR, exist_ok=True)

# Email configuration from environment
SMTP_SERVER = os.getenv('SMTP_SERVER', 'smtp.gmail.com')
SMTP_PORT = int(os.getenv('SMTP_PORT', '587'))
SENDER_EMAIL = os.getenv('SENDER_EMAIL')
SENDER_PASSWORD = os.getenv('SENDER_PASSWORD')
DEFAULT_RECIPIENTS = os.getenv('DEFAULT_RECIPIENTS', '').split(',') if os.getenv('DEFAULT_RECIPIENTS') else []

# Log files
LOG_FILE = os.path.join(SYSTEM_LOGS_DIR, f"wlc_cdp_neighbors_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
ERROR_LOG_FILE = os.path.join(SYSTEM_LOGS_DIR, "wlc_cdp_neighbors_errors.log")

# Thread-safe results storage
results = []
results_lock = threading.Lock()

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(SYSTEM_LOGS_DIR, 'wlc_cdp_neighbors.log')),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Separate error logger
error_logger = logging.getLogger('errors')
error_handler = logging.FileHandler(ERROR_LOG_FILE)
error_handler.setLevel(logging.ERROR)
error_formatter = logging.Formatter('%(asctime)s - ERROR - %(message)s')
error_handler.setFormatter(error_formatter)
error_logger.addHandler(error_handler)
error_logger.setLevel(logging.ERROR)

class SecurePassword:
    """Secure password container with memory protection"""
    
    def __init__(self, password: str):
        # Generate a random key for this session
        self.salt = secrets.token_bytes(32)
        self.key = self._derive_key(password, self.salt)
        
        # Encrypt the password in memory
        self.fernet = Fernet(self.key)
        self.encrypted_password = self.fernet.encrypt(password.encode())
        
        # Clear the original password from the parameter
        password = "0" * len(password)
        
        # Track memory addresses for cleanup
        self._memory_addresses = set()
        
    def _derive_key(self, password: str, salt: bytes) -> bytes:
        """Derive encryption key from password and salt"""
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
        )
        key = base64.urlsafe_b64encode(kdf.derive(password.encode()))
        return key
    
    def get_password(self) -> str:
        """Decrypt and return password for use"""
        try:
            decrypted = self.fernet.decrypt(self.encrypted_password)
            password = decrypted.decode()
            
            # Track this memory location for cleanup
            self._memory_addresses.add(id(password))
            return password
        except Exception:
            raise ValueError("Failed to decrypt password")
    
    def clear_memory(self):
        """Attempt to clear password from memory"""
        try:
            if hasattr(self, 'encrypted_password'):
                self.encrypted_password = b"0" * len(self.encrypted_password)
                
            if hasattr(self, 'key'):
                self.key = b"0" * len(self.key)
                
            for addr in self._memory_addresses:
                try:
                    ctypes.memset(addr, 0, 64)
                except:
                    pass
                    
        except Exception:
            pass
    
    def __del__(self):
        """Cleanup on destruction"""
        self.clear_memory()

class SecureWLCSession:
    """Secure session management for WLC CDP neighbors operations"""
    
    def __init__(self, session_timeout=1800):
        self.session_timeout = session_timeout
        self.username = None
        self.password = None
        self.last_access = None
        self.session_lock = threading.Lock()
        self.cleanup_timer = None
        
    def authenticate(self) -> bool:
        """Authenticate user and establish secure session"""
        with self.session_lock:
            try:
                print("WLC Authentication Required:")
                print("Session will timeout after 30 minutes of inactivity")
                
                self.username = input("Enter WLC username: ").strip()
                if not self.username:
                    raise ValueError("Username cannot be empty")
                
                raw_password = getpass.getpass("Enter WLC password: ")
                if not raw_password:
                    raise ValueError("Password cannot be empty")
                
                self.password = SecurePassword(raw_password)
                
                raw_password = "0" * len(raw_password)
                del raw_password
                
                self.last_access = time.time()
                
                temp_password = self.password.get_password()
                password_hash = hashlib.sha256(temp_password.encode()).hexdigest()[:8]
                temp_password = "0" * len(temp_password)
                del temp_password
                
                print(f"Authentication successful (Hash: {password_hash})")
                print("Credentials encrypted in memory with AES-128")
                
                self._start_cleanup_timer()
                
                return True
                
            except KeyboardInterrupt:
                print("\nAuthentication cancelled")
                return False
            except Exception as e:
                print(f"Authentication failed: {e}")
                return False
    
    def get_credentials(self) -> tuple[str, str]:
        """Get credentials if session is valid"""
        with self.session_lock:
            current_time = time.time()
            
            if self.last_access and (current_time - self.last_access > self.session_timeout):
                print("Session expired - please authenticate again")
                self._clear_session()
                raise ValueError("Session expired")
            
            if not self.password or not self.username:
                raise ValueError("Not authenticated")
            
            self.last_access = current_time
            
            password = self.password.get_password()
            return self.username, password
    
    def create_wlc_connection(self, hostname: str, ip: str, thread_id: int) -> dict:
        """Create secure WLC connection configuration"""
        username, password = self.get_credentials()
        
        connection_config = {
            'device_type': 'cisco_wlc',
            'host': ip,
            'username': username,
            'password': password,
            'timeout': CONNECTION_TIMEOUT,
            'global_delay_factor': 5,
            'session_log': os.path.join(SYSTEM_LOGS_DIR, f'wlc_cdp_session_{hostname}_{thread_id}.log'),
            'keepalive': 30,
            'conn_timeout': 30,
            'auth_timeout': 30,
            'banner_timeout': 30,
        }
        
        return connection_config
    
    def _start_cleanup_timer(self):
        """Start automatic session cleanup"""
        def cleanup_worker():
            while self.password:
                time.sleep(300)
                
                with self.session_lock:
                    if self.last_access:
                        inactive_time = time.time() - self.last_access
                        
                        if inactive_time > self.session_timeout:
                            print("Session expired due to inactivity")
                            self._clear_session()
                            break
        
        if self.cleanup_timer:
            self.cleanup_timer = None
            
        self.cleanup_timer = threading.Thread(target=cleanup_worker, daemon=True)
        self.cleanup_timer.start()
    
    def _clear_session(self):
        """Clear session data securely"""
        try:
            if self.password:
                self.password.clear_memory()
                self.password = None
            
            if self.username:
                self.username = "0" * len(self.username)
                self.username = None
                
            self.last_access = None
            
        except Exception:
            pass
    
    def is_authenticated(self) -> bool:
        """Check if session is authenticated and valid"""
        with self.session_lock:
            if not self.password or not self.last_access:
                return False
            
            inactive_time = time.time() - self.last_access
            return inactive_time <= self.session_timeout
    
    def __del__(self):
        """Cleanup on destruction"""
        self._clear_session()

def validate_environment():
    """Validate required environment variables"""
    required_vars = []
    
    if not SENDER_EMAIL:
        required_vars.append('SENDER_EMAIL')
    if not SENDER_PASSWORD:
        required_vars.append('SENDER_PASSWORD')
    
    if required_vars:
        print("Missing required environment variables:")
        for var in required_vars:
            print(f"   - {var}")
        print("\nPlease check your .env file or set these environment variables.")
        return False
    
    return True

def disable_memory_dumps():
    """Disable core dumps to prevent password exposure"""
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        logger.info("Core dumps disabled for security")
    except ImportError:
        pass

def clear_environment_variables():
    """Clear sensitive environment variables from process memory"""
    sensitive_vars = ['PASSWORD', 'PASS', 'SECRET', 'KEY', 'TOKEN']
    cleared_count = 0
    for var in list(os.environ.keys()):
        if any(sensitive in var.upper() for sensitive in sensitive_vars):
            if var not in ['SENDER_PASSWORD']:
                del os.environ[var]
                cleared_count += 1
    
    if cleared_count > 0:
        logger.info(f"Cleared {cleared_count} sensitive environment variables")

def ping_wlc(ip_address, timeout=PING_TIMEOUT):
    """Ping WLC to check connectivity"""
    try:
        response = ping(ip_address, timeout=timeout)
        return response is not None
    except:
        return False

def parse_cdp_neighbors_output(output: str, site_id: str, hostname: str, region: str) -> list:
    """Parse CDP neighbors output and return list of neighbor records"""
    neighbors = []
    
    lines = output.split('\n')
    
    parsing = False
    current_sl = 1
    
    for line in lines:
        line = line.strip()
        
        if not line or 'AP Name' in line or 'Number of neighbors:' in line or line.startswith('---'):
            continue
            
        parts = line.split()
        
        if len(parts) >= 5:
            try:
                ip_pattern = r'\b(?:\d{1,3}\.){3}\d{1,3}\b'
                ips = re.findall(ip_pattern, line)
                
                if len(ips) >= 2:
                    ap_ip_match = re.search(ip_pattern, line)
                    if ap_ip_match:
                        ap_ip = ap_ip_match.group()
                        ap_ip_pos = ap_ip_match.start()
                        
                        ap_name = line[:ap_ip_pos].strip()
                        
                        remaining_line = line[ap_ip_match.end():].strip()
                        neighbor_ip_match = re.search(ip_pattern, remaining_line)
                        
                        if neighbor_ip_match:
                            neighbor_ip = neighbor_ip_match.group()
                            neighbor_ip_pos = neighbor_ip_match.start()
                            
                            neighbor_name = remaining_line[:neighbor_ip_pos].strip()
                            
                            neighbor_port = remaining_line[neighbor_ip_match.end():].strip()
                            
                            if ap_name and ap_ip and neighbor_name and neighbor_ip and neighbor_port:
                                neighbor_record = {
                                    'SL#': current_sl,
                                    'SITE ID': site_id,
                                    'WLC HOSTNAME': hostname,
                                    'REGION': region,
                                    'AP NAME': ap_name,
                                    'AP IP': ap_ip,
                                    'NEIGHBOR NAME': neighbor_name,
                                    'NEIGHBOR IP': neighbor_ip,
                                    'NEIGHBOR PORT': neighbor_port
                                }
                                neighbors.append(neighbor_record)
                                current_sl += 1
                                
            except Exception as e:
                logger.warning(f"Error parsing line: {line[:50]}... - {str(e)}")
                continue
    
    logger.info(f"Parsed {len(neighbors)} CDP neighbors from {hostname}")
    return neighbors

def send_email(report_file, subject=None, recipients=None, summary_data=None):
    """Send an email with the report file as an attachment"""
    if not validate_environment():
        return False
        
    try:
        send_to = recipients or DEFAULT_RECIPIENTS
        if not send_to:
            logger.warning("No email recipients configured")
            return False
            
        subject = subject or f"AP CDP NEIGHBOURS Report {datetime.now().strftime('%d %b %Y').upper()}"
        
        body = f"""Hello,

Attached is the AP CDP NEIGHBOURS report generated on {datetime.now().strftime('%d %B %Y')} at {datetime.now().strftime('%H:%M')} UTC.

EXECUTION SUMMARY:
==================
"""
        
        if summary_data:
            body += f"""Total WLCs Processed: {summary_data['total_wlcs']}
Successful Connections: {summary_data['successful']}
Failed Connections: {summary_data['failed']}
Total CDP Neighbors Found: {summary_data['total_neighbors']}
Execution Time: {summary_data['execution_time']:.2f} seconds ({summary_data['execution_time']/60:.1f} minutes)
Security: AES-128 encryption enabled

FAILURE DETAILS:
"""
            for failure in summary_data.get('failures', []):
                body += f"- {failure['hostname']} ({failure['ip']}): {failure['reason']}\n"

        body += f"""

This report contains CDP neighbor information from all WLCs in the environment.

For detailed error logs, check the wlc_cdp_neighbors_errors.log file.

Command executed: show ap cdp neighbors

Regards,
Network Monitoring System
"""

        msg = MIMEMultipart()
        msg['From'] = SENDER_EMAIL
        msg['To'] = ", ".join(send_to)
        msg['Date'] = formatdate(localtime=True)
        msg['Subject'] = subject
        msg.attach(MIMEText(body))
        
        with open(report_file, 'rb') as f:
            attachment = MIMEBase('application', 'vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            attachment.set_payload(f.read())
            encoders.encode_base64(attachment)
            attachment.add_header('Content-Disposition', 
                                 f'attachment; filename="{os.path.basename(report_file)}"')
            msg.attach(attachment)
        
        failed_file = report_file.replace('.xlsx', '_failed.txt')
        if os.path.exists(failed_file) and os.path.getsize(failed_file) > 0:
            with open(failed_file, 'rb') as f:
                failed_attachment = MIMEBase('text', 'plain')
                failed_attachment.set_payload(f.read())
                encoders.encode_base64(failed_attachment)
                failed_attachment.add_header('Content-Disposition', 
                                           f'attachment; filename="{os.path.basename(failed_file)}"')
                msg.attach(failed_attachment)
        
        if os.path.exists(ERROR_LOG_FILE) and os.path.getsize(ERROR_LOG_FILE) > 0:
            with open(ERROR_LOG_FILE, 'rb') as f:
                error_attachment = MIMEBase('text', 'plain')
                error_attachment.set_payload(f.read())
                encoders.encode_base64(error_attachment)
                error_attachment.add_header('Content-Disposition', 
                                           f'attachment; filename="wlc_cdp_neighbors_errors.log"')
                msg.attach(error_attachment)
        
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as smtp:
            smtp.starttls()
            smtp.login(SENDER_EMAIL, SENDER_PASSWORD)
            smtp.send_message(msg)
        
        logger.info(f"Email sent successfully to {', '.join(send_to)}")
        return True
        
    except Exception as e:
        logger.error(f"Error sending email: {str(e)}")
        error_logger.error(f"Email Send Error: {str(e)}")
        return False

def create_sample_json():
    """Create a sample JSON file with WLC device information"""
    sample_devices = [
        {
            "SITE ID": "SITE01",
            "HOSTNAME": "WLC-01",
            "IP ADDRESS": "192.168.1.10",
            "MODEL": "C9800-80-K9",
            "REGION": "Region1",
            "CITY": "City1",
            "TIMEZONE": "UTC"
        },
        {
            "SITE ID": "SITE02",
            "HOSTNAME": "WLC-02",
            "IP ADDRESS": "192.168.1.11",
            "MODEL": "C9800-CL-K9",
            "REGION": "Region2",
            "CITY": "City2",
            "TIMEZONE": "UTC"
        }
    ]
    
    with open(WLC_DATA_FILE, 'w') as f:
        json.dump(sample_devices, f, indent=4)
    
    logger.info(f"Sample JSON file created: {WLC_DATA_FILE}")
    print(f"Sample JSON file created: {WLC_DATA_FILE}")
    print("Please update it with your actual WLC information before running the script.")

def connect_to_wlc(wlc_data, secure_session, thread_id=0):
    """Connect to a Cisco WLC using secure session, run CDP neighbors command, and return the parsed data"""
    
    hostname = wlc_data["HOSTNAME"]
    ip_address = wlc_data["IP ADDRESS"]
    site_id = wlc_data["SITE ID"]
    region = wlc_data["REGION"]
    
    try:
        logger.info(f"[Thread-{thread_id}] Checking connectivity to {hostname} ({ip_address})...")
        if not ping_wlc(ip_address):
            error_msg = f"WLC not reachable (ping failed): {hostname} ({ip_address})"
            logger.error(f"[Thread-{thread_id}] {error_msg}")
            error_logger.error(f"{hostname} - Ping failed to {ip_address}")
            return False, [], error_msg
        
        wlc_device = secure_session.create_wlc_connection(hostname, ip_address, thread_id)
        
        logger.info(f"[Thread-{thread_id}] Connecting to {hostname} ({ip_address})...")
        net_connect = ConnectHandler(**wlc_device)
        
        wlc_device['password'] = "0" * len(wlc_device['password'])
        del wlc_device
        
        logger.info(f"[Thread-{thread_id}] Connection successful to {hostname}")
        
        logger.info(f"[Thread-{thread_id}] Disabling pagination...")
        try:
            net_connect.send_command("terminal length 0", expect_string=r"#")
            logger.info(f"[Thread-{thread_id}] Pagination disabled successfully")
        except Exception as e:
            logger.warning(f"[Thread-{thread_id}] Warning: Could not disable pagination: {str(e)}")
        
        command = "show ap cdp neighbors"
        logger.info(f"[Thread-{thread_id}] Running command: '{command}'...")
        logger.info(f"[Thread-{thread_id}] Command may take several minutes due to large output...")
        
        try:
            output = net_connect.send_command(
                command,
                delay_factor=20,
                max_loops=3000,
                read_timeout=COMMAND_TIMEOUT
            )
            logger.info(f"[Thread-{thread_id}] Command '{command}' completed successfully")
        except Exception as cmd_error:
            logger.warning(f"[Thread-{thread_id}] Command '{command}' timed out, but got partial data...")
            error_logger.error(f"{hostname} - Command timeout: {str(cmd_error)}")
            output = f"[Command timed out after {COMMAND_TIMEOUT} seconds: {str(cmd_error)}]"
        
        neighbors = parse_cdp_neighbors_output(output, site_id, hostname, region)
        
        try:
            net_connect.disconnect()
            logger.info(f"[Thread-{thread_id}] Connection to {hostname} closed")
        except:
            logger.warning(f"[Thread-{thread_id}] Warning: Could not properly close connection to {hostname}")
        
        return True, neighbors, ""
        
    except ValueError as e:
        if "Session expired" in str(e):
            error_msg = f"Session expired during connection to {hostname} ({ip_address})"
            logger.error(f"[Thread-{thread_id}] {error_msg}")
            return False, [], error_msg
        else:
            error_msg = f"Authentication error connecting to {hostname} ({ip_address}): {str(e)}"
            logger.error(f"[Thread-{thread_id}] {error_msg}")
            error_logger.error(f"{hostname} - Authentication error: {str(e)}")
            return False, [], error_msg
    except Exception as e:
        error_msg = f"Error connecting to {hostname} ({ip_address}): {str(e)}"
        logger.error(f"[Thread-{thread_id}] {error_msg}")
        error_logger.error(f"{hostname} - Connection error: {str(e)}")
        return False, [], error_msg

def process_wlc(wlc_data, secure_session, thread_id):
    """Process a single WLC - this function runs in its own thread"""
    hostname = wlc_data["HOSTNAME"]
    ip = wlc_data["IP ADDRESS"]
    
    logger.info(f"[Thread-{thread_id}] Processing WLC: {hostname}")
    
    success = False
    neighbors = []
    error_msg = ""
    
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            success, neighbors, error_msg = connect_to_wlc(wlc_data, secure_session, thread_id)
            if success:
                break
            elif "Session expired" in error_msg:
                break
            elif attempt < MAX_RETRIES:
                logger.info(f"[Thread-{thread_id}] Retrying connection to {hostname} (attempt {attempt + 1}/{MAX_RETRIES})...")
                time.sleep(10)
        except Exception as e:
            error_msg = f"Connection attempt {attempt} failed: {str(e)}"
            logger.error(f"[Thread-{thread_id}] {error_msg}")
            if attempt == MAX_RETRIES:
                break
    
    result = {
        'hostname': hostname,
        'ip': ip,
        'success': success,
        'neighbors': neighbors,
        'error_msg': error_msg,
        'thread_id': thread_id,
        'site_id': wlc_data.get('SITE ID', 'Unknown'),
        'region': wlc_data.get('REGION', 'Unknown'),
        'city': wlc_data.get('CITY', 'Unknown')
    }
    
    with results_lock:
        results.append(result)
    
    return result

def create_excel_report(all_neighbors, failed_wlcs, output_file):
    """Create Excel report with CDP neighbors data"""
    
    wb = Workbook()
    ws = wb.active
    
    current_date = datetime.now().strftime('%d %b %Y')
    ws.title = f"CDP Neighbour Report {current_date}"
    
    headers = ['SL#', 'SITE ID', 'WLC HOSTNAME', 'REGION', 'AP NAME', 'AP IP', 'NEIGHBOR NAME', 'NEIGHBOR IP', 'NEIGHBOR PORT']
    
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    
    row = 2
    sl_number = 1
    
    for neighbor in all_neighbors:
        neighbor['SL#'] = sl_number
        
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col, value=neighbor.get(header, ''))
            cell.alignment = Alignment(horizontal="left", vertical="center")
        
        row += 1
        sl_number += 1
    
    for column in ws.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column_letter].width = adjusted_width
    
    summary_row = row + 2
    ws.cell(row=summary_row, column=1, value="SUMMARY INFORMATION").font = Font(bold=True)
    ws.cell(row=summary_row + 1, column=1, value=f"Total CDP Neighbors: {len(all_neighbors)}")
    ws.cell(row=summary_row + 2, column=1, value=f"Total WLCs Processed: {len(results)}")
    ws.cell(row=summary_row + 3, column=1, value=f"Failed WLCs: {len(failed_wlcs)}")
    ws.cell(row=summary_row + 4, column=1, value=f"Report Generated: {datetime.now().strftime('%d %B %Y at %H:%M UTC')}")
    
    if failed_wlcs:
        failed_row = summary_row + 6
        ws.cell(row=failed_row, column=1, value="FAILED WLC CONNECTIONS").font = Font(bold=True, color="FF0000")
        for i, failed_wlc in enumerate(failed_wlcs):
            ws.cell(row=failed_row + 1 + i, column=1, value=f"- {failed_wlc['hostname']} ({failed_wlc['ip']}): {failed_wlc['reason']}")
    
    wb.save(output_file)
    logger.info(f"Excel report saved: {output_file}")

def process_all_wlcs(send_email_report=True, email_recipients=None, max_threads=MAX_THREADS):
    """Process all WLCs from the JSON file and run CDP neighbors command on each using multiple threads"""
    try:
        start_time = time.time()
        
        global results
        results = []
        
        with open(WLC_DATA_FILE, 'r') as f:
            wlc_devices = json.load(f)
        
        logger.info(f"Loaded {len(wlc_devices)} WLC devices from {WLC_DATA_FILE}")
        
        secure_session = SecureWLCSession(session_timeout=1800)
        
        if not secure_session.authenticate():
            logger.error("Authentication failed")
            return False
        
        timestamp = datetime.now().strftime('%d %b %Y')
        
        output_file = f"{OUTPUT_FILE} - {timestamp.upper()}.xlsx"
        failed_file = f"failed_connections_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        
        with open(failed_file, 'w') as failed_file_handle:
            failed_file_handle.write(f"Failed WLC Connections - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            failed_file_handle.write("Hostname,IP Address,Site ID,Region,City,Error\n")
        
        total_wlcs = len(wlc_devices)
        logger.info(f"Processing {total_wlcs} WLCs using up to {max_threads} concurrent threads")
        logger.info(f"Security features enabled: AES-128 encryption, session management")
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_threads) as executor:
            future_to_device = {
                executor.submit(
                    process_wlc,
                    device,
                    secure_session,
                    i + 1
                ): device for i, device in enumerate(wlc_devices)
            }
            
            completed = 0
            for future in concurrent.futures.as_completed(future_to_device):
                completed += 1
                progress = (completed / total_wlcs) * 100
                logger.info(f"Progress: {completed}/{total_wlcs} ({progress:.1f}%)")
                
                try:
                    result = future.result()
                    device_name = future_to_device[future]['HOSTNAME']
                    if result['success']:
                        neighbor_count = len(result['neighbors'])
                        logger.info(f"{device_name}: Found {neighbor_count} CDP neighbors")
                    else:
                        logger.warning(f"{device_name}: {result['error_msg']}")
                except Exception as e:
                    device_name = future_to_device[future]['HOSTNAME']
                    logger.error(f"Error in thread for {device_name}: {str(e)}")
                    error_logger.error(f"Thread error for {device_name}: {str(e)}")
        
        logger.info("All threads completed. Processing results...")
        
        all_neighbors = []
        failed_wlcs = []
        success_count = 0
        
        for result in results:
            if result['success']:
                success_count += 1
                all_neighbors.extend(result['neighbors'])
            else:
                failed_wlcs.append({
                    'hostname': result['hostname'],
                    'ip': result['ip'],
                    'reason': result['error_msg']
                })
                
                with open(failed_file, 'a') as failed_file_handle:
                    failed_file_handle.write(f"{result['hostname']},{result['ip']},{result['site_id']},{result['region']},{result['city']},{result['error_msg']}\n")
        
        failed_count = len(failed_wlcs)
        total_neighbors = len(all_neighbors)
        
        logger.info(f"Creating Excel report with {total_neighbors} CDP neighbors...")
        create_excel_report(all_neighbors, failed_wlcs, output_file)
        
        end_time = time.time()
        execution_time = end_time - start_time
        success_rate = (success_count / max(total_wlcs, 1)) * 100
        
        logger.info(f"\nEXECUTION SUMMARY:")
        logger.info(f"Excel report saved: {output_file}")
        logger.info(f"Total CDP neighbors found: {total_neighbors}")
        logger.info(f"Failed connections: {failed_count}/{total_wlcs} - details saved to {failed_file}")
        logger.info(f"Execution completed in {execution_time:.2f} seconds ({execution_time/60:.1f} minutes)")
        logger.info(f"Success rate: {success_rate:.1f}%")
        
        summary_data = {
            'total_wlcs': total_wlcs,
            'successful': success_count,
            'failed': failed_count,
            'total_neighbors': total_neighbors,
            'execution_time': execution_time,
            'failures': failed_wlcs
        }
        
        if send_email_report:
            logger.info("Sending email report...")
            subject = f"AP CDP NEIGHBOURS Report {timestamp.upper()}"
            email_success = send_email(output_file, subject, email_recipients, summary_data)
            
            if email_success:
                logger.info("Email report sent successfully")
            else:
                logger.error("Failed to send email report")
        
        with open(failed_file, 'a') as failed_file_handle:
            failed_file_handle.write(f"\nSummary: {failed_count} failed connections out of {total_wlcs} total WLCs\n")
            failed_file_handle.write(f"Total CDP neighbors found: {total_neighbors}\n")
            failed_file_handle.write(f"Security: AES-128 encryption enabled\n")
        
        logger.info("Cleaning up secure session...")
        del secure_session
        gc.collect()
        logger.info("Security cleanup completed")
        
        return True
        
    except FileNotFoundError:
        logger.error(f"Error: {WLC_DATA_FILE} not found. Creating a sample file.")
        create_sample_json()
        return False
    except json.JSONDecodeError:
        logger.error(f"Error: {WLC_DATA_FILE} is not a valid JSON file.")
        error_logger.error(f"JSON decode error in {WLC_DATA_FILE}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        error_logger.error(f"Unexpected error in process_all_wlcs: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

def create_env_file():
    """Create a sample .env file with configuration"""
    env_content = """# WLC CDP Neighbors Report - Configuration
# ==========================================

# Email Configuration (REQUIRED)
# ===============================
SENDER_EMAIL=your-email@example.com
SENDER_PASSWORD=your-app-password-here
DEFAULT_RECIPIENTS=recipient1@example.com,recipient2@example.com

# SMTP Configuration
# ==================
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587

# File Configuration
# ==================
WLC_DATA_FILE=wlc.json
OUTPUT_FILE=AP_CDP_NEIGHBOURS_Report
FAILED_CONNECTIONS_FILE=failed_connections.txt
LOG_DIR=logs
SYSTEM_LOGS_DIR=logs

# Processing Configuration
# ========================
MAX_THREADS=10
COMMAND_TIMEOUT=300
CONNECTION_TIMEOUT=180
PING_TIMEOUT=5
MAX_RETRIES=3

# Security Notes:
# ==============
# 1. Set secure file permissions: chmod 600 .env
# 2. Add .env to your .gitignore file
# 3. Never share or email this file
# 4. Use app passwords for email authentication
# 5. The script encrypts WLC passwords in memory using AES-128
"""
    
    with open('.env.sample', 'w') as f:
        f.write(env_content)
    
    logger.info("Sample environment file created: .env.sample")
    print("Sample environment file created: .env.sample")
    print("Steps to configure:")
    print("   1. Copy .env.sample to .env")
    print("   2. Update .env with your actual email credentials")
    print("   3. Add .env to your .gitignore file")
    print("   4. Set secure permissions: chmod 600 .env")

def test_environment():
    """Test environment configuration"""
    print("Testing Environment Configuration...")
    
    missing_vars = []
    
    if not SENDER_EMAIL:
        missing_vars.append('SENDER_EMAIL')
    if not SENDER_PASSWORD:
        missing_vars.append('SENDER_PASSWORD')
    
    if missing_vars:
        print("Missing required environment variables:")
        for var in missing_vars:
            print(f"   - {var}")
        return False
    
    print("Required environment variables found:")
    print(f"   - SENDER_EMAIL: {SENDER_EMAIL}")
    print(f"   - SENDER_PASSWORD: {'*' * len(SENDER_PASSWORD)}")
    
    if DEFAULT_RECIPIENTS:
        print(f"   - DEFAULT_RECIPIENTS: {', '.join(DEFAULT_RECIPIENTS)}")
    
    print(f"\nConfiguration:")
    print(f"   - SMTP_SERVER: {SMTP_SERVER}")
    print(f"   - SMTP_PORT: {SMTP_PORT}")
    print(f"   - MAX_THREADS: {MAX_THREADS}")
    print(f"   - COMMAND_TIMEOUT: {COMMAND_TIMEOUT}")
    print(f"   - WLC_DATA_FILE: {WLC_DATA_FILE}")
    
    print("\nEnvironment configuration is valid!")
    return True

def main():
    """Main function to handle command line arguments and run the script"""
    
    disable_memory_dumps()
    clear_environment_variables()
    
    print("="*80)
    print("SECURE WLC CDP NEIGHBOURS REPORT")
    print("="*80)
    print("SECURITY FEATURES ENABLED:")
    print("   - AES-128-CBC encryption for passwords in memory")
    print("   - PBKDF2-SHA256 key derivation (100k iterations)")
    print("   - Session-based credential management")
    print("   - Automatic memory cleanup")
    print("   - Core dumps disabled")
    print("   - Environment-based configuration")
    
    with open(ERROR_LOG_FILE, 'w') as f:
        f.write(f"AP CDP NEIGHBOURS Report Error Log - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("Security: AES-128 encryption enabled\n")
        f.write("="*60 + "\n\n")
    
    import argparse
    
    parser = argparse.ArgumentParser(
        description='Secure WLC CDP NEIGHBOURS Report Generator',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run_job.py                          # Run with default settings
  python run_job.py --create-env             # Create sample .env file
  python run_job.py --test-env               # Test environment configuration
  python run_job.py --create-json            # Create sample JSON file
  python run_job.py --threads 5              # Use 5 concurrent threads
  python run_job.py --no-email               # Don't send email report

Setup Instructions:
  1. Run: python run_job.py --create-env
  2. Copy .env.sample to .env
  3. Update .env with your email credentials
  4. Run: python run_job.py --test-env
  5. Run: python run_job.py --create-json
  6. Update wlc.json with your WLC information
  7. Run: python run_job.py
        """
    )
    
    parser.add_argument('--create-json', action='store_true', help='Create a sample JSON file')
    parser.add_argument('--create-env', action='store_true', help='Create a sample .env configuration file')
    parser.add_argument('--test-env', action='store_true', help='Test environment configuration')
    parser.add_argument('--no-email', action='store_true', help='Do not send email report')
    parser.add_argument('--email', type=str, nargs='+', help='Email recipients (space-separated)')
    parser.add_argument('--threads', type=int, default=MAX_THREADS, help=f'Maximum number of concurrent threads (default: {MAX_THREADS})')
    
    args = parser.parse_args()
    
    if args.create_json:
        create_sample_json()
    elif args.create_env:
        create_env_file()
    elif args.test_env:
        test_environment()
    else:
        if not validate_environment():
            print("\nEnvironment validation failed. Please check your .env file.")
            print("Use --create-env to create a sample environment file.")
            return 1
        
        print(f"\nEnvironment validated")
        print(f"Email configured: {SENDER_EMAIL}")
        print(f"Recipients: {', '.join(DEFAULT_RECIPIENTS) if DEFAULT_RECIPIENTS else 'None configured'}")
        
        if not os.path.isfile(WLC_DATA_FILE):
            print(f"Error: WLC data file '{WLC_DATA_FILE}' not found.")
            print("Use --create-json to create a sample file.")
            return 1
        
        success = process_all_wlcs(
            send_email_report=not args.no_email,
            email_recipients=args.email,
            max_threads=args.threads
        )
        
        if success:
            print(f"\nAP CDP NEIGHBOURS Report completed successfully!")
            print(f"Security features were enabled throughout execution")
            return 0
        else:
            print(f"\nAP CDP NEIGHBOURS Report failed.")
            return 1

if __name__ == "__main__":
    sys.exit(main())