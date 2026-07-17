# import sys
# sys.path.append("/Users/ituke/research/ituke-dev/matmo/proj/ph_auto/pump")

from pathlib import Path
from time import sleep

import yaml

from dp11 import DP11Operation  # noqa: E402
from va21 import VA21Operation  # noqa: E402
from vol import compute_vol  # noqa: E402

PORTVA21 = "COM4"
PORTDP11 = "COM5"


class PumpOperation:
    def __init__(  # noqa: PLR0913
        self,
        port_va21=PORTVA21,
        port_dp11=PORTDP11,
        baudrate=9600,
        stopbits=1,
        timeout=0.2,
        in_dp11: int = 1,
        initial_sol: str = "none",
        purge_mode: str = "uni",  # or "each",
        purge_speed: float = 4,  # 吸引速度（デフォルト5、YAMLから読み込み可能）
        air_purge_amount: float = 3,  # 空気洗浄量（デフォルト10 mL）
        air_purge_speed: float = 25,  # 空気洗浄速度（デフォルト25 mL/min）
        air_stir_amount: float = 5,  # 空気攪拌量（デフォルト5 mL）
        air_stir_speed: float = 25,  # 空気攪拌速度（デフォルト25 mL/min）
        config_solutions={  # noqa: B006
            "pre1": {"in": 1, "out": 5, "waste": None}, # 1M CuSO4
            "pre2": {"in": 3, "out": 3, "waste": None}, # 0.5M H2SO54
            "wash_act": {"in": 5, "out": 4, "waste": None}, 
            "wash_dep": {"in": 2, "out": 2, "waste": None},
            "wash": {"in": 4, "out": 99, "waste": None},
            "waste": {"in": None, "out": 4, "waste": None},
            "air": {"in": 6, "out": 4, "waste": None},  # 空気洗浄用
            "air_stir": {"in": 6, "out": 6, "waste": None},  # 空気攪拌用
        },
        config_tubes={  # noqa: B006
            "pre1": {"in": {"radius": 1.5, "length": 600}, "out": {"radius": 1.5, "length": 600}},
            "pre2": {"in": {"radius": 1.5, "length": 390}, "out": {"radius": 1.5, "length": 710}},
            "wash_act": {"in": {"radius": 1.5, "length": 665}, "out": {"radius": 1.5, "length": 560}},
            "wash_dep": {"in": {"radius": 1.5, "length": 575}, "out": {"radius": 1.5, "length": 900}},
            "wash": {"in": {"radius": 1.5, "length": 485}, "out": {"radius": 1.5, "length": 505}},
            "connection": {"radius": 1.5, "length": 390},
        },
        debug=False,
    ):
        self.va21 = VA21Operation(port_va21, baudrate, stopbits, timeout, debug)
        self.dp11 = DP11Operation(port_dp11, baudrate, stopbits, timeout, debug)
        self.in_dp11 = in_dp11
        self.initial_sol = initial_sol
        self.last_sol = self.initial_sol
        self.purge_mode = purge_mode
        self.config_tubes = config_tubes

        self.purge_amount = compute_vol(
            radius=self.config_tubes["connection"]["radius"],
            length=self.config_tubes["connection"]["length"],
        )
        self.purge_speed = purge_speed  # 引数から設定（デフォルト5、YAMLから読み込み可能）
        self.air_purge_amount = air_purge_amount  # 空気洗浄量
        self.air_purge_speed = air_purge_speed    # 空気洗浄速度
        self.air_stir_amount = air_stir_amount    # 空気攪拌量
        self.air_stir_speed = air_stir_speed      # 空気攪拌速度

        self.config_solutions = config_solutions

        # check if the ports are duplicated
        # None値を除外してチェック
        in_ports = [config["in"] for config in self.config_solutions.values() if config["in"] is not None]
        out_ports = [config["out"] for config in self.config_solutions.values() if config["out"] is not None]

        # airとair_stirは同じ入力ポート（VA21 port 6）を共有することを許可
        in_ports_for_check = []
        for sol_name, config in self.config_solutions.items():
            if config["in"] is not None:
                # airとair_stirが同じポート（6）を使うのは許可
                if sol_name in ["air", "air_stir"] and config["in"] == 6:
                    # 最初の1回だけ追加
                    if 6 not in in_ports_for_check:
                        in_ports_for_check.append(config["in"])
                else:
                    in_ports_for_check.append(config["in"])

        # wasteは入力ポートなし（None）なので、out_portsのみチェック
        # air、air_stirは同じ出力ポート（DP11 port 4 or 6）を共有可能
        out_ports_for_check = []
        for sol_name, config in self.config_solutions.items():
            if config["out"] is not None:
                # waste、air、air_stirが同じポートを使うのは許可
                if sol_name in ["waste", "air", "air_stir"] and config["out"] in [4, 6]:
                    # 該当ポートが未登録なら追加
                    if config["out"] not in out_ports_for_check:
                        out_ports_for_check.append(config["out"])
                else:
                    out_ports_for_check.append(config["out"])

        assert len(in_ports_for_check) == len(set(in_ports_for_check)), "Input ports must be unique (except air and air_stir sharing port 6)"
        assert len(out_ports_for_check) == len(set(out_ports_for_check)), "Output ports must be unique (except waste, air, and air_stir sharing ports)"

        # check if the ports are valid
        assert self.in_dp11 not in out_ports, "Output port 1 is reserved for the DP-11 pump"

        # self.initialize()
        # sleep(1)

    def change_port(self, position: int = 1):  # type: ignore
        self.va21.change_port(position)

    def pump_flow(self, speed: float, amount: float, in_port: int = 1, out_port: int = 2):
        self.va21.change_port(in_port)
        sleep(3)  # バルブ切り替え待機時間を2秒→3秒に延長（E:-07対策）

        self.dp11.set_speed(speed, speed)
        sleep(0.5)

        self.dp11.set_amount(amount)
        sleep(0.5)

        self.dp11.flow_with_measure(amount, direction="out", in_port=self.in_dp11, out_port=out_port)

    def initialize(self, filling=False):
        self.va21.initialize()
        self.dp11.initialize()

        if filling:
            self.init_filling()

    def init_filling(self):
        """
        チューブに溶液を充填する。
        これをすることで、最初から溶液を流すことができる。
        "waste" には溶液を充填しない。
        """

        sol_labels = list(self.config_solutions.keys())
        sol_labels.remove("waste_A")

        for label in sol_labels:
            if label == "connection":
                vol = self.purge_amount
            else:
                in_vol = compute_vol(
                    radius=self.config_tubes[label]["in"]["radius"],
                    length=self.config_tubes[label]["in"]["length"],
                )
                out_vol = compute_vol(
                    radius=self.config_tubes[label]["out"]["radius"],
                    length=self.config_tubes[label]["out"]["length"],
                )
                vol = in_vol + out_vol

            self.pour(speed=self.purge_speed, amount=vol, sol_label=label, if_filling=False, if_wash=False)
            self.pour(
                speed=self.purge_speed,
                amount=self.purge_amount,
                sol_label="wash",
                if_filling=False,
                if_wash=False,
            )

        self.last_sol = None

    def filling(self, filling: str = "pre1"):
        """
        連結部に溶液を充填する。

        purge_mode が "uni" の場合は waste ポートに排出する。
        purge_mode が "each" の場合は、各溶液の waste ポートに排出する。
        """

        if self.purge_mode == "uni":
            out_port = self.config_solutions["waste"]["out"]

        elif self.purge_mode == "each":
            out_port = self.config_solutions[filling]["waste"]

        else:
            err_msg = f"Invalid purge mode: {self.purge_mode}. Use 'uni' or 'each'."
            raise ValueError(err_msg)

        self.pump_flow(
            self.purge_speed,
            self.purge_amount,
            in_port=self.config_solutions[filling]["in"],
            out_port=out_port,
        )

    def wash(self):
        """
        連結部を洗浄する。
        洗浄中は溶液を waste ポートに排出する。
        速度は25 mL/min（最大速度）で実行。
        """

        assert "wash" in self.config_solutions, "Wash solution configuration is missing"

        self.pump_flow(
            25,  # 最大速度で洗浄
            self.purge_amount + 1,
            in_port=self.config_solutions["wash"]["in"],
            out_port=self.config_solutions["waste"]["out"],
        )

    def air_purge(self, amount: float = None, speed: float = None):
        """
        空気で配管を洗浄する。
        固形物の除去に効果的。
        wash()の後に実行することで、より徹底的な洗浄が可能。
        
        Args:
            amount: 空気の吸引量 [mL]（Noneの場合はair_purge_amountを使用）
            speed: 吸引速度 [mL/min]（Noneの場合はair_purge_speedを使用）
        """
        assert "air" in self.config_solutions, "Air purge configuration is missing"
        
        if amount is None:
            amount = self.air_purge_amount
        
        if speed is None:
            speed = self.air_purge_speed
        
        print(f"  [Air Purge] Purging with air: {amount} mL at {speed} mL/min")
        
        self.pump_flow(
            speed,
            amount,
            in_port=self.config_solutions["air"]["in"],
            out_port=self.config_solutions["air"]["out"],
        )
        
        print(f"  [Air Purge] Complete")

    def air_stir(self, amount: float = None, speed: float = None):
        """
        空気で電着液を攪拌する。
        硫酸銅と硫酸を注入した後に使用し、溶液を均一にする。
        
        Args:
            amount: 空気の吸引量 [mL]（Noneの場合はair_stir_amountを使用）
            speed: 吸引速度 [mL/min]（Noneの場合はair_stir_speedを使用）
        """
        assert "air_stir" in self.config_solutions, "Air stirring configuration is missing"
        
        if amount is None:
            amount = self.air_stir_amount
        
        if speed is None:
            speed = self.air_stir_speed
        
        print(f"  [Air Stir] Stirring with air: {amount} mL at {speed} mL/min")
        
        self.pump_flow(
            speed,
            amount,
            in_port=self.config_solutions["air_stir"]["in"],
            out_port=self.config_solutions["air_stir"]["out"],
        )
        
        print(f"  [Air Stir] Complete")

    def purge(self):
        """
        連結部の溶液を排出する
        """

        # 連結部に残った溶液を排出する
        self.pump_flow(
            self.purge_speed,
            self.purge_amount,
            in_port=self.config_solutions["waste"]["in"],
            out_port=self.config_solutions["waste"]["out"],
        )

    def pour(
        self,
        speed: float,
        amount: float,
        sol_label: str = "pre1",
        if_filling: bool = True,
        if_wash: bool = False,
    ):
        """
        任意の溶液を指定してポンプを動かす。
        solution: "acid" or "base"
        """
        if if_wash:
            self.wash()

        if self.last_sol != sol_label and if_filling:
            self.filling(sol_label)

        self.pump_flow(
            speed,
            amount,
            in_port=self.config_solutions[sol_label]["in"],
            out_port=self.config_solutions[sol_label]["out"],
        )
        self.last_sol = sol_label


