"""Device fingerprinting for OS and device type detection."""
import re
import socket
import asyncio
from typing import Optional, Dict, List, Tuple
import logging

from ..core.models import Device, DeviceType

logger = logging.getLogger(__name__)


class DeviceFingerprinter:
    """Fingerprint devices to identify OS and device type."""
    
    # TTL-based OS detection (rough heuristics)
    TTL_SIGNATURES = {
        (60, 64): 'Linux/Unix',
        (120, 128): 'Windows',
        (250, 255): 'Cisco/Network Device',
        (30, 32): 'Embedded/IoT'
    }
    
    # Port-based device type detection
    PORT_SIGNATURES = {
        (80, 443, 8080): DeviceType.SERVER,
        (22,): DeviceType.SERVER,
        (3389,): DeviceType.HOST,  # Windows RDP
        (5900,): DeviceType.HOST,  # VNC
        (631,): DeviceType.PRINTER,  # CUPS/IPP
        (9100,): DeviceType.PRINTER,  # JetDirect
        (554,): DeviceType.CAMERA,  # RTSP
        (1883, 8883): DeviceType.IOT,  # MQTT
        (5353,): DeviceType.IOT,  # mDNS (common on IoT)
    }
    
    # Service banner patterns
    BANNER_PATTERNS = {
        r'SSH-.*OpenSSH': ('Linux/Unix', DeviceType.SERVER),
        r'SSH-.*dropbear': ('Embedded Linux', DeviceType.IOT),
        r'Microsoft-IIS': ('Windows Server', DeviceType.SERVER),
        r'Apache': ('Linux/Unix', DeviceType.SERVER),
        r'nginx': ('Linux/Unix', DeviceType.SERVER),
        r'MikroTik': ('RouterOS', DeviceType.ROUTER),
        r'Cisco': ('Cisco IOS', DeviceType.ROUTER),
        r'AXIS': ('Axis Camera', DeviceType.CAMERA),
        r'Synology': ('Synology DSM', DeviceType.NAS),
        r'QNAP': ('QNAP QTS', DeviceType.NAS),
        r'HP.*JetDirect': ('HP Printer', DeviceType.PRINTER),
        r'Brother': ('Brother Printer', DeviceType.PRINTER),
        r'Ubiquiti': ('Ubiquiti', DeviceType.ACCESS_POINT),
    }
    
    def __init__(self, config=None):
        self.config = config
        self.banner_timeout = 2.0
    
    async def fingerprint_device(self, device: Device) -> Device:
        """Perform fingerprinting on a device."""
        if not device.ip_address:
            return device
        
        # Try to get TTL from ping
        ttl = await self._get_ttl(device.ip_address)
        if ttl:
            device.os_fingerprint = self._guess_os_from_ttl(ttl)
        
        # Grab service banners
        banners = await self._grab_banners(device.ip_address, device.open_ports)
        
        # Analyze banners for OS and device type
        for port, banner in banners.items():
            os_hint, device_type = self._analyze_banner(banner)
            if os_hint and not device.os_fingerprint:
                device.os_fingerprint = os_hint
            if device_type != DeviceType.UNKNOWN:
                device.device_type = device_type
                break
        
        # If still unknown, guess from ports
        if device.device_type == DeviceType.UNKNOWN:
            device.device_type = self._guess_type_from_ports(device.open_ports)
        
        # Update services with banner info
        for port, banner in banners.items():
            if banner:
                device.services[port] = self._extract_service_name(banner, port)
        
        return device
    
    async def _get_ttl(self, ip: str) -> Optional[int]:
        """Get TTL from ping response."""
        try:
            proc = await asyncio.create_subprocess_exec(
                'ping', '-c', '1', '-W', '1', ip,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=2)
            output = stdout.decode()
            match = re.search(r'ttl[=:](\d+)', output, re.IGNORECASE)
            if match:
                return int(match.group(1))
        except Exception:
            pass
        return None
    
    def _guess_os_from_ttl(self, ttl: int) -> str:
        """Guess OS based on TTL value."""
        for (low, high), os_name in self.TTL_SIGNATURES.items():
            if low <= ttl <= high:
                return os_name
        return 'Unknown'
    
    async def _grab_banners(self, ip: str, ports: List[int]) -> Dict[int, str]:
        """Grab service banners from open ports."""
        banners = {}
        
        async def grab_banner(port: int) -> Tuple[int, str]:
            banner = ""
            try:
                conn = asyncio.open_connection(ip, port)
                reader, writer = await asyncio.wait_for(conn, timeout=self.banner_timeout)
                
                # Some services need a probe
                if port in [80, 8080, 443, 8443]:
                    writer.write(b'HEAD / HTTP/1.0\r\n\r\n')
                    await writer.drain()
                
                try:
                    data = await asyncio.wait_for(reader.read(1024), timeout=self.banner_timeout)
                    banner = data.decode('utf-8', errors='ignore').strip()
                except asyncio.TimeoutError:
                    pass
                
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            return port, banner
        
        # Only grab banners from first few ports to avoid slowdown
        ports_to_check = ports[:10] if len(ports) > 10 else ports
        tasks = [grab_banner(port) for port in ports_to_check]
        results = await asyncio.gather(*tasks)
        
        for port, banner in results:
            if banner:
                banners[port] = banner
        
        return banners
    
    def _analyze_banner(self, banner: str) -> Tuple[Optional[str], DeviceType]:
        """Analyze a banner to determine OS and device type."""
        if not banner:
            return None, DeviceType.UNKNOWN
        
        for pattern, (os_name, device_type) in self.BANNER_PATTERNS.items():
            if re.search(pattern, banner, re.IGNORECASE):
                return os_name, device_type
        
        return None, DeviceType.UNKNOWN
    
    def _guess_type_from_ports(self, ports: List[int]) -> DeviceType:
        """Guess device type based on open ports."""
        port_set = set(ports)
        
        # Check for specific port combinations
        if port_set & {631, 9100, 515}:
            return DeviceType.PRINTER
        if port_set & {554, 8554}:
            return DeviceType.CAMERA
        if port_set & {179, 520, 521}:  # BGP, RIP
            return DeviceType.ROUTER
        if port_set & {80, 443} and port_set & {22}:
            return DeviceType.SERVER
        if port_set & {3389}:
            return DeviceType.HOST
        if port_set & {5900, 5901}:
            return DeviceType.HOST
        if port_set & {139, 445}:
            return DeviceType.HOST
        if port_set & {548, 5000, 5001}:  # AFP, Synology
            return DeviceType.NAS
        
        return DeviceType.UNKNOWN
    
    def _extract_service_name(self, banner: str, port: int) -> str:
        """Extract a clean service name from banner."""
        # Common service names
        service_map = {
            22: 'ssh', 23: 'telnet', 25: 'smtp', 53: 'dns',
            80: 'http', 110: 'pop3', 143: 'imap', 443: 'https',
            445: 'smb', 3306: 'mysql', 3389: 'rdp', 5432: 'postgresql',
            5900: 'vnc', 8080: 'http-proxy'
        }
        
        base_service = service_map.get(port, 'unknown')
        
        # Try to extract version info
        if 'SSH' in banner:
            match = re.search(r'SSH-[\d.]+-(\S+)', banner)
            if match:
                return f"ssh ({match.group(1)})"
        
        if 'HTTP' in banner:
            match = re.search(r'Server:\s*(\S+)', banner)
            if match:
                return f"http ({match.group(1)})"
        
        return base_service
    
    def identify_device_type_from_mac(self, mac: str, vendor: str) -> DeviceType:
        """Identify device type based on MAC vendor."""
        if not vendor:
            return DeviceType.UNKNOWN
        
        vendor_lower = vendor.lower()
        
        # Router/Network equipment vendors
        if any(v in vendor_lower for v in ['cisco', 'juniper', 'mikrotik', 'ubiquiti', 'netgear', 'tp-link', 'asus']):
            return DeviceType.ROUTER
        
        # Printer vendors
        if any(v in vendor_lower for v in ['hp', 'hewlett', 'canon', 'epson', 'brother', 'xerox', 'lexmark']):
            return DeviceType.PRINTER
        
        # Phone vendors
        if any(v in vendor_lower for v in ['apple', 'samsung', 'huawei', 'xiaomi', 'oneplus', 'google']):
            return DeviceType.PHONE
        
        # Camera vendors
        if any(v in vendor_lower for v in ['hikvision', 'dahua', 'axis', 'foscam', 'reolink', 'amcrest']):
            return DeviceType.CAMERA
        
        # NAS vendors
        if any(v in vendor_lower for v in ['synology', 'qnap', 'western digital', 'buffalo']):
            return DeviceType.NAS
        
        # IoT vendors
        if any(v in vendor_lower for v in ['espressif', 'tuya', 'shenzhen', 'sonoff', 'tasmota']):
            return DeviceType.IOT
        
        # Access point vendors
        if any(v in vendor_lower for v in ['aruba', 'ruckus', 'meraki', 'unifi']):
            return DeviceType.ACCESS_POINT
        
        return DeviceType.UNKNOWN
