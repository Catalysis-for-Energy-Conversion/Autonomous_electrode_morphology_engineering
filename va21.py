from time import sleep
from typing import List

import serial

EOL = b"\r\n"
PORTVA21 = "COM4"


class VA21Operation:
    def __init__(self, port_va21=PORTVA21, baudrate=9600, stopbits=1, timeout=0.5, debug=False):
        self.port = port_va21
        self.baudrate = baudrate
        self.stopbits = stopbits
        self.timeout = timeout
        self.debug = debug
        self.ser = serial.Serial(port_va21, baudrate, stopbits=stopbits, timeout=timeout)

    def _write_line(self, cmd: str):
        pkt = cmd.encode("ascii") + EOL
        if self.debug:
            print(f">> {cmd!r}")
        self.ser.write(pkt)
        self.ser.flush()

    def _read_lines(self, wait: float = 0.5) -> List[str]:  # noqa: FA100
        """
        返ってきたデータを全部読み、CRLF で区切って非空行だけ返す
        """
        sleep(wait)
        raw = self.ser.read_all()
        # if self.debug:
        #     print(f"<< RAW({len(raw)}): {raw!r}")
        if not raw:
            return []
        text = raw.decode("ascii", "ignore").replace("\r", "\n")
        return [ln.strip() for ln in text.split("\n") if ln.strip()]

    def send(self, cmd: str, wait: float = 0.5) -> str:
        self._write_line(cmd)
        lines = self._read_lines(wait)
        resp = lines[-1] if lines else ""
        if self.debug:
            print(f"<< RESP: {resp!r}")
        return resp

    def initialize(self):
        self.send(";01,I")
        self.reset_port()
        sleep(2)

    def reset_port(self):
        self.send(";01,R")

    def change_port(self, position: int = 2):
        self.send(f";01,C0,0{position}")


if __name__ == "__main__":
    va = VA21Operation(debug=True)
    va.initialize()
    # va.to_one()
    # sleep(5)
    va.change_port(3)
    sleep(2)
    va.change_port(1)
    va.ser.close()
