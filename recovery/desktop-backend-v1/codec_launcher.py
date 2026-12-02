"""Candidate entrypoint for the existing native shell; response-only."""
import argparse
from interface.server import make_server


def main():
    parser = argparse.ArgumentParser(description='Vera Desktop response-only backend')
    parser.add_argument('--port', type=int, default=8876)
    parser.add_argument('--ollama-url', default='http://127.0.0.1:11434')
    parser.add_argument('--no-browser', action='store_true', help='Accepted for native compatibility; no browser is opened.')
    args = parser.parse_args()
    # No transcript, vault, goal provider, external action adapter or browser activation.
    server = make_server(port=args.port, ollama_url=args.ollama_url)
    try:
        print(f'Vera Desktop Codec: http://127.0.0.1:{server.server_port}/', flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == '__main__':
    main()
