"""Configuration management for NetWatch."""
import os
import json
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass, field


@dataclass
class Config:
    """Application configuration."""
    # Database
    db_path: str = "netwatch.db"
    
    # Network discovery
    scan_interval: int = 300  # seconds
    ping_timeout: float = 1.0
    ping_count: int = 3
    port_scan_timeout: float = 0.5
    default_ports: list = field(default_factory=lambda: [
        22, 23, 25, 53, 80, 110, 143, 443, 445, 993, 995,
        3306, 3389, 5432, 5900, 8080, 8443
    ])
    
    # Monitoring
    monitor_interval: int = 60  # seconds
    alert_threshold_latency: float = 100.0  # ms
    alert_threshold_packet_loss: float = 5.0  # percent
    
    # Traffic analysis
    traffic_sample_interval: int = 10  # seconds
    traffic_history_hours: int = 24
    
    # Packet capture
    capture_buffer_size: int = 65536
    max_capture_packets: int = 10000
    
    # Web interface
    web_host: str = "0.0.0.0"
    web_port: int = 12000
    
    # Automation
    max_script_runtime: int = 300  # seconds
    script_sandbox: bool = True
    
    # OUI database for vendor lookup
    oui_db_path: str = "oui.json"
    
    @classmethod
    def load(cls, config_path: Optional[str] = None) -> 'Config':
        """Load configuration from file."""
        config = cls()
        
        if config_path is None:
            config_path = os.environ.get('NETWATCH_CONFIG', 'netwatch_config.json')
        
        path = Path(config_path)
        if path.exists():
            with open(path, 'r') as f:
                data = json.load(f)
                for key, value in data.items():
                    if hasattr(config, key):
                        setattr(config, key, value)
        
        return config
    
    def save(self, config_path: Optional[str] = None) -> None:
        """Save configuration to file."""
        if config_path is None:
            config_path = os.environ.get('NETWATCH_CONFIG', 'netwatch_config.json')
        
        data = {
            'db_path': self.db_path,
            'scan_interval': self.scan_interval,
            'ping_timeout': self.ping_timeout,
            'ping_count': self.ping_count,
            'port_scan_timeout': self.port_scan_timeout,
            'default_ports': self.default_ports,
            'monitor_interval': self.monitor_interval,
            'alert_threshold_latency': self.alert_threshold_latency,
            'alert_threshold_packet_loss': self.alert_threshold_packet_loss,
            'traffic_sample_interval': self.traffic_sample_interval,
            'traffic_history_hours': self.traffic_history_hours,
            'capture_buffer_size': self.capture_buffer_size,
            'max_capture_packets': self.max_capture_packets,
            'web_host': self.web_host,
            'web_port': self.web_port,
            'max_script_runtime': self.max_script_runtime,
            'script_sandbox': self.script_sandbox,
            'oui_db_path': self.oui_db_path
        }
        
        with open(config_path, 'w') as f:
            json.dump(data, f, indent=2)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert config to dictionary."""
        return {
            'db_path': self.db_path,
            'scan_interval': self.scan_interval,
            'ping_timeout': self.ping_timeout,
            'ping_count': self.ping_count,
            'port_scan_timeout': self.port_scan_timeout,
            'default_ports': self.default_ports,
            'monitor_interval': self.monitor_interval,
            'alert_threshold_latency': self.alert_threshold_latency,
            'alert_threshold_packet_loss': self.alert_threshold_packet_loss,
            'traffic_sample_interval': self.traffic_sample_interval,
            'traffic_history_hours': self.traffic_history_hours,
            'capture_buffer_size': self.capture_buffer_size,
            'max_capture_packets': self.max_capture_packets,
            'web_host': self.web_host,
            'web_port': self.web_port,
            'max_script_runtime': self.max_script_runtime,
            'script_sandbox': self.script_sandbox,
            'oui_db_path': self.oui_db_path
        }
