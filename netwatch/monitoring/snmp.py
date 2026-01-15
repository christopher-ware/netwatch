"""SNMP monitoring functionality."""
import asyncio
from typing import Dict, List, Optional, Any
import logging

logger = logging.getLogger(__name__)

# Common SNMP OIDs
OIDS = {
    'sysDescr': '1.3.6.1.2.1.1.1.0',
    'sysObjectID': '1.3.6.1.2.1.1.2.0',
    'sysUpTime': '1.3.6.1.2.1.1.3.0',
    'sysContact': '1.3.6.1.2.1.1.4.0',
    'sysName': '1.3.6.1.2.1.1.5.0',
    'sysLocation': '1.3.6.1.2.1.1.6.0',
    'ifNumber': '1.3.6.1.2.1.2.1.0',
    'ifDescr': '1.3.6.1.2.1.2.2.1.2',
    'ifType': '1.3.6.1.2.1.2.2.1.3',
    'ifSpeed': '1.3.6.1.2.1.2.2.1.5',
    'ifPhysAddress': '1.3.6.1.2.1.2.2.1.6',
    'ifOperStatus': '1.3.6.1.2.1.2.2.1.8',
    'ifInOctets': '1.3.6.1.2.1.2.2.1.10',
    'ifOutOctets': '1.3.6.1.2.1.2.2.1.16',
    'ifInErrors': '1.3.6.1.2.1.2.2.1.14',
    'ifOutErrors': '1.3.6.1.2.1.2.2.1.20',
    'hrSystemUptime': '1.3.6.1.2.1.25.1.1.0',
    'hrMemorySize': '1.3.6.1.2.1.25.2.2.0',
    'hrProcessorLoad': '1.3.6.1.2.1.25.3.3.1.2',
    'hrStorageDescr': '1.3.6.1.2.1.25.2.3.1.3',
    'hrStorageSize': '1.3.6.1.2.1.25.2.3.1.5',
    'hrStorageUsed': '1.3.6.1.2.1.25.2.3.1.6',
}


