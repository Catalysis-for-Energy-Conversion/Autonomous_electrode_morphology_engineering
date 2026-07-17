from time import sleep
from typing import List

import serial

EOL = b"\r\n"
PORT_DP11 = "COM5"


class DP11Operation:
    def __init__(self, port_dp11=PORT_DP11, baudrate=9600, stopbits=1, timeout=0.5, debug=False):
        self.port = port_dp11
        self.baudrate = baudrate
        self.stopbits = stopbits
        self.timeout = timeout
        self.debug = debug
        self.ser = serial.Serial(port_dp11, baudrate, stopbits=stopbits, timeout=timeout)
        self.amount = 0.0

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
        if not raw:
            return []
        text = raw.decode("ascii", "ignore").replace("\r", "\n")
        return [ln.strip() for ln in text.split("\n") if ln.strip()]

    def _send_error_reset(self):
        """エラー時にポンプにエラーリセット指示を送る"""
        try:
            if self.debug:
                print("!! Sending error reset ;01,GE")
            self._write_line(";01,GE")
            _ = self._read_lines(wait=0.2)
        except Exception as e:  # noqa: BLE001
            print(f"!! Failed to send error reset: {e}")

    def send(self, cmd: str, wait: float = 0.5) -> str:
        try:
            self._write_line(cmd)
            lines = self._read_lines(wait)
            resp = lines[-1] if lines else ""

            if self.debug:
                print(f"<< RESP: {resp!r}")

            return resp  # noqa: TRY300
        except Exception as e:
            print(f"!! Error in send({cmd!r}): {e}")
            self._send_error_reset()
            raise

    def initialize(self):
        self.send(";01,G0")

    def set_amount(self, amount: float):
        """
        amount: 0.0001-9999 [ml]
        """
        amount = int(amount * 1000.0)

        if amount < 1 or amount > 9999999:
            errmsg = "Amount must be between 0.001 and 9999 ml"
            raise ValueError(errmsg)

        self.send(f";01,S3,{amount:07d}")
        self.amount = amount / 1000.0

    def set_speed(self, in_speed: float, out_speed: float):
        """
        in/out speed: 0-25 [ml/min]
        """
        in_speed = int(in_speed * 100)
        out_speed = int(out_speed * 100)

        if in_speed < 0 or in_speed > 2500 or out_speed < 0 or out_speed > 2500:
            errmsg = "Speed must be between 0 and 25 ml/min"
            raise ValueError(errmsg)

        self.send(f";01,S5,{in_speed:04d},{out_speed:04d}")

    def flow_with_measure(self, amount: float, direction: str = "out", in_port: int = 1, out_port: int = 2):
        """
        ポンプを動かし、指定した量を吐出する
        amount: 0.0001-9999 [ml]
        direction: "in" or "out"
        in_port: 1 - 6 (ポンプの吸引ポート)
        out_port: 1 - 6 (ポンプの吐出ポート)
        """
        if direction not in ["in", "out"]:
            errmsg = f"Invalid direction: {direction}. Must be 'in' or 'out'."
            raise ValueError(errmsg)

        if amount != self.amount:
            self.set_amount(amount)

        direction_id = "1" if direction == "in" else "2"
        self._write_line(f";01,G1,{direction_id},{in_port},{out_port}")

        try:
            while True:
                lines = self._read_lines(wait=0.2)
                if self.debug and lines:
                    print(f"<< {lines}")
                if any(line.strip() == ";01,F2" for line in lines):
                    if self.debug:
                        print("Flow completed successfully.")
                    break

        except Exception as e:
            print(f"!! Error during flow: {e}")
            self._send_error_reset()
            raise


if __name__ == "__main__":
    dp11 = DP11Operation(debug=True)
    dp11.set_amount(1.23)  # Set amount to 10 ml
    dp11.set_speed(25, 25)  # Set speed to 5 ml/min for both in and out
    sleep(2)  # Wait for the pump to stabilize
    dp11.flow_with_measure(3.23, direction="out", in_port=1, out_port=3)  # Flow out 10 ml
