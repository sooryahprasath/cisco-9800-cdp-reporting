# Cisco 9800 Series WLC CDP Neighbors Report Generator

A secure, multi-threaded Python application for collecting and reporting CDP (Cisco Discovery Protocol) neighbor information from Cisco 9800 Series Wireless LAN Controllers (both on-premises and cloud-based).

## Features

- **Cisco 9800 Series Support**: Compatible with all Cisco 9800 Series WLC models (on-premises and cloud)
  - C9800-CL (Cloud)
  - C9800-40
  - C9800-80
  - C9800-L-C
  - C9800-L-F
- **Flexible Execution**: Process all WLCs or select specific sites
- **Secure Credential Management**: AES-128-CBC encryption for passwords in memory with PBKDF2-SHA256 key derivation
- **Multi-threaded Processing**: Concurrent connections to multiple WLCs for faster execution
- **Comprehensive Reporting**: Excel reports with detailed CDP neighbor information
- **Email Integration**: Optional automatic email delivery of reports with attachments
- **Session Management**: 30-minute session timeout with automatic credential cleanup
- **Error Handling**: Robust error logging and retry mechanisms
- **Memory Protection**: Core dumps disabled, automatic memory cleanup

## Security Features

- AES-128-CBC encryption for passwords in memory
- PBKDF2-SHA256 key derivation (100,000 iterations - OWASP recommended)
- Session-based credential management with automatic timeout
- Automatic memory cleanup and secure password disposal
- Core dumps disabled to prevent credential leakage
- Environment-based configuration (credentials never hardcoded)

## Requirements

### Python Version
- Python 3.8 or higher

### Dependencies
```
netmiko>=4.0.0
python-dotenv>=0.19.0
cryptography>=3.4.8
pandas>=1.3.0
openpyxl>=3.0.9
ping3>=4.0.0
```

## Installation

1. **Clone the repository**
```bash
git clone https://github.com/sooryahprasath/cisco-9800-cdp-reporting.git
cd cisco-9800-cdp-reporting
```

2. **Create virtual environment** (recommended)
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. **Install dependencies**
```bash
pip install -r requirements.txt
```

4. **Create configuration files**
```bash
python run_job.py --create-env
python run_job.py --create-json
```

5. **Configure environment**
```bash
# Copy sample environment file
cp .env.sample .env

# Edit .env with your credentials
nano .env  # or use your preferred editor

# Set secure permissions
chmod 600 .env
```

6. **Update WLC data**
Edit `wlc.json` with your actual WLC information.

## Configuration

### Environment Variables (.env file)

Create a `.env` file in the project root with the following variables:

```bash
# Email Configuration (REQUIRED)
SENDER_EMAIL=your-email@example.com
SENDER_PASSWORD=your-app-password
DEFAULT_RECIPIENTS=recipient1@example.com,recipient2@example.com

# SMTP Configuration
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587

# File Configuration
WLC_DATA_FILE=wlc.json
OUTPUT_FILE=AP_CDP_NEIGHBOURS_Report
LOG_DIR=logs

# Processing Configuration
MAX_THREADS=10
COMMAND_TIMEOUT=300
CONNECTION_TIMEOUT=180
PING_TIMEOUT=5
MAX_RETRIES=3
```

### WLC Data File (wlc.json)

Create a JSON file with your WLC information:

```json
[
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
```

**Note**: The script processes ALL WLCs listed in this file. To run for specific sites only:
1. Create a separate JSON file (e.g., `wlc_site1.json`) with only the desired WLCs
2. Run with: `WLC_DATA_FILE=wlc_site1.json python run_job.py`
3. Or edit `wlc.json` to temporarily remove unwanted entries

### Gmail App Password Setup (For Email Reports)

**Step-by-step guide to get Gmail App Password:**

1. **Enable 2-Factor Authentication**
   - Go to https://myaccount.google.com/security
   - Under "Signing in to Google", click on "2-Step Verification"
   - Follow the prompts to enable 2FA if not already enabled

2. **Generate App Password**
   - Go to https://myaccount.google.com/apppasswords
   - You may need to sign in again
   - Under "Select app", choose "Mail"
   - Under "Select device", choose "Other (Custom name)"
   - Enter a name like "WLC CDP Reporter"
   - Click "Generate"

