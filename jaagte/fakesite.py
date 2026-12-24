"""A website that fails on purpose, for the tests and the demo.

    python -m jaagte.fakesite 9000
    curl localhost:9000/_mode/error     # everything now answers 500

Modes: ok, error (500), slow (never answers), drop (closes the connection).
`/_script/ok,error,ok` plays modes one request at a time, then returns to the mode set.
"""

import asyncio
import sys
from collections import deque

MODES = ("ok", "error", "slow", "drop")


class FakeSite:
    def __init__(self, mode: str = "ok") -> None:
        self.mode = mode
        self.script: deque[str] = deque()
        self.hits = 0
        self._server: asyncio.Server | None = None

    async def start(self, host: str = "127.0.0.1", port: int = 0) -> str:
        self._server = await asyncio.start_server(self._handle, host, port)
        return f"http://{host}:{self._server.sockets[0].getsockname()[1]}/"

    async def stop(self) -> None:
        self._server.close()

    def _control(self, path: str) -> bool:
        kind, _, value = path.strip("/").partition("/")
        if kind == "_mode" and value in MODES:
            self.mode = value
            self.script.clear()
            return True
        if kind == "_script" and all(m in MODES for m in value.split(",")):
            self.script = deque(value.split(","))
            return True
        return False

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            path = head.split(b" ", 2)[1].decode()
            if path.startswith("/_"):
                done = self._control(path)
                self._answer(writer, "200 OK" if done else "400 Bad Request", self.mode)
            else:
                self.hits += 1
                mode = self.script.popleft() if self.script else self.mode
                if mode == "slow":
                    await reader.read()  # until the client gives up
                elif mode == "error":
                    self._answer(writer, "500 Internal Server Error", "broken on purpose")
                elif mode == "ok":
                    self._answer(writer, "200 OK", "all is well")
            await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError, IndexError):
            pass
        finally:
            writer.close()

    @staticmethod
    def _answer(writer: asyncio.StreamWriter, status: str, text: str) -> None:
        body = f"{text}\n".encode()
        writer.write(
            f"HTTP/1.1 {status}\r\nContent-Type: text/plain\r\n"
            f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            + body
        )


async def _main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    print("fake website on", await FakeSite().start("0.0.0.0", port), flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_main())
