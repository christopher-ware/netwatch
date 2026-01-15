# NetWatch - Network Monitoring and Topology Mapping

A comprehensive network monitoring package for home use that provides auto-discovery of network topology, interactive graphical mapping, and automation capabilities. Similar to tkined but with a modern web-based interface.

## Features

### 🔍 Network Discovery
- **ARP Scanning**: Discover devices on local network segments
- **Ping Sweep**: Check device reachability
- **Port Scanning**: Identify open ports and services
- **Device Fingerprinting**: OS detection and device type identification
- **Vendor Lookup**: Identify device manufacturers from MAC addresses

### 🗺️ Interactive Topology Map
- **Auto-generated Network Map**: Visualize your network topology
- **Drag-and-Drop Interface**: Arrange devices as you like
- **Multiple Layouts**: Force-directed, radial, and grid layouts
- **Real-time Status**: See device status at a glance
- **Device Details**: Click to view detailed information

### 📊 Monitoring
- **Ping Monitoring**: Track device availability
- **Latency Tracking**: Monitor response times
- **Service Checks**: Verify services are running
- **SNMP Support**: Query SNMP-enabled devices
- **Alerting**: Get notified of issues

### 📈 Traffic Analysis
- **Top Talkers**: Identify bandwidth-heavy devices
- **Protocol Distribution**: See what protocols are in use
- **Interface Statistics**: Monitor network interface usage
- **Connection Tracking**: View active connections

### 📡 Packet Capture
- **Live Capture**: Capture packets in real-time
- **Filtering**: Apply BPF filters
- **Analysis**: View packet statistics
- **Export**: Save captures for later analysis

### ⚙️ Automation
- **Custom Scripts**: Run shell or Python scripts
- **Scheduled Tasks**: Automate routine tasks
- **Event Triggers**: React to network events
- **Device-specific Tasks**: Associate automation with devices

### 💾 Data Association
- **Device Metadata**: Add names, locations, owners, notes
- **Custom Fields**: Store any data you need
- **Tags**: Organize devices with tags
- **Persistent Storage**: SQLite database

## Installation

### From PyPI (when published)
```bash
pip install netwatch
```

### From Source
```bash
git clone https://github.com/netwatch/netwatch.git
cd netwatch
pip install -e .
```

### With Optional Dependencies
```bash
# For full functionality including scapy
pip install -e ".[full]"

# For development
pip install -e ".[dev]"
```

## Quick Start

### Start the Server
```bash
# Basic usage
netwatch

# Custom host and port
netwatch --host 0.0.0.0 --port 8080

# With debug logging
netwatch --log-level DEBUG
```

### Access the Web Interface
Open your browser and navigate to:
```
http://localhost:12000
```

### Command Line Options
```
usage: netwatch [-h] [--host HOST] [--port PORT] [--config CONFIG] [--db DB]
                [--log-level {DEBUG,INFO,WARNING,ERROR}] [--discover]

NetWatch - Network Monitoring and Topology Mapping

options:
  -h, --help            show this help message and exit
  --host HOST, -H HOST  Host to bind to (default: 0.0.0.0)
  --port PORT, -p PORT  Port to bind to (default: 12000)
  --config CONFIG, -c CONFIG
                        Path to configuration file
  --db DB               Path to database file (default: netwatch.db)
  --log-level {DEBUG,INFO,WARNING,ERROR}, -l {DEBUG,INFO,WARNING,ERROR}
                        Logging level (default: INFO)
  --discover            Run network discovery on startup
```

## API Reference

NetWatch provides a REST API for programmatic access:

### Topology
- `GET /api/topology` - Get network topology graph
- `POST /api/topology/discover` - Trigger network discovery

### Devices
- `GET /api/devices` - List all devices
- `GET /api/devices/{id}` - Get device details
- `POST /api/devices` - Add a device manually
- `PUT /api/devices/{id}` - Update device
- `DELETE /api/devices/{id}` - Remove device
- `POST /api/devices/{id}/refresh` - Refresh device info

### Metadata
- `GET /api/devices/{id}/metadata` - Get device metadata
- `PUT /api/devices/{id}/metadata` - Update metadata

