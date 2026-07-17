# washing_control.py
# MTP1200チュービングポンプをContec経由で制御する洗浄機能モジュール

import ctypes
import time
try:
    import caio
except ImportError:
    print("Warning: caio module not found. Contec control will not work.")
    caio = None

class MTP1200Controller:
    """
    Contec経由でMTP1200チュービングポンプを制御するクラス
    """
    def __init__(self, device_name="AIO000", channel_number=0, pumping_voltage=5.0):
        """
        Parameters:
        -----------
        device_name : str
            Contecデバイス名（デフォルト: "AIO000"）
        channel_number : int
            アナログ出力チャンネル番号（デフォルト: 0）
        pumping_voltage : float
            ポンプ駆動時の電圧 [V]（デフォルト: 2.5V）
            注: 実際の電圧値は使用するポンプの仕様に合わせて調整してください
        """
        if caio is None:
            raise ImportError("caio module is required for Contec control")
        
        self.device_name = device_name
        self.channel_number = channel_number
        self.pumping_voltage = pumping_voltage
        self.stop_voltage = 0.0
        
        self.error_buf = ctypes.create_string_buffer(256)
        self.lret = ctypes.c_long()
        self.id = ctypes.c_short()
        self.ao_channel = ctypes.c_short(self.channel_number)
        
        self._initialized = False
        
    def initialize(self):
        """Contecデバイスを初期化"""
        if self._initialized:
            print("  MTP1200 Controller already initialized.")
            return True
            
        self.lret.value = caio.AioInit(self.device_name.encode(), ctypes.byref(self.id))
        caio.AioGetErrorString(self.lret, self.error_buf)
        
        if self.lret.value != 0:
            print(f"  Error: AioInit failed. Ret = {self.lret.value}, {self.error_buf.value.decode('sjis')}")
            return False
        
        print(f"  MTP1200 Controller initialized (Device: {self.device_name}, Channel: {self.channel_number})")
        self._initialized = True
        return True
    
    def start_pumping(self, channel_number=0):
        """
        ポンプを起動（電圧印加）
        
        Parameters:
        -----------
        channel_number : int
            使用するチャンネル番号（デフォルト: 0）
        """
        if not self._initialized:
            print("  Error: Controller not initialized. Call initialize() first.")
            return False
        
        ao_channel = ctypes.c_short(channel_number)
        ao_data = ctypes.c_float(self.pumping_voltage)
        self.lret.value = caio.AioSingleAoEx(self.id, ao_channel, ao_data)
        caio.AioGetErrorString(self.lret, self.error_buf)
        
        if self.lret.value != 0:
            print(f"  Error: Failed to start pumping on Ch{channel_number}. Ret = {self.lret.value}, {self.error_buf.value.decode('sjis')}")
            return False
        
        print(f"  Pumping started on Ch{channel_number} ({self.pumping_voltage}V)")
        return True
    
    def stop_pumping(self, channel_number=0):
        """
        ポンプを停止（電圧0V）
        
        Parameters:
        -----------
        channel_number : int
            使用するチャンネル番号（デフォルト: 0）
        """
        if not self._initialized:
            print("  Error: Controller not initialized. Call initialize() first.")
            return False
        
        ao_channel = ctypes.c_short(channel_number)
        ao_data = ctypes.c_float(self.stop_voltage)
        self.lret.value = caio.AioSingleAoEx(self.id, ao_channel, ao_data)
        caio.AioGetErrorString(self.lret, self.error_buf)
        
        if self.lret.value != 0:
            print(f"  Error: Failed to stop pumping on Ch{channel_number}. Ret = {self.lret.value}, {self.error_buf.value.decode('sjis')}")
            return False
        
        print(f"  Pumping stopped on Ch{channel_number} (0V)")
        return True
    
    def pump_for_duration(self, duration_sec, channel_number=1):
        """
        指定時間だけポンプを動作させる
        
        Parameters:
        -----------
        duration_sec : float
            ポンプ動作時間 [秒]
        channel_number : int
            使用するチャンネル番号（デフォルト: 0）
        """
        print(f"  Pumping on Ch{channel_number} for {duration_sec} seconds...")
        
        if not self.start_pumping(channel_number):
            return False
        
        time.sleep(duration_sec)
        
        if not self.stop_pumping(channel_number):
            return False
        
        return True
    
    def close(self):
        """Contecデバイスを終了"""
        if self._initialized:
            self.lret.value = caio.AioExit(self.id)
            caio.AioGetErrorString(self.lret, self.error_buf)
            print(f"  MTP1200 Controller closed. Ret = {self.lret.value}")
            self._initialized = False