def load_pump_from_yaml(config_path: Path) -> PumpOperation:
    """
    YAMLファイルから設定を読み込み、PumpOperationインスタンスを返す。

    Args:
        config_path (str | Path): 設定YAMLファイルのパス

    Returns:
        PumpOperation: 設定を反映したポンプ操作クラスのインスタンス
    """
    # ファイル読み込み
    with config_path.open("r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    # YAMLから必要な設定を抽出
    ports = config.get("ports", {})
    purge_mode = config.get("purge_mode", "uni")
    purge_speed = config.get("purge_speed", 5)  # デフォルト5 mL/min
    air_purge_amount = config.get("air_purge_amount", 10)  # デフォルト10 mL
    air_purge_speed = config.get("air_purge_speed", 25)  # デフォルト25 mL/min
    air_stir_amount = config.get("air_stir_amount", 5)  # デフォルト5 mL
    air_stir_speed = config.get("air_stir_speed", 25)  # デフォルト25 mL/min
    solutions = config.get("solutions", {})
    tubes = config.get("tubes", {})

    # PumpOperationの生成
    return PumpOperation(
        port_va21=ports.get("va21"),
        port_dp11=ports.get("dp11"),
        purge_mode=purge_mode,
        purge_speed=purge_speed,  # YAMLから読み込んだ値を渡す
        air_purge_amount=air_purge_amount,  # YAMLから読み込んだ値を渡す
        air_purge_speed=air_purge_speed,    # YAMLから読み込んだ値を渡す
        air_stir_amount=air_stir_amount,    # YAMLから読み込んだ値を渡す
        air_stir_speed=air_stir_speed,      # YAMLから読み込んだ値を渡す
        config_solutions=solutions,
        config_tubes=tubes,
        debug=False,
    )


def _main():
    pump = PumpOperation(
        config_solutions={
            "pre1": {"in": 1, "out": 5, "waste": None},
            "pre2": {"in": 3, "out": 3, "waste": None},
            "wash_act": {"in": 5, "out": 4, "waste": None},
            "wash_dep": {"in": 2, "out": 2, "waste": None},
            "wash": {"in": 4, "out": 99, "waste": None},
            "waste": {"in": None, "out": 5, "waste": None},
        },
        config_tubes={
            "pre1": {"in": {"radius": 1.5, "length": 600}, "out": {"radius": 1.5, "length": 600}},
            "pre2": {"in": {"radius": 1.5, "length": 700}, "out": {"radius": 1.5, "length": 550}},
            "wash_act": {"in": {"radius": 1.5, "length": 600}, "out": {"radius": 1.5, "length": 560}},
            "wash_dep": {"in": {"radius": 1.5, "length": 700}, "out": {"radius": 1.5, "length": 900}},
            "wash": {"in": {"radius": 1.5, "length": 500}, "out": {"radius": 1.5, "length": 500}},
            "connection": {"radius": 1.5, "length": 230},
        },
        debug=False,
    )

    pump.initialize(filling=False)
    print("initialized")
    # pump.pour(speed=25, amount=2.0, sol_label="waste", if_wash=False)
    pump.pour(speed=25, amount=7.0, sol_label="base", if_wash=False)
    pump.pour(speed=25, amount=7.0, sol_label="acid", if_wash=False)


if __name__ == "__main__":
    pump = load_pump_from_yaml(Path("settings2.yml"))
    pump.initialize(filling=False)
    print("Pump initialized from YAML config.")
    # pump.pour(speed=25, amount=25, sol_label="wash_dep", if_wash=False)
    i = 1
    for i in range(1):
        pump.pour(speed=25, amount=1.0, sol_label="pre1", if_wash=False)
        pump.air_purge()
        pump.wash()
        pump.air_purge()
        pump.pour(speed=25, amount=24, sol_label="pre2", if_wash=False)
        pump.air_purge()
        pump.wash()
        pump.air_purge()
        pump.pour(speed=25, amount=20, sol_label="air_stir", if_wash=False)
        
        #pump.air_stir()
    print("Finished")