### Monitoring
- `GET /api/monitoring/summary` - Network health summary
- `GET /api/monitoring/devices/{id}` - Device monitoring data
- `GET /api/alerts` - Get alerts

### Traffic
- `GET /api/traffic/summary` - Traffic summary
- `GET /api/traffic/top-talkers` - Top bandwidth users
- `GET /api/traffic/protocols` - Protocol distribution

### Capture
- `POST /api/capture/start` - Start packet capture
- `POST /api/capture/stop` - Stop capture
- `GET /api/capture/packets` - Get captured packets
- `GET /api/capture/stats` - Capture statistics

### Automation
- `GET /api/tasks` - List automation tasks
- `POST /api/tasks` - Create task
- `POST /api/tasks/{id}/run` - Run task
- `DELETE /api/tasks/{id}` - Delete task

### WebSocket
- `WS /ws` - Real-time updates

## Configuration

Create a `netwatch_config.json` file:

```json
{
  "db_path": "netwatch.db",
  "scan_interval": 300,
  "ping_timeout": 1.0,
  "ping_count": 3,
  "port_scan_timeout": 0.5,
  "default_ports": [22, 23, 80, 443, 445, 3389, 5900, 8080],
  "monitor_interval": 60,
  "alert_threshold_latency": 100.0,
  "alert_threshold_packet_loss": 5.0,
  "traffic_sample_interval": 10,
  "web_host": "0.0.0.0",
  "web_port": 12000
}
```

## Requirements

### System Requirements
- Linux (recommended) or macOS
- Python 3.8+
- Root/sudo access for some features (ARP scanning, packet capture)

### Optional System Tools
- `arp-scan` - For better ARP scanning
- `tcpdump` - For packet capture
- `snmpget`/`snmpwalk` - For SNMP monitoring
- `nmap` - For advanced port scanning (not required)

### Install System Dependencies (Debian/Ubuntu)
```bash
sudo apt-get install arp-scan tcpdump snmp
```

### Install System Dependencies (RHEL/CentOS)
```bash
sudo yum install arp-scan tcpdump net-snmp-utils
```

## Usage Examples

### Python API
```python
import asyncio
from netwatch import Config, Database, TopologyMapper, DeviceMonitor

# Initialize
config = Config.load()
db = Database(config.db_path)
topology = TopologyMapper(db, config)
monitor = DeviceMonitor(db, config)

# Discover network
async def discover():
    result = await topology.discover_topology()
    print(f"Discovered {result['devices']} devices")

asyncio.run(discover())

# Get topology graph
graph = topology.get_topology_graph()
for node in graph['nodes']:
    print(f"{node['ip']} - {node['type']} - {node['status']}")
```

### Automation Task Example
```python
from netwatch import Database, AutomationExecutor

db = Database('netwatch.db')
executor = AutomationExecutor(db)

# Create a ping check task
task = executor.create_task(
    name="Check Server",
    script_content='ping -c 3 $DEVICE_IP',
    script_type='shell',
    device_id='some-device-id',
    trigger_type='schedule',
    trigger_config={'interval': 300}  # Every 5 minutes
)

# Run immediately
import asyncio
result = asyncio.run(executor.execute_task(task.id))
print(result)
```

## Architecture

```
netwatch/
├── core/           # Core models, database, configuration
├── discovery/      # Network scanning and device discovery
├── topology/       # Topology mapping and graph generation
├── monitoring/     # Device monitoring and alerting
├── traffic/        # Traffic analysis and top talkers
├── sniffer/        # Packet capture and analysis
├── automation/     # Task execution and scheduling
├── api/            # REST API server
└── web/            # Web interface (HTML, CSS, JS)
```

## Security Considerations

- **Root Access**: Some features require root privileges
- **Network Access**: The tool scans your network - use responsibly
- **Script Execution**: Automation scripts run with the server's privileges
- **Web Interface**: Consider firewall rules if exposing to network

## Contributing

Contributions are welcome! Please feel free to submit issues and pull requests.

## License

MIT License - see LICENSE file for details.

## Acknowledgments

Inspired by:
- tkined (Tcl/Tk network editor)
- Nagios, Zabbix (monitoring)
- nmap (network scanning)
- Wireshark (packet analysis)