def perform_washing_after_deposition(mtp1200_controller, pump_operation, 
                                     deposition_volume_ml=25.0,
                                     extra_wash_volume_ml=2.0,
                                     suction_duration_sec=20.0,
                                     wash_solution_label="wash_dep",
                                     channel_number=0):
    """
    電着後の洗浄シーケンスを実行する関数
    吸引→洗浄液注入→吸引→洗浄液注入→吸引の3サイクル
    
    Parameters:
    -----------
    mtp1200_controller : MTP1200Controller
        MTP1200ポンプコントローラーのインスタンス
    pump_operation : PumpOperation
        溶液注入用ポンプのインスタンス
    deposition_volume_ml : float
        電着液の量 [mL]（デフォルト: 20.0mL）
    extra_wash_volume_ml : float
        電着液より多く入れる洗浄液の量 [mL]（デフォルト: 2.0mL）
    suction_duration_sec : float
        1回の吸引時間 [秒]（デフォルト: 30秒）
    wash_solution_label : str
        洗浄液のラベル（settings2.ymlで定義）（デフォルト: "wash_dep"）
    channel_number : int
        使用するチャンネル番号（デフォルト: 0）
    
    Returns:
    --------
    bool : 成功時True、失敗時False
    """
    print("\n--- Starting Washing After Deposition (Ch{}) ---".format(channel_number))
    
    try:
        wash_volume = deposition_volume_ml + extra_wash_volume_ml
        print(f"  Deposition volume: {deposition_volume_ml} mL")
        print(f"  Wash volume: {wash_volume} mL (+ {extra_wash_volume_ml} mL extra)")
        print(f"  Suction duration: {suction_duration_sec} sec per cycle")
        print(f"  Using channel: {channel_number}")
        
        # === 1回目の吸引・洗浄サイクル ===
        print("\n  [Cycle 1/3] First suction of deposition solution...")
        if not mtp1200_controller.pump_for_duration(suction_duration_sec, channel_number):
            raise RuntimeError("First suction failed")
        
        # 吸引後の待機時間（ポンプ停止とバルブ安定化）
        time.sleep(3)
        print("  Waiting for pump stabilization (5 sec)...")
        
        # 洗浄(1回目)
        print(f"  [Cycle 1/3] Injecting wash solution ({wash_volume} mL)...")
        try:
            pump_operation.pour(speed=25, amount=wash_volume, 
                              sol_label=wash_solution_label, if_wash=False)
        except Exception as e:
            raise RuntimeError(f"Failed to inject wash solution (cycle 1): {e}")
        
        time.sleep(10)

        # === 2回目の吸引・洗浄サイクル ===
        print("\n  [Cycle 2/3] Second suction...")
        if not mtp1200_controller.pump_for_duration(suction_duration_sec, channel_number):
            raise RuntimeError("Second suction failed")
        
        # 吸引後の待機時間
        time.sleep(3)
        print("  Waiting for pump stabilization (3 sec)...")

        # 洗浄(2回目)
        print(f"  [Cycle 2/3] Injecting wash solution ({wash_volume} mL)...")
        try:
            pump_operation.pour(speed=25, amount=wash_volume, 
                              sol_label=wash_solution_label, if_wash=False)
        except Exception as e:
            raise RuntimeError(f"Failed to inject wash solution (cycle 2): {e}")
        
        time.sleep(10)

        # === 3回目の吸引（最終）→消去 ===
        #print("\n  [Cycle 3/3] Final suction...")
        #if not mtp1200_controller.pump_for_duration(suction_duration_sec, channel_number):
        #    raise RuntimeError("Final suction failed")
        
        print("\n--- Washing After Deposition Completed ---")
        return True
        
    except Exception as e:
        print(f"\n!!! Error during washing after deposition: {e} !!!")
        try:
            mtp1200_controller.stop_pumping(channel_number)
        except:
            pass
        return False


