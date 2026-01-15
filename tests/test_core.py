"""Tests for core module."""
import os
import tempfile
import pytest
from datetime import datetime

from netwatch.core.models import Device, DeviceType, DeviceStatus, DeviceMetadata, Link, Network, AutomationTask
from netwatch.core.database import Database
from netwatch.core.config import Config


class TestDevice:
    """Tests for Device model."""
    
    def test_device_creation(self):
        device = Device(ip_address="192.168.1.1")
        assert device.ip_address == "192.168.1.1"
        assert device.device_type == DeviceType.UNKNOWN
        assert device.status == DeviceStatus.UNKNOWN
        assert device.id is not None
    
    def test_device_to_dict(self):
        device = Device(
            ip_address="192.168.1.1",
            mac_address="00:11:22:33:44:55",
            hostname="router",
            device_type=DeviceType.ROUTER,
            status=DeviceStatus.UP
        )
        data = device.to_dict()
        assert data['ip_address'] == "192.168.1.1"
        assert data['mac_address'] == "00:11:22:33:44:55"
        assert data['device_type'] == "router"
        assert data['status'] == "up"
    
    def test_device_from_dict(self):
        data = {
            'id': 'test-id',
            'ip_address': '192.168.1.1',
            'device_type': 'server',
            'status': 'up'
        }
        device = Device.from_dict(data)
        assert device.id == 'test-id'
        assert device.ip_address == '192.168.1.1'
        assert device.device_type == DeviceType.SERVER
        assert device.status == DeviceStatus.UP


class TestDatabase:
    """Tests for Database."""
    
    @pytest.fixture
    def db(self):
        """Create a temporary database."""
        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name
        db = Database(db_path)
        yield db
        os.unlink(db_path)
    
    def test_save_and_get_device(self, db):
        device = Device(
            ip_address="192.168.1.1",
            hostname="test-device",
            device_type=DeviceType.HOST
        )
        db.save_device(device)
        
        retrieved = db.get_device(device.id)
        assert retrieved is not None
        assert retrieved.ip_address == "192.168.1.1"
        assert retrieved.hostname == "test-device"
    
    def test_get_device_by_ip(self, db):
        device = Device(ip_address="192.168.1.100")
        db.save_device(device)
        
        retrieved = db.get_device_by_ip("192.168.1.100")
        assert retrieved is not None
        assert retrieved.id == device.id
    
    def test_get_all_devices(self, db):
        for i in range(5):
            device = Device(ip_address=f"192.168.1.{i}")
            db.save_device(device)
        
        devices = db.get_all_devices()
        assert len(devices) == 5
    
    def test_delete_device(self, db):
        device = Device(ip_address="192.168.1.1")
        db.save_device(device)
        
        db.delete_device(device.id)
        
        retrieved = db.get_device(device.id)
        assert retrieved is None
    
    def test_save_and_get_metadata(self, db):
        device = Device(ip_address="192.168.1.1")
        db.save_device(device)
        
        metadata = DeviceMetadata(
            device_id=device.id,
            name="My Router",
            location="Living Room",
            tags=["network", "important"]
        )
        db.save_metadata(metadata)
        
        retrieved = db.get_metadata(device.id)
        assert retrieved is not None
        assert retrieved.name == "My Router"
        assert retrieved.location == "Living Room"
        assert "network" in retrieved.tags
    
    def test_save_and_get_task(self, db):
        task = AutomationTask(
            name="Test Task",
            script_type="shell",
            script_content="echo hello"
        )
        db.save_task(task)
        
        retrieved = db.get_task(task.id)
        assert retrieved is not None
        assert retrieved.name == "Test Task"
        assert retrieved.script_content == "echo hello"


class TestConfig:
    """Tests for Config."""
    
    def test_default_config(self):
        config = Config()
        assert config.web_port == 12000
        assert config.ping_timeout == 1.0
        assert 22 in config.default_ports
    
    def test_config_save_and_load(self):
        with tempfile.NamedTemporaryFile(suffix='.json', delete=False) as f:
            config_path = f.name
        
        try:
            config = Config()
            config.web_port = 9999
            config.save(config_path)
            
            loaded = Config.load(config_path)
            assert loaded.web_port == 9999
        finally:
            os.unlink(config_path)
