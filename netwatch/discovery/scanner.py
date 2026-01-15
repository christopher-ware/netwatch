"""Network scanning functionality for device discovery."""
import socket
import subprocess
import ipaddress
import asyncio
import re
from datetime import datetime
from typing import List, Optional, Dict, Tuple, Set
from concurrent.futures import ThreadPoolExecutor
import logging

from ..core.models import Device, DeviceType, DeviceStatus, Network

logger = logging.getLogger(__name__)


class NetworkScanner:
    """Discovers devices on the network using various scanning techniques."""
    
    def __init__(self, config=None):
        self.config = config
        self.ping_timeout = config.ping_timeout if config else 1.0
        self.ping_count = config.ping_count if config else 1
        self.port_timeout = config.port_scan_timeout if config else 0.5
        self.default_ports = config.default_ports if config else [
            22, 23, 80, 443, 445, 3389, 5900, 8080
        ]
        self._executor = ThreadPoolExecutor(max_workers=50)
    
    def get_local_interfaces(self) -> List[Dict]:
        """Get local network interfaces and their configurations."""
        interfaces = []
        try:
            import netifaces
            for iface in netifaces.interfaces():
                addrs = netifaces.ifaddresses(iface)
                if netifaces.AF_INET in addrs:
                    for addr in addrs[netifaces.AF_INET]:
                        if 'addr' in addr and not addr['addr'].startswith('127.'):
                            interfaces.append({
                                'name': iface,
                                'ip': addr['addr'],
                                'netmask': addr.get('netmask', '255.255.255.0'),
                                'broadcast': addr.get('broadcast')
                            })
        except ImportError:
            # Fallback: parse ip command output
            interfaces = self._get_interfaces_from_ip_cmd()
        return interfaces
    
    def _get_interfaces_from_ip_cmd(self) -> List[Dict]:
        """Get interfaces using ip command (Linux fallback)."""
        interfaces = []
        try:
            result = subprocess.run(['ip', '-4', 'addr', 'show'], capture_output=True, text=True)
            current_iface = None
            for line in result.stdout.split('\n'):
                if ':' in line and not line.startswith(' '):
                    parts = line.split(':')
                    if len(parts) >= 2:
                        current_iface = parts[1].strip()
                elif 'inet ' in line and current_iface:
                    match = re.search(r'inet (\d+\.\d+\.\d+\.\d+)/(\d+)', line)
                    if match:
                        ip = match.group(1)
                        prefix = int(match.group(2))
                        if not ip.startswith('127.'):
                            netmask = str(ipaddress.IPv4Network(f'0.0.0.0/{prefix}', strict=False).netmask)
                            interfaces.append({
                                'name': current_iface,
                                'ip': ip,
                                'netmask': netmask,
                                'prefix': prefix
                            })
        except Exception as e:
            logger.error(f"Error getting interfaces: {e}")
        return interfaces
    
    def get_local_networks(self) -> List[Network]:
        """Get networks from local interfaces."""
        networks = []
        for iface in self.get_local_interfaces():
            try:
                ip = iface['ip']
                netmask = iface['netmask']
                network = ipaddress.IPv4Network(f"{ip}/{netmask}", strict=False)
                networks.append(Network(
                    cidr=str(network),
                    name=iface['name'],
                    gateway=self._get_default_gateway()
                ))
            except Exception as e:
                logger.error(f"Error creating network: {e}")
        return networks
    
    def _get_default_gateway(self) -> Optional[str]:
        """Get the default gateway IP."""
        try:
            result = subprocess.run(['ip', 'route', 'show', 'default'], capture_output=True, text=True)
            match = re.search(r'default via (\d+\.\d+\.\d+\.\d+)', result.stdout)
            if match:
                return match.group(1)
        except Exception:
            pass
        return None
    
    async def scan_network(self, cidr: str, ports: Optional[List[int]] = None) -> List[Device]:
        """Scan a network for devices."""
        if ports is None:
            ports = self.default_ports
        
        network = ipaddress.IPv4Network(cidr, strict=False)
        hosts = list(network.hosts())
        
        # Limit to reasonable size
        if len(hosts) > 1024:
            logger.warning(f"Network {cidr} has {len(hosts)} hosts, limiting to first 1024")
            hosts = hosts[:1024]
        
        devices = []
        
        # First, do ARP scan for local network
        arp_results = await self._arp_scan(cidr)
        
        # Then ping sweep for reachability
        ping_results = await self._ping_sweep(hosts)
        
        # Combine results
        discovered_ips = set(arp_results.keys()) | set(ping_results)
        
        # Create device objects and scan ports
        for ip in discovered_ips:
            device = Device(
                ip_address=str(ip),
                mac_address=arp_results.get(str(ip)),
                status=DeviceStatus.UP if str(ip) in ping_results else DeviceStatus.UNKNOWN,
                last_seen=datetime.now()
            )
            
            # Port scan
            open_ports = await self._scan_ports(str(ip), ports)
            device.open_ports = open_ports
            device.services = self._identify_services(open_ports)
            
            devices.append(device)
        
        return devices
    
    async def _arp_scan(self, cidr: str) -> Dict[str, str]:
        """Perform ARP scan to discover MAC addresses."""
        results = {}
        
        try:
            # Try using arp-scan if available
            result = subprocess.run(
                ['arp-scan', '--localnet', '--quiet'],
                capture_output=True, text=True, timeout=30
            )
            for line in result.stdout.split('\n'):
                parts = line.split('\t')
                if len(parts) >= 2:
                    ip = parts[0].strip()
                    mac = parts[1].strip()
                    if self._is_valid_ip(ip) and self._is_valid_mac(mac):
                        results[ip] = mac.upper()
        except (subprocess.TimeoutExpired, FileNotFoundError):
            # Fallback: read ARP cache
            results = self._read_arp_cache()
        
        return results
    
    def _read_arp_cache(self) -> Dict[str, str]:
        """Read the system ARP cache."""
        results = {}
        try:
            result = subprocess.run(['arp', '-n'], capture_output=True, text=True)
            for line in result.stdout.split('\n'):
                parts = line.split()
                if len(parts) >= 3:
                    ip = parts[0]
                    mac = parts[2] if len(parts) > 2 else parts[1]
                    if self._is_valid_ip(ip) and self._is_valid_mac(mac):
                        results[ip] = mac.upper()
        except Exception as e:
            logger.error(f"Error reading ARP cache: {e}")
        return results
    
    async def _ping_sweep(self, hosts: List[ipaddress.IPv4Address]) -> Set[str]:
        """Ping sweep a list of hosts."""
        reachable = set()
        
        async def ping_host(ip: str) -> Optional[str]:
            try:
                proc = await asyncio.create_subprocess_exec(
                    'ping', '-c', str(self.ping_count), '-W', str(int(self.ping_timeout)),
                    str(ip),
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL
                )
                await asyncio.wait_for(proc.wait(), timeout=self.ping_timeout + 1)
                if proc.returncode == 0:
                    return str(ip)
            except (asyncio.TimeoutError, Exception):
                pass
            return None
        
        # Run pings concurrently in batches
        batch_size = 50
        for i in range(0, len(hosts), batch_size):
            batch = hosts[i:i + batch_size]
            tasks = [ping_host(str(ip)) for ip in batch]
            results = await asyncio.gather(*tasks)
            reachable.update(ip for ip in results if ip)
        
        return reachable
    
    async def _scan_ports(self, ip: str, ports: List[int]) -> List[int]:
        """Scan ports on a host."""
        open_ports = []
        
        async def check_port(port: int) -> Optional[int]:
            try:
                conn = asyncio.open_connection(ip, port)
                reader, writer = await asyncio.wait_for(conn, timeout=self.port_timeout)
                writer.close()
                await writer.wait_closed()
                return port
            except (asyncio.TimeoutError, ConnectionRefusedError, OSError):
                pass
            return None
        
        tasks = [check_port(port) for port in ports]
        results = await asyncio.gather(*tasks)
        open_ports = [p for p in results if p is not None]
        
        return sorted(open_ports)
    
    def _identify_services(self, ports: List[int]) -> Dict[int, str]:
        """Identify services based on port numbers."""
        common_services = {
            21: 'ftp', 22: 'ssh', 23: 'telnet', 25: 'smtp',
            53: 'dns', 80: 'http', 110: 'pop3', 143: 'imap',
            443: 'https', 445: 'smb', 993: 'imaps', 995: 'pop3s',
            3306: 'mysql', 3389: 'rdp', 5432: 'postgresql',
            5900: 'vnc', 8080: 'http-proxy', 8443: 'https-alt'
        }
        return {port: common_services.get(port, 'unknown') for port in ports}
    
    def _is_valid_ip(self, ip: str) -> bool:
        """Check if string is a valid IP address."""
        try:
            ipaddress.IPv4Address(ip)
            return True
        except ValueError:
            return False
    
    def _is_valid_mac(self, mac: str) -> bool:
        """Check if string is a valid MAC address."""
        mac_pattern = re.compile(r'^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$')
        return bool(mac_pattern.match(mac))
    
    async def quick_scan(self, ip: str) -> Device:
        """Quick scan a single IP address."""
        device = Device(ip_address=ip)
        
        # Ping check
        try:
            proc = await asyncio.create_subprocess_exec(
                'ping', '-c', '1', '-W', '1', ip,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL
            )
            await asyncio.wait_for(proc.wait(), timeout=2)
            device.status = DeviceStatus.UP if proc.returncode == 0 else DeviceStatus.DOWN
        except Exception:
            device.status = DeviceStatus.UNKNOWN
        
        # Get MAC from ARP cache
        arp_cache = self._read_arp_cache()
        device.mac_address = arp_cache.get(ip)
        
        # Quick port scan
        device.open_ports = await self._scan_ports(ip, self.default_ports[:10])
        device.services = self._identify_services(device.open_ports)
        device.last_seen = datetime.now()
        
        return device
    
    def resolve_hostname(self, ip: str) -> Optional[str]:
        """Resolve IP to hostname."""
        try:
            hostname, _, _ = socket.gethostbyaddr(ip)
            return hostname
        except (socket.herror, socket.gaierror):
            return None
    
    async def resolve_hostnames(self, devices: List[Device]) -> List[Device]:
        """Resolve hostnames for a list of devices."""
        loop = asyncio.get_event_loop()
        
        async def resolve(device: Device) -> Device:
            if device.ip_address and not device.hostname:
                hostname = await loop.run_in_executor(
                    self._executor, self.resolve_hostname, device.ip_address
                )
                device.hostname = hostname
            return device
        
        tasks = [resolve(d) for d in devices]
        return await asyncio.gather(*tasks)
