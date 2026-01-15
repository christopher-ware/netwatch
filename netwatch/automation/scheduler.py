"""Task scheduling for automation."""
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Callable
import logging
import re

from ..core.models import AutomationTask
from ..core.database import Database
from .executor import AutomationExecutor

logger = logging.getLogger(__name__)


class TaskScheduler:
    """Schedule and manage automation task execution."""
    
    def __init__(self, db: Database, executor: AutomationExecutor):
        self.db = db
        self.executor = executor
        self._running = False
        self._scheduled_tasks: Dict[str, asyncio.Task] = {}
        self._event_handlers: Dict[str, List[str]] = {}  # event_type -> [task_ids]
    
    async def start(self):
        """Start the scheduler."""
        self._running = True
        logger.info("Task scheduler started")
        
        # Load and schedule all enabled tasks
        tasks = self.db.get_all_tasks()
        for task in tasks:
            if task.enabled:
                self._schedule_task(task)
        
        # Run scheduler loop
        while self._running:
            try:
                await asyncio.sleep(60)  # Check every minute
                await self._check_scheduled_tasks()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scheduler error: {e}")
    
    def stop(self):
        """Stop the scheduler."""
        self._running = False
        
        # Cancel all scheduled tasks
        for task_id, async_task in self._scheduled_tasks.items():
            async_task.cancel()
        self._scheduled_tasks.clear()
        
        logger.info("Task scheduler stopped")
    
    def _schedule_task(self, task: AutomationTask):
        """Schedule a task based on its trigger configuration."""
        if task.trigger_type == 'schedule':
            self._schedule_cron_task(task)
        elif task.trigger_type == 'event':
            self._register_event_handler(task)
        # Manual tasks don't need scheduling
    
    def _schedule_cron_task(self, task: AutomationTask):
        """Schedule a task with cron-like timing."""
        config = task.trigger_config
        
        # Simple interval-based scheduling
        interval = config.get('interval')  # in seconds
        if interval:
            async def run_periodic():
                while self._running:
                    try:
                        await asyncio.sleep(interval)
                        if task.enabled:
                            logger.info(f"Running scheduled task: {task.name}")
                            await self.executor.execute_task(task.id)
                    except asyncio.CancelledError:
                        break
                    except Exception as e:
                        logger.error(f"Error running task {task.name}: {e}")
            
            self._scheduled_tasks[task.id] = asyncio.create_task(run_periodic())
        
        # Cron expression support
        cron_expr = config.get('cron')
        if cron_expr:
            async def run_cron():
                while self._running:
                    try:
                        next_run = self._get_next_cron_time(cron_expr)
                        if next_run:
                            wait_seconds = (next_run - datetime.now()).total_seconds()
                            if wait_seconds > 0:
                                await asyncio.sleep(wait_seconds)
                                if task.enabled:
                                    logger.info(f"Running cron task: {task.name}")
                                    await self.executor.execute_task(task.id)
                        else:
                            await asyncio.sleep(60)
                    except asyncio.CancelledError:
                        break
                    except Exception as e:
                        logger.error(f"Error running cron task {task.name}: {e}")
            
            self._scheduled_tasks[task.id] = asyncio.create_task(run_cron())
    
    def _register_event_handler(self, task: AutomationTask):
        """Register a task as an event handler."""
        config = task.trigger_config
        event_type = config.get('event_type')
        
        if event_type:
            if event_type not in self._event_handlers:
                self._event_handlers[event_type] = []
            self._event_handlers[event_type].append(task.id)
            logger.info(f"Registered task {task.name} for event: {event_type}")
    
    async def trigger_event(self, event_type: str, context: Dict = None):
        """Trigger an event and run associated tasks."""
        task_ids = self._event_handlers.get(event_type, [])
        
        for task_id in task_ids:
            task = self.db.get_task(task_id)
            if task and task.enabled:
                # Check event filters
                if self._matches_event_filter(task, context):
                    logger.info(f"Event {event_type} triggered task: {task.name}")
                    await self.executor.execute_task(task_id, context)
    
    def _matches_event_filter(self, task: AutomationTask, context: Dict) -> bool:
        """Check if event context matches task filters."""
        config = task.trigger_config
        filters = config.get('filters', {})
        
        if not filters:
            return True
        
        for key, expected in filters.items():
            actual = context.get(key) if context else None
            if actual != expected:
                return False
        
        return True
    
    def _get_next_cron_time(self, cron_expr: str) -> Optional[datetime]:
        """Parse cron expression and get next run time."""
        # Simple cron parser (minute hour day month weekday)
        # Supports: * for any, specific numbers, */n for intervals
        
        try:
            parts = cron_expr.split()
            if len(parts) != 5:
                return None
            
            minute, hour, day, month, weekday = parts
            now = datetime.now()
            
            # Start from next minute
            next_time = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
            
            # Simple implementation: find next matching time within 24 hours
            for _ in range(24 * 60):
                if self._matches_cron_field(minute, next_time.minute) and \
                   self._matches_cron_field(hour, next_time.hour) and \
                   self._matches_cron_field(day, next_time.day) and \
                   self._matches_cron_field(month, next_time.month) and \
                   self._matches_cron_field(weekday, next_time.weekday()):
                    return next_time
                next_time += timedelta(minutes=1)
            
            return None
            
        except Exception as e:
            logger.error(f"Error parsing cron expression: {e}")
            return None
    
    def _matches_cron_field(self, pattern: str, value: int) -> bool:
        """Check if a value matches a cron field pattern."""
        if pattern == '*':
            return True
        
        if pattern.startswith('*/'):
            interval = int(pattern[2:])
            return value % interval == 0
        
        if ',' in pattern:
            values = [int(v) for v in pattern.split(',')]
            return value in values
        
        if '-' in pattern:
            start, end = pattern.split('-')
            return int(start) <= value <= int(end)
        
        return value == int(pattern)
    
    async def _check_scheduled_tasks(self):
        """Check and clean up scheduled tasks."""
        # Remove completed or cancelled tasks
        completed = [
            task_id for task_id, async_task in self._scheduled_tasks.items()
            if async_task.done()
        ]
        for task_id in completed:
            del self._scheduled_tasks[task_id]
        
        # Re-schedule any tasks that should be running but aren't
        tasks = self.db.get_all_tasks()
        for task in tasks:
            if task.enabled and task.trigger_type == 'schedule':
                if task.id not in self._scheduled_tasks:
                    self._schedule_task(task)
    
    def add_task(self, task: AutomationTask):
        """Add a new task to the scheduler."""
        if task.enabled:
            self._schedule_task(task)
    
    def remove_task(self, task_id: str):
        """Remove a task from the scheduler."""
        if task_id in self._scheduled_tasks:
            self._scheduled_tasks[task_id].cancel()
            del self._scheduled_tasks[task_id]
        
        # Remove from event handlers
        for event_type, task_ids in self._event_handlers.items():
            if task_id in task_ids:
                task_ids.remove(task_id)
    
    def update_task(self, task: AutomationTask):
        """Update a task in the scheduler."""
        self.remove_task(task.id)
        if task.enabled:
            self._schedule_task(task)
    
    def get_scheduled_tasks(self) -> List[Dict]:
        """Get list of currently scheduled tasks."""
        result = []
        for task_id in self._scheduled_tasks:
            task = self.db.get_task(task_id)
            if task:
                result.append({
                    'id': task.id,
                    'name': task.name,
                    'trigger_type': task.trigger_type,
                    'trigger_config': task.trigger_config,
                    'last_run': task.last_run.isoformat() if task.last_run else None
                })
        return result
    
    def get_event_handlers(self) -> Dict[str, List[str]]:
        """Get registered event handlers."""
        return self._event_handlers.copy()


# Common event types
EVENT_TYPES = {
    'device_up': 'Triggered when a device comes online',
    'device_down': 'Triggered when a device goes offline',
    'status_change': 'Triggered when device status changes',
    'high_latency': 'Triggered when latency exceeds threshold',
    'packet_loss': 'Triggered when packet loss exceeds threshold',
    'new_device': 'Triggered when a new device is discovered',
    'port_change': 'Triggered when open ports change on a device',
    'service_down': 'Triggered when a monitored service goes down'
}
