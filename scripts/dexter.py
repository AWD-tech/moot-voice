"""Connect Moot to a local Dexter-1 runtime without reading user integrations."""
from pathlib import Path
import os
import anyio
from dexter_client.address import ServerAddress
from dexter_mcp.adapters import select_system
from dexter_mcp.server import App, serve
from dexter_setup.flow import Configuration, Source
from dexter_setup.local_server import LocalServer, LOCAL_HOST, LOCAL_PORT
from dexter_setup.settings import DEFAULT_OWN_URL


def main():
    root = Path(__file__).resolve().parent
    logs = root / "logs"
    os.environ["HF_HUB_OFFLINE"] = "1"
    system = select_system(data_dir=root, logs=logs)
    config = Configuration(Source.ENVIRONMENT, ServerAddress(DEFAULT_OWN_URL, None), True, None)
    app = App(system, root, logs, config, None, local_start_s=170)
    runtime = app.local
    # Use the virtual environment built from the reviewed server lockfile.
    command = [str(root / "src/server/.venv/bin/dexter-server"), "serve",
               "--host", LOCAL_HOST, "--port", str(LOCAL_PORT),
               "--device", runtime.hooks.device()]
    runtime.server = LocalServer(runtime.hooks, command, logs)
    anyio.run(serve, app)


if __name__ == "__main__":
    main()
