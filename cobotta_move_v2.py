import pybcapclient.bcapclient as bcapclient
import json
import os
import time
import argparse
    #import digitalout_contec
    #import digital_stop_contec

CONFIG_PATH = "config/robot_tasks.json"

class CobottaController:
        def __init__(self, host="192.168.0.2", port=5007, timeout=2000): ##host ip address should be modified..
            self.host = host
            self.port = port
            self.timeout = timeout
            self.client = bcapclient.BCAPClient(self.host, self.port, self.timeout)
            self.client.service_start("")
            
            self.hctrl = None
            self.hrobot = None
            
        def connect(self):
            self.hctrl = self.client.controller_connect("", "CaoProv.DENSO.VRC", "localhost", "@IfNotMember")
            print("Connected to RC8")
            self.hrobot = self.client.controller_getrobot(self.hctrl, "Arm", "@IfNotMember")
            
            self.client.robot_execute(self.hrobot, "TakeArm", [0, 0])
            print("TakeArm")
            
            self.client.robot_execute(self.hrobot, "ExtSpeed", [50, 25, 25])
            print("Set External Speed [50, 25, 25]")
            
        def disconnect(self):
            self.client.robot_execute(self.hrobot, "GiveArm", None)
            print("GiveArm")
            
            if self.hrobot:
                self.client.robot_release(self.hrobot)
                print("Released Robot Handle")
            if self.hctrl:
                self.client.controller_disconnect(self.hctrl)
                print("Released Controller")
            self.client.service_stop()
            print("B-CAP service Stopped")
        
        def arm_move(self, pos, speed=None):
            """
            アームを指定位置に移動する
            
            Args:
                pos: 位置データ [x, y, z, rx, ry, rz, lcomp] または [x, y, z, rx, ry, rz, lcomp, speed]
                speed: 移動速度 [%]（Noneの場合はposから取得、またはデフォルト50%）
            """
            # lcompを取得（最後から1番目または2番目）
            if len(pos) >= 8:
                # 形式: [x, y, z, rx, ry, rz, lcomp, speed]
                lcomp = pos[-2]
                speed_from_pos = pos[-1]
                pos_coords = pos[:-2]
            elif len(pos) >= 7:
                # 形式: [x, y, z, rx, ry, rz, lcomp]
                lcomp = pos[-1]
                speed_from_pos = None
                pos_coords = pos[:-1]
            else:
                raise ValueError(f"Invalid position data length: {len(pos)}. Expected at least 7 elements.")
            
            # 速度の優先順位: 1. 引数のspeed, 2. posから取得, 3. デフォルト50
            if speed is None:
                speed = speed_from_pos if speed_from_pos is not None else 50
            
            # 速度を設定（既存のExtSpeedは上書きされる）
            self.client.robot_execute(self.hrobot, "ExtSpeed", [speed, speed, speed])
            print(f"Set Speed: {speed}%")
            
            pose_base = [pos_coords, "P"]
            pose_len = [0, "", "@P"]  # Depart distance after move
            
            motion_type = "Linear" if lcomp == 2 else "PTP Smooth"
            self.client.robot_execute(self.hrobot, "Approach", [lcomp, pose_base, pose_len])
            print(f"Moving to {pos_coords} ({motion_type}, Speed: {speed}%)")
            time.sleep(1)
        
        def chuck_hand(self, params):
            print("COBOTTA Hand Move (Chuck)")
            self.client.controller_execute(self.hctrl, "HandMoveAH", [params[0], params[1], params[2], "DetectOn"])
            self.client.controller_execute(self.hctrl, "HandHoldState", None)
        
        def unchuck_hand(self, params):
            print("COBOTTA Hand Move (UnChuck)")
            self.client.controller_execute(self.hctrl, "HandMoveA", [params[0], params[1]])
        
        def clear_error(self):
            self.client.controller_execute(self.hctrl, "ManualResetPreparation", "")
            self.client.controller_execute(self.hctrl, "ClearError", "")
        
        @staticmethod
        def load_tasks(tasks_name):
            if not os.path.exists(CONFIG_PATH):
                raise FileNotFoundError(f"No such file in directory: {CONFIG_PATH}")
            
            # UTF-8エンコーディングを明示的に指定
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                config = json.load(f)
            
            if tasks_name not in config:
                raise ValueError(f"Could not find the tasks name: '{tasks_name}'")
            return config[tasks_name]
        
        def execute_task(self, task_name, task_data):
            print(f"\nExecuting task: {task_name} ({task_data['name']})")
            
            for key, value in task_data.items():
                if key == "name":
                    continue
                elif key == "pos":
                    self.arm_move(value)
                elif key == "chuck":
                    self.chuck_hand(value)
                elif key == "unchuck":
                    self.unchuck_hand(value)
                elif key == "speed":
                    # speedキーがある場合は次のposで使用されるよう保存
                    # （ただし、posに速度が含まれている場合はそちらが優先される）
                    pass


if __name__ == "__main__":
        parser = argparse.ArgumentParser(description="Select a tasks set to execute")
        parser.add_argument("--tasks-set", type=str, required=True)
        args = parser.parse_args()
        
        cobotta = CobottaController()
        try:
            cobotta.connect()
            tasks_set = cobotta.load_tasks(args.tasks_set)
            print("Starting robot operations...")
            
            for task_name, task_data in tasks_set.items():
                cobotta.execute_task(task_name, task_data)
                time.sleep(0.2)
            
            print("All tasks completed!")
        except Exception as e:
            print("=== ERROR Description ===")
            print(e)
        finally:
            cobotta.disconnect()