3. **Copy the 16-character password**
   - Google will display a 16-character password (e.g., `abcd efgh ijkl mnop`)
   - Copy this password (without spaces: `abcdefghijklmnop`)
   - Paste it into your `.env` file as `SENDER_PASSWORD`

4. **Security Tips**
   - Never share this app password
   - Revoke and regenerate if compromised
   - Each app should have its own unique app password

**Example .env configuration:**
```bash
SENDER_EMAIL=your.email@gmail.com
SENDER_PASSWORD=abcdefghijklmnop
DEFAULT_RECIPIENTS=recipient1@company.com,recipient2@company.com
```

## Usage

### Basic Usage

```bash
# Run with default settings (will prompt for WLC credentials)
# Processes ALL WLCs in wlc.json and sends email report
python run_job.py
```

### Running Without Email

If you don't want to configure email or don't need email reports:

```bash
# Run without sending email (report saved locally only)
python run_job.py --no-email
```

This is useful for:
- Testing the script
- Running in environments without email access
- Manual report distribution
- Automated systems that handle their own notifications

### Processing Specific Sites

The script processes ALL WLCs listed in `wlc.json` by default. To run for specific sites:

**Option 1: Create separate JSON files**
```bash
# Create site-specific JSON file
cat > wlc_site1.json << EOF
[
    {
        "SITE ID": "SITE01",
        "HOSTNAME": "WLC-01",
        "IP ADDRESS": "192.168.1.10",
        "MODEL": "C9800-80-K9",
        "REGION": "Region1",
        "CITY": "City1",
        "TIMEZONE": "UTC"
    }
]
EOF

# Run for specific site
WLC_DATA_FILE=wlc_site1.json python run_job.py
```

**Option 2: Temporarily edit wlc.json**
```bash
# Backup original file
cp wlc.json wlc_all.json

# Edit wlc.json to include only desired sites
nano wlc.json

# Run the script
python run_job.py

# Restore original file
mv wlc_all.json wlc.json
```

**Option 3: Use multiple configuration files**
```bash
# Maintain separate files for different scenarios
wlc_all.json          # All WLCs
wlc_region1.json      # Region 1 only
wlc_region2.json      # Region 2 only
wlc_production.json   # Production WLCs only
wlc_test.json         # Test WLCs only

# Run with specific file
WLC_DATA_FILE=wlc_region1.json python run_job.py
```

### Using Threads (Concurrent Processing)

The script uses multi-threading to process multiple WLCs simultaneously, dramatically reducing execution time.

**Default Threading:**
```bash
# Uses 10 threads by default (set in .env or default config)
python run_job.py
```

**Custom Thread Count:**
```bash
# Use 5 threads (conservative, slower but safer for network)
python run_job.py --threads 5

# Use 20 threads (aggressive, faster but more network load)
python run_job.py --threads 20

# Use 1 thread (sequential processing, slowest but most stable)
python run_job.py --threads 1
```

**When to Adjust Thread Count:**

| Scenario | Recommended Threads | Reason |
|----------|-------------------|---------|
| Small environment (1-10 WLCs) | 3-5 threads | Avoid overwhelming network |
| Medium environment (11-50 WLCs) | 10-15 threads | Balance speed and stability |
| Large environment (50+ WLCs) | 15-25 threads | Maximize throughput |
| Network issues/high latency | 3-5 threads | Reduce timeout errors |
| Testing/troubleshooting | 1-2 threads | Easier to debug |
| Fast network, powerful server | 20-30 threads | Maximum performance |
| Cloud WLCs with rate limiting | 5-10 threads | Respect API limits |

**Performance Examples:**
```
Environment: 50 WLCs, avg 2 minutes per WLC

Sequential (1 thread):  ~100 minutes total
10 threads:             ~10 minutes total
20 threads:             ~5 minutes total
```

**Thread Safety Notes:**
- The script is designed to be thread-safe
- Each thread maintains its own WLC connection
- Results are safely aggregated using locks
- No data corruption or race conditions

### Command Line Options

```bash
# Create sample configuration files
python run_job.py --create-env
python run_job.py --create-json

# Test environment configuration
python run_job.py --test-env

# Run without sending email (report saved locally)
python run_job.py --no-email

# Specify custom email recipients (overrides .env file)
python run_job.py --email user1@example.com user2@example.com

# Use custom number of threads
python run_job.py --threads 5

# Combine options
python run_job.py --no-email --threads 15

# Run for specific sites (using custom JSON file)
WLC_DATA_FILE=wlc_site1.json python run_job.py --threads 5
```