def perform_washing_after_activation(mtp1200_controller, pump_operation,
                                     wash_volume_ml=40.0, 
                                     suction_duration_sec=20.0,
                                     wash_solution_label="wash_act", 
                                     channel_number=1):
    """
    活性評価後の洗浄シーケンスを実行する関数
    水による1回洗浄: 吸引→水注入→吸引
    
    Parameters:
    -----------
    mtp1200_controller : MTP1200Controller
        MTP1200ポンプコントローラーのインスタンス
    pump_operation : PumpOperation
        洗浄液注入用ポンプのインスタンス
    wash_volume_ml : float
        洗浄に使用する水の量 [mL]（デフォルト: 40.0mL）
    suction_duration_sec : float
        1回の吸引時間 [秒]（デフォルト: 40秒）
    wash_solution_label : str
        洗浄液のラベル（settings2.ymlで定義）（デフォルト: "wash_act" = 水）
    channel_number : int
        使用するチャンネル番号（デフォルト: 1）
    
    Returns:
    --------
    bool : 成功時True、失敗時False
    """
    print("\n--- Starting Washing After Activation (Ch{}) with water ---".format(channel_number))
    print(f"  Wash volume: {wash_volume_ml} mL")  # ← 修正
    print(f"  Suction duration: {suction_duration_sec} sec per cycle")
    print(f"  Using channel: {channel_number}")
    
    try:
        # === 1回目の吸引（使用済み電解液の除去） ===
        print("\n  [Step 1/3] First suction (removing used electrolyte)...")
        if not mtp1200_controller.pump_for_duration(suction_duration_sec, channel_number):
            raise RuntimeError("First suction failed")
        
        # 吸引後の待機時間（ポンプ停止とバルブ安定化）
        time.sleep(10)
        print("  Waiting for pump stabilization (10 sec)...")
        
        # === 水注入 ===
        print(f"\n  [Step 2/3] Injecting water ({wash_volume_ml} mL) for washing...") 
        try:
            pump_operation.pour(speed=25, amount=wash_volume_ml, 
                              sol_label=wash_solution_label, if_wash=False)
        except Exception as e:
            raise RuntimeError(f"Failed to inject water for washing: {e}") 
        
        ## === 2回目の吸引（水の除去）→消去 ===
        #print("\n  [Step 3/3] Second suction (removing water)...") 
        #if not mtp1200_controller.pump_for_duration(suction_duration_sec, channel_number):
        #    raise RuntimeError("Second suction failed")
        
        # 配管洗浄（次の硫酸銅注入のため、水を除去）
        print("  Washing connection line before next experiment...")
        pump_operation.air_purge()
        
        print("\n--- Washing After Activation Completed (water wash) ---") 
        return True
        
    except Exception as e:
        print(f"\n!!! Error during washing after activation: {e} !!!")
        try:
            mtp1200_controller.stop_pumping(channel_number)
        except:
            pass
        return False


# 後方互換性のため、元の関数名も残す
def perform_washing_sequence(mtp1200_controller, pump_operation, 
                             deposition_volume_ml=20.0,
                             extra_wash_volume_ml=2.0,
                             suction_duration_sec=30.0,
                             wash_solution_label="wash_dep"):
    """
    後方互換性のため残された関数
    perform_washing_after_depositionを呼び出す
    """
    return perform_washing_after_deposition(
        mtp1200_controller, pump_operation,
        deposition_volume_ml, extra_wash_volume_ml,
        suction_duration_sec, wash_solution_label,
        channel_number=0
    )


# --- テスト用コード ---
if __name__ == "__main__":
    print("=== MTP1200 Controller Test ===\n")
    
    # TODO: 実際の値に置き換えてください
    TEST_DEVICE_NAME = "AIO000"      # Contecデバイス名
    TEST_CHANNEL = 1                 # チャンネル番号
    TEST_VOLTAGE = 4               # ポンプ駆動電圧 [V]
    TEST_DURATION = 15              # テスト吸引時間 [秒]
    
    print("警告: このテストは実際にポンプを動作させます。")
    print(f"設定: Device={TEST_DEVICE_NAME}, Ch={TEST_CHANNEL}, Voltage={TEST_VOLTAGE}V")
    user_input = input("続行しますか？ (yes/no): ")
    
    if user_input.lower() != "yes":
        print("テストを中止しました。")
        exit()
    
    try:
        # コントローラー作成
        controller = MTP1200Controller(
            device_name=TEST_DEVICE_NAME,
            channel_number=TEST_CHANNEL,
            pumping_voltage=TEST_VOLTAGE
        )
        
        # 初期化
        if not controller.initialize():
            print("初期化に失敗しました。")
            exit()
        
        # テスト動作
        print(f"\n{TEST_DURATION}秒間ポンプを動作させます...")
        controller.pump_for_duration(TEST_DURATION)
        
        print("\nテスト完了。")
        
    except Exception as e:
        print(f"エラー: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        # 終了処理
        try:
            controller.close()
        except:
            pass