class SNMPMonitor:
    """SNMP-based device monitoring."""
    
    def __init__(self, config=None):
        self.config = config
        self.default_community = 'public'
        self.timeout = 2
        self.retries = 1
        self._snmp_available = self._check_snmp_available()
    
    def _check_snmp_available(self) -> bool:
        """Check if SNMP tools are available."""
        try:
            import subprocess
            result = subprocess.run(['which', 'snmpget'], capture_output=True)
            return result.returncode == 0
        except Exception:
            return False
    
    async def snmp_get(self, ip: str, oid: str, community: str = None) -> Optional[str]:
        """Perform SNMP GET operation."""
        if not self._snmp_available:
            logger.warning("SNMP tools not available")
            return None
        
        community = community or self.default_community
        
        try:
            proc = await asyncio.create_subprocess_exec(
                'snmpget', '-v2c', '-c', community, '-t', str(self.timeout),
                '-r', str(self.retries), ip, oid,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5)
            
            if proc.returncode == 0:
                output = stdout.decode().strip()
                # Parse SNMP output
                if '=' in output:
                    return output.split('=', 1)[1].strip()
            return None
        except Exception as e:
            logger.debug(f"SNMP GET failed for {ip}: {e}")
            return None
    
    async def snmp_walk(self, ip: str, oid: str, community: str = None) -> Dict[str, str]:
        """Perform SNMP WALK operation."""
        if not self._snmp_available:
            return {}
        
        community = community or self.default_community
        results = {}
        
        try:
            proc = await asyncio.create_subprocess_exec(
                'snmpwalk', '-v2c', '-c', community, '-t', str(self.timeout),
                '-r', str(self.retries), ip, oid,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
            
            if proc.returncode == 0:
                for line in stdout.decode().strip().split('\n'):
                    if '=' in line:
                        key, value = line.split('=', 1)
                        results[key.strip()] = value.strip()
        except Exception as e:
            logger.debug(f"SNMP WALK failed for {ip}: {e}")
        
        return results
    
    async def get_system_info(self, ip: str, community: str = None) -> Dict[str, Any]:
        """Get system information via SNMP."""
        info = {}
        
        # Get basic system info
        for name, oid in [
            ('description', OIDS['sysDescr']),
            ('name', OIDS['sysName']),
            ('location', OIDS['sysLocation']),
            ('contact', OIDS['sysContact']),
            ('uptime', OIDS['sysUpTime']),
        ]:
            value = await self.snmp_get(ip, oid, community)
            if value:
                info[name] = self._parse_snmp_value(value)
        
        return info
    
    async def get_interface_stats(self, ip: str, community: str = None) -> List[Dict]:
        """Get interface statistics via SNMP."""
        interfaces = []
        
        # Get interface descriptions
        descr_results = await self.snmp_walk(ip, OIDS['ifDescr'], community)
        
        for oid, descr in descr_results.items():
            # Extract interface index
            idx = oid.split('.')[-1]
            
            iface = {
                'index': idx,
                'description': self._parse_snmp_value(descr),
                'in_octets': None,
                'out_octets': None,
                'in_errors': None,
                'out_errors': None,
                'status': None
            }
            
            # Get additional stats
            in_octets = await self.snmp_get(ip, f"{OIDS['ifInOctets']}.{idx}", community)
            if in_octets:
                iface['in_octets'] = self._parse_snmp_value(in_octets)
            
            out_octets = await self.snmp_get(ip, f"{OIDS['ifOutOctets']}.{idx}", community)
            if out_octets:
                iface['out_octets'] = self._parse_snmp_value(out_octets)
            
            status = await self.snmp_get(ip, f"{OIDS['ifOperStatus']}.{idx}", community)
            if status:
                iface['status'] = 'up' if '1' in status else 'down'
            
            interfaces.append(iface)
        
        return interfaces
    
    async def get_cpu_load(self, ip: str, community: str = None) -> Optional[List[int]]:
        """Get CPU load via SNMP."""
        results = await self.snmp_walk(ip, OIDS['hrProcessorLoad'], community)
        loads = []
        for oid, value in results.items():
            try:
                load = int(self._parse_snmp_value(value))
                loads.append(load)
            except (ValueError, TypeError):
                pass
        return loads if loads else None
    
    async def get_memory_info(self, ip: str, community: str = None) -> Optional[Dict]:
        """Get memory information via SNMP."""
        mem_size = await self.snmp_get(ip, OIDS['hrMemorySize'], community)
        if mem_size:
            try:
                return {
                    'total_kb': int(self._parse_snmp_value(mem_size))
                }
            except (ValueError, TypeError):
                pass
        return None
    
    async def get_storage_info(self, ip: str, community: str = None) -> List[Dict]:
        """Get storage information via SNMP."""
        storage = []
        
        descr_results = await self.snmp_walk(ip, OIDS['hrStorageDescr'], community)
        
        for oid, descr in descr_results.items():
            idx = oid.split('.')[-1]
            
            item = {
                'index': idx,
                'description': self._parse_snmp_value(descr),
                'size': None,
                'used': None
            }
            
            size = await self.snmp_get(ip, f"{OIDS['hrStorageSize']}.{idx}", community)
            if size:
                item['size'] = self._parse_snmp_value(size)
            
            used = await self.snmp_get(ip, f"{OIDS['hrStorageUsed']}.{idx}", community)
            if used:
                item['used'] = self._parse_snmp_value(used)
            
            storage.append(item)
        
        return storage
    
    async def full_snmp_poll(self, ip: str, community: str = None) -> Dict:
        """Perform a full SNMP poll of a device."""
        return {
            'system': await self.get_system_info(ip, community),
            'interfaces': await self.get_interface_stats(ip, community),
            'cpu': await self.get_cpu_load(ip, community),
            'memory': await self.get_memory_info(ip, community),
            'storage': await self.get_storage_info(ip, community)
        }
    
    def _parse_snmp_value(self, value: str) -> Any:
        """Parse SNMP value string."""
        if not value:
            return None
        
        # Remove type prefix
        value = value.strip()
        
        # Handle different SNMP types
        if value.startswith('STRING:'):
            return value[7:].strip().strip('"')
        elif value.startswith('INTEGER:'):
            try:
                return int(value[8:].strip())
            except ValueError:
                return value[8:].strip()
        elif value.startswith('Counter32:') or value.startswith('Counter64:'):
            try:
                return int(value.split(':')[1].strip())
            except (ValueError, IndexError):
                return value
        elif value.startswith('Gauge32:'):
            try:
                return int(value[8:].strip())
            except ValueError:
                return value[8:].strip()
        elif value.startswith('Timeticks:'):
            # Parse timeticks
            return value[10:].strip()
        elif value.startswith('OID:'):
            return value[4:].strip()
        elif value.startswith('Hex-STRING:'):
            return value[11:].strip()
        
        return value
    
    async def check_snmp_available(self, ip: str, community: str = None) -> bool:
        """Check if SNMP is available on a device."""
        result = await self.snmp_get(ip, OIDS['sysDescr'], community)
        return result is not None
