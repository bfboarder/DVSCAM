"""Start the server:  python -m server  [--config path/to/config.yaml] [--port 8000]"""
import argparse
import logging

from .app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="DVSCAM server")
    parser.add_argument("--config", help="path to config.yaml")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--debug", action="store_true", help="reload on code changes (only on your PC)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app = create_app(args.config)
    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)


if __name__ == "__main__":
    main()