### Complete Examples

**Example 1: First Time Setup**
```bash
# Create configuration templates
python run_job.py --create-env
python run_job.py --create-json

# Copy and edit configuration
cp .env.sample .env
nano .env  # Add your email credentials

# Copy and edit WLC data
cp wlc.json.sample wlc.json
nano wlc.json  # Add your WLC information

# Test configuration
python run_job.py --test-env

# Run first report without email (test mode)
python run_job.py --no-email --threads 5

# If successful, run with email
python run_job.py
```

**Example 2: Quick Test Run (No Email)**
```bash
# Test with 2 WLCs without email
python run_job.py --no-email --threads 2
```

**Example 3: Production Run - All Sites**
```bash
# Full run with all WLCs, default 10 threads, with email
python run_job.py
```

**Example 4: Single Site Emergency Check**
```bash
# Create temporary JSON with just one site
echo '[{"SITE ID":"SITE01","HOSTNAME":"WLC-01","IP ADDRESS":"10.1.1.10","MODEL":"C9800-80-K9","REGION":"US","CITY":"NYC","TIMEZONE":"UTC-5"}]' > wlc_emergency.json

# Run quickly with 1 thread, no email
WLC_DATA_FILE=wlc_emergency.json python run_job.py --no-email --threads 1
```

**Example 5: Regional Report**
```bash
# Maintain regional JSON files
# wlc_americas.json, wlc_emea.json, wlc_apac.json

# Run Americas region
WLC_DATA_FILE=wlc_americas.json python run_job.py --email americas-team@company.com

# Run EMEA region
WLC_DATA_FILE=wlc_emea.json python run_job.py --email emea-team@company.com
```

### Full Command Line Help

```bash
python run_job.py --help
```

## Output

The script generates the following outputs:

1. **Excel Report**: `AP_CDP_NEIGHBOURS_Report - DD MMM YYYY.xlsx`
   - Contains all CDP neighbor information
   - Formatted with headers and summary statistics
   - Auto-sized columns for readability

2. **Failed Connections Log**: `failed_connections_YYYYMMDD_HHMMSS.txt`
   - Lists all WLCs that couldn't be accessed
   - Includes error details for troubleshooting

3. **System Logs**:
   - `logs/wlc_cdp_neighbors.log` - Main execution log
   - `logs/wlc_cdp_neighbors_errors.log` - Error-specific log
   - `logs/wlc_cdp_session_*.log` - Individual session logs

## Email Configuration

### Gmail Setup (Recommended)

**Complete step-by-step guide to get Gmail App Password:**

1. **Prerequisites**
   - You must have a Gmail account
   - 2-Factor Authentication (2FA) must be enabled

2. **Enable 2-Factor Authentication** (if not already enabled)
   - Go to https://myaccount.google.com/security
   - Scroll down to "Signing in to Google"
   - Click on "2-Step Verification"
   - Click "Get Started" and follow the setup wizard
   - You'll need your phone to receive verification codes

3. **Generate App Password**
   - After 2FA is enabled, go to https://myaccount.google.com/apppasswords
   - You may need to sign in again for security
   - If you don't see "App passwords", search for it in the settings
   - Under "Select app", choose "Mail"
   - Under "Select device", choose "Other (Custom name)"
   - Enter a descriptive name like "WLC CDP Reporter" or "Python Script"
   - Click "Generate"

4. **Copy the App Password**
   - Google will display a 16-character password in a yellow box
   - Example: `abcd efgh ijkl mnop`
   - **Important**: Copy this password immediately - you won't be able to see it again
   - Remove all spaces when pasting: `abcdefghijklmnop`

5. **Add to your .env file**
   ```bash
   SENDER_EMAIL=your.email@gmail.com
   SENDER_PASSWORD=abcdefghijklmnop
   DEFAULT_RECIPIENTS=recipient1@company.com,recipient2@company.com
   ```

6. **Test the configuration**
   ```bash
   python run_job.py --test-env
   ```

**Troubleshooting Gmail Setup:**
- **Can't find App Passwords?** Make sure 2FA is enabled first
- **Password doesn't work?** Make sure you removed all spaces
- **Still failing?** Check if "Less secure app access" is disabled (it should be for app passwords)
- **Security alert from Google?** This is normal for new app passwords; confirm it's you

