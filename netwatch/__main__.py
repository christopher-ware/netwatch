"""Main entry point for NetWatch."""
import argparse
import asyncio
import logging
import sys

import uvicorn

from .core.config import Config
from .api.server import create_app


def setup_logging(level: str = "INFO"):
    """Configure logging."""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='NetWatch - Network Monitoring and Topology Mapping'
    )
    parser.add_argument(
        '--host', '-H',
        default='0.0.0.0',
        help='Host to bind to (default: 0.0.0.0)'
    )
    parser.add_argument(
        '--port', '-p',
        type=int,
        default=12000,
        help='Port to bind to (default: 12000)'
    )
    parser.add_argument(
        '--config', '-c',
        help='Path to configuration file'
    )
    parser.add_argument(
        '--db',
        default='netwatch.db',
        help='Path to database file (default: netwatch.db)'
    )
    parser.add_argument(
        '--log-level', '-l',
        default='INFO',
        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
        help='Logging level (default: INFO)'
    )
    parser.add_argument(
        '--discover',
        action='store_true',
        help='Run network discovery on startup'
    )
    
    args = parser.parse_args()
    
    # Setup logging
    setup_logging(args.log_level)
    logger = logging.getLogger('netwatch')
    
    # Load configuration
    config = Config.load(args.config)
    config.web_host = args.host
    config.web_port = args.port
    config.db_path = args.db
    
    logger.info(f"Starting NetWatch on {args.host}:{args.port}")
    
    # Create FastAPI app
    app = create_app(config)
    
    # Run with uvicorn
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level=args.log_level.lower()
    )


if __name__ == '__main__':
    main()
