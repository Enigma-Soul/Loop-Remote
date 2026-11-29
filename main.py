import argparse
import ssl
from pathlib import Path

import uvicorn

from libs.loop_remote import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("service", choices=("loop", "bridge"))
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--credentials", required=True, type=Path)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8443, type=int)
    args = parser.parse_args()
    uvicorn.run(
        create_app(args.service, args.db, args.credentials),
        host=args.host,
        port=args.port,
        ssl_certfile=args.cert,
        ssl_keyfile=args.key,
        ssl_version=ssl.PROTOCOL_TLS_SERVER,
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