### Running Without Email

You don't need to configure email to use this script. You can run it without email functionality:

```bash
# Run without email - report saved locally only
python run_job.py --no-email
```

**When to run without email:**
- Initial testing and validation
- Environments without internet access
- Automated systems with custom notification methods
- When you want to review reports before distribution
- Troubleshooting WLC connectivity issues
- Quick ad-hoc checks

**What you get without email:**
- Excel report saved locally: `AP_CDP_NEIGHBOURS_Report - DD MMM YYYY.xlsx`
- Failed connections log: `failed_connections_YYYYMMDD_HHMMSS.txt`
- Full system logs in `logs/` directory
- All data collection and reporting functionality

**Advantages of no-email mode:**
- Faster setup (no email configuration needed)
- No dependency on email service
- Full control over report distribution
- Better for testing and development

### Other Email Providers

**Office 365:**
```bash
SMTP_SERVER=smtp-mail.outlook.com
SMTP_PORT=587
```

**Yahoo:**
```bash
SMTP_SERVER=smtp.mail.yahoo.com
SMTP_PORT=587
```

## How It Works

1. **Authentication**: User provides WLC credentials (encrypted in memory)
2. **Connectivity Check**: Each WLC is pinged before connection attempt
3. **Parallel Processing**: Multiple WLCs are processed concurrently using thread pool
4. **Command Execution**: `show ap cdp neighbors` command is executed on each WLC
5. **Data Parsing**: CDP neighbor information is extracted and structured
6. **Report Generation**: Excel report is created with all collected data
7. **Email Delivery**: Report is automatically emailed to configured recipients
8. **Cleanup**: Secure cleanup of all credentials from memory

## Security Best Practices

1. **Never commit `.env` file** - Add to `.gitignore`
2. **Set restrictive file permissions**: `chmod 600 .env`
3. **Use app passwords** instead of actual account passwords
4. **Rotate credentials regularly**
5. **Review logs** for unauthorized access attempts
6. **Use network segmentation** (VLANs, firewalls) for WLC access
7. **Implement RBAC** on WLC devices
8. **Monitor for unusual patterns**

## Troubleshooting

### Common Issues

**Authentication Failures:**
- Verify WLC credentials are correct
- Check network connectivity to WLCs
- Ensure WLC allows SSH connections
- Verify user has appropriate permissions

**Connection Timeouts:**
- Increase `CONNECTION_TIMEOUT` in `.env`
- Check firewall rules
- Verify WLC is reachable (ping test)

**Email Sending Failures:**
- Verify email credentials in `.env`
- Check SMTP server and port settings
- Ensure "Less secure app access" is enabled (Gmail)
- Use app passwords instead of account passwords

**Missing Dependencies:**
```bash
pip install -r requirements.txt --upgrade
```

**Permission Errors:**
```bash
chmod 600 .env
chmod +x run_job.py
```

## Performance Tuning

- **MAX_THREADS**: Increase for faster processing (default: 10)
  - 1-10 WLCs: Use 3-5 threads
  - 11-50 WLCs: Use 10-15 threads  
  - 50+ WLCs: Use 15-25 threads
- **COMMAND_TIMEOUT**: Increase if WLCs have many APs (default: 300s)
- **CONNECTION_TIMEOUT**: Adjust based on network latency (default: 180s)

### Thread Count Guidelines by Environment

| WLC Count | Network Quality | Recommended Threads | Expected Runtime* |
|-----------|----------------|---------------------|------------------|
| 1-5       | Any            | 3-5                 | 2-5 minutes      |
| 6-20      | Good           | 10                  | 3-8 minutes      |
| 21-50     | Good           | 15                  | 5-12 minutes     |
| 51-100    | Excellent      | 20-25               | 8-20 minutes     |
| 100+      | Excellent      | 25-30               | 15-30 minutes    |

*Assuming avg 2 minutes per WLC for CDP command execution

## Site-Specific Processing

**Q: Can I run the script for just one or two sites instead of all WLCs?**

**A: Yes!** The script is flexible and supports multiple approaches:

### Method 1: Separate JSON Files (Recommended)
Create different JSON files for different scenarios:

```bash
# File structure
wlc.json              # All WLCs (50 entries)
wlc_site01.json       # Just Site 01 (1 entry)
wlc_emergency.json    # Critical sites only (3 entries)
wlc_region_us.json    # US region (15 entries)
wlc_test.json         # Test WLCs (2 entries)

# Run for specific site
WLC_DATA_FILE=wlc_site01.json python run_job.py --no-email --threads 1

# Run for multiple sites
WLC_DATA_FILE=wlc_emergency.json python run_job.py --threads 3
```

### Method 2: Temporary Edit
```bash
# Backup your main file
cp wlc.json wlc_backup.json

# Edit to keep only desired sites
nano wlc.json  # Remove all except Site01 and Site02

# Run the script
python run_job.py

# Restore backup
mv wlc_backup.json wlc.json
```

### Method 3: Dynamic Filtering (Python)
For advanced users, you can create a wrapper script:

```python
#!/usr/bin/env python3
import json
import sys

# Load all WLCs
with open('wlc.json', 'r') as f:
    all_wlcs = json.load(f)

# Filter by site IDs
sites = sys.argv[1:]  # Get site IDs from command line
filtered = [wlc for wlc in all_wlcs if wlc['SITE ID'] in sites]

# Write temporary file
with open('wlc_temp.json', 'w') as f:
    json.dump(filtered, f, indent=4)

print(f"Filtered {len(filtered)} WLCs from {len(all_wlcs)} total")
```

Usage:
```bash
# Create filter script
chmod +x filter_sites.py

# Filter and run
./filter_sites.py SITE01 SITE02
WLC_DATA_FILE=wlc_temp.json python run_job.py
```

### Use Cases

**Single Site Troubleshooting:**
```bash
# Quick check on one problematic site
echo '[{"SITE ID":"SITE01","HOSTNAME":"WLC-01","IP ADDRESS":"10.1.1.10","MODEL":"C9800-80-K9","REGION":"US","CITY":"NYC","TIMEZONE":"UTC"}]' > wlc_single.json
WLC_DATA_FILE=wlc_single.json python run_job.py --no-email --threads 1
```

**Regional Reports:**
```bash
# Weekly reports by region
WLC_DATA_FILE=wlc_americas.json python run_job.py --email americas-team@company.com
WLC_DATA_FILE=wlc_emea.json python run_job.py --email emea-team@company.com
WLC_DATA_FILE=wlc_apac.json python run_job.py --email apac-team@company.com
```

**Production vs Test:**
```bash
# Daily production monitoring
WLC_DATA_FILE=wlc_production.json python run_job.py

# Weekly test environment check
WLC_DATA_FILE=wlc_test.json python run_job.py --no-email
```

## Logging

Logs are stored in the `logs/` directory:

- **wlc_cdp_neighbors.log**: Main execution log with INFO level
- **wlc_cdp_neighbors_errors.log**: Error-specific log
- **wlc_cdp_session_*.log**: Individual WLC session logs

## Contributing

Contributions are welcome! Please follow these guidelines:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/improvement`)
3. Make your changes
4. Test thoroughly
5. Commit your changes (`git commit -am 'Add new feature'`)
6. Push to the branch (`git push origin feature/improvement`)
7. Create a Pull Request

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Acknowledgments

- Built using [Netmiko](https://github.com/ktbyers/netmiko) for network device connections
- Uses [cryptography](https://cryptography.io/) for secure password handling
- Excel reports generated with [openpyxl](https://openpyxl.readthedocs.io/)

## Support

For issues, questions, or contributions:
- Open an issue on GitHub
- Check existing issues for similar problems
- Provide detailed information including logs and error messages

## Changelog

### Version 1.0.0 (Initial Release)
- Multi-threaded WLC processing
- Secure credential management with AES-128 encryption
- Excel report generation
- Email integration
- Comprehensive error handling and logging
- Session management with auto-timeout

## Roadmap

- [ ] Add support for other network devices (switches, routers)
- [ ] Web-based dashboard for viewing results
- [ ] Database integration for historical tracking
- [ ] REST API for programmatic access
- [ ] Docker containerization
- [ ] Scheduled execution support (cron integration)

## Author

Sooryah Prasath - [@sooryahprasath](https://github.com/sooryahprasath)

## Disclaimer

This tool is provided as-is for network management purposes. Always ensure you have proper authorization before accessing network devices. The authors are not responsible for any misuse or damage caused by this tool.