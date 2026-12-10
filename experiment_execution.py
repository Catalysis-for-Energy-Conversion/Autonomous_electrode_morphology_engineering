# experiment_execution.py (改良版)
# - 活性評価の前後でCV測定を実施
# - どちらのCdlをNIMOに返すかは設定可能
# - 実際のEC-Labファイル命名規則に対応
# - 電着中に電解液注入を並行実行（電着時間の最後10分間）

import os
from time import sleep
from pathlib import Path
import re
import threading

try:
    from cobotta_move_v2 import CobottaController
    from operation2 import PumpOperation, load_pump_from_yaml
    from conduct_dep import EcLabOleCom
    from washing_control import MTP1200Controller
    from digitalout_contec import ContecDigitalOut
except ImportError as e:
    print(f"必要なモジュールが見つかりません: {e}")
    raise

SCRIPT_DIR = Path(__file__).resolve().parent

# === 設定: どちらのCVをNIMOに返すか ===
USE_CV_BEFORE_ACTIVATION = True  # True: 活性評価前のCV, False: 活性評価後のCV


# --- 実験データ保存先 ---
def create_run_output_dir(base_output_dir, run_id):
    """実験IDごとの保存先を作成する。既存データは上書きしない。"""
    run_dir = Path(base_output_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


# --- Contec経由の電解液注入関数 ---
def inject_electrolyte_via_contec(do_address=8, injection_time_sec=75, device_name="AIO000", 
                                   max_retries=3, retry_delay=2):
    """
    Contecデジタル出力経由で電解液を注入する
    
    Args:
        do_address: デジタル出力アドレス (デフォルト: 8)
        injection_time_sec: 注入時間（秒）(デフォルト: 75秒で約40mL)
        device_name: Contecデバイス名 (デフォルト: "AIO000")
        max_retries: 最大リトライ回数 (デフォルト: 3)
        retry_delay: リトライ間の待機時間（秒）(デフォルト: 2)
    
    Returns:
        bool: 成功時True、失敗時False
    
    Raises:
        Exception: リトライ上限を超えた場合
    """
    print(f"\n[Electrolyte Injection] Starting injection via Contec DO{do_address}...")
    print(f"  Injection time: {injection_time_sec} seconds (~40mL)")
    
    contec = None
    
    for attempt in range(max_retries):
        try:
            # Contecデバイス初期化
            contec = ContecDigitalOut(device_name=device_name)
            contec.initialize()
            print(f"  ✓ Contec device initialized (attempt {attempt + 1}/{max_retries})")
            
            # 注入開始 (1 = 5V出力)
            success = contec.output(do_address, 1)
            if not success:
                raise Exception("Failed to start injection (output signal failed)")
            
            print(f"  ⏳ Injecting electrolyte... (DO{do_address} = HIGH)")
            
            # 指定時間待機
            sleep(injection_time_sec)
            
            # 注入停止 (0 = 0V出力)
            success = contec.output(do_address, 0)
            if not success:
                raise Exception("Failed to stop injection (output signal failed)")
            
            print(f"  ✓ Injection complete (DO{do_address} = LOW)")
            
            # 成功したらデバイスを閉じて終了
            if contec:
                contec.close()
            
            return True
            
        except Exception as e:
            print(f"  ⚠️  Injection attempt {attempt + 1}/{max_retries} failed: {e}")
            
            # 緊急停止: 必ず0Vに戻す
            try:
                if contec:
                    print(f"  🛑 Emergency stop: Setting DO{do_address} to LOW...")
                    contec.output(do_address, 0)
                    contec.close()
            except Exception as stop_error:
                print(f"  ⚠️  Emergency stop also failed: {stop_error}")
            
            # 最後の試行でなければリトライ
            if attempt < max_retries - 1:
                print(f"  ⏳ Retrying in {retry_delay} seconds...")
                sleep(retry_delay)
            else:
                # リトライ上限に達した場合
                error_msg = f"Electrolyte injection failed after {max_retries} attempts"
                print(f"  ❌ {error_msg}")
                raise Exception(error_msg)
    
    return False


# --- run_deposition 関数 ---
def run_deposition(eclab_instance, params, run_id, results_dir, template_mps_path="deposition.mps", 
                   electrode_area_cm2=1.0, channel_number=1):
    """
    NIMOからのパラメータに基づき、MPSファイルを書き換えて電着を実行する関数。
    
    テンプレートファイル構造（deposition.mps）:
      Technique 1: OCV (10秒固定)
      Technique 2: PEIS @ Eoc (200kHz → 100mHz, 固定)
      Technique 3: CP (Is, ts を動的に変更)
      Technique 4: PEIS @ Eoc (200kHz → 100mHz, 固定)
    
    Args:
        eclab_instance: EC-Labインスタンス
        params: 実験パラメータ辞書 {'current_density', 'deposition_time'}
        run_id: 実験ID
        results_dir: 結果保存ディレクトリ
        template_mps_path: テンプレートMPSファイルパス（デフォルト: "deposition.mps"）
        electrode_area_cm2: 電極面積 [cm²]（デフォルト: 1.0）
        channel_number: 使用するチャンネル番号（デフォルト: 1 = Ch2表示）
    """
    print("Starting deposition...")

    try:
        # --- パラメータの取得と計算 ---
        current_density = params['current_density']  # mA/cm^2
        deposition_time_sec = params['deposition_time']  # s
        current_mA = current_density * electrode_area_cm2  # 電流値(mA)に変換

        # --- 一時的なMPSファイルの生成 ---
        temp_mps_filename = f"deposition.mps"
        temp_mps_path = results_dir.resolve() / temp_mps_filename

        with open(template_mps_path, 'r', encoding='latin1') as f_template:
            mps_content = f_template.readlines()

        found_is = False
        found_ts = False
        with open(temp_mps_path, 'w', encoding='latin1') as f_temp:
            for line in mps_content:
                # Technique 3 (CP) の電流値を書き換え
                if line.strip().startswith('Is'):
                    new_line = re.sub(r'(-?\d+(\.\d+)?)', f'{current_mA:.3f}', line, count=1)
                    f_temp.write(new_line)
                    found_is = True
                # Technique 3 (CP) の時間を書き換え
                elif line.strip().startswith('ts (h:m:s)'):
                    hours = int(deposition_time_sec // 3600)
                    minutes = int((deposition_time_sec % 3600) // 60)
                    seconds = deposition_time_sec % 60
                    time_str = f"{hours}:{minutes}:{seconds:.4f}"
                    new_line = re.sub(r'(\d+:\d+:\d+(\.\d+)?)', time_str, line, count=1)
                    f_temp.write(new_line)
                    found_ts = True
                else:
                    f_temp.write(line)
        
        if not found_is or not found_ts:
            print(f"  警告: テンプレートMPSファイル '{template_mps_path}' 内で 'Is' または 'ts (h:m:s)' の行が見つかりませんでした。")

        print(f"  Generated temporary MPS file: {temp_mps_path}")
        print(f"  Deposition sequence: OCV (10s) → PEIS → CP → PEIS")
        print(f"  CP parameters: Current={current_mA:.3f} mA, Time={deposition_time_sec:.1f} s ({deposition_time_sec/60:.1f} min)")

        # --- 電着の実行 ---
        dep_mpr_path = results_dir.resolve() / f"deposition_{run_id}.mpr"
        success = execute_echem_task(eclab_instance, str(temp_mps_path), str(dep_mpr_path), channel_number=channel_number)

        # --- 一時ファイルの削除 ---
        try:
            os.remove(temp_mps_path)
            print(f"  Removed temporary MPS file: {temp_mps_path}")
        except OSError as e:
            print(f"  Warning: Could not remove temporary MPS file: {e}")

        return success

    except Exception as e:
        print(f"!!! Error during deposition step for run {run_id}: {e} !!!")
        return False


# --- 液量計算関数 ---
def calculate_injection_volumes(target_cu_conc, total_vol=25.0, stock_cu_conc=1.0):
    """ Cu濃度から原液と希釈液の注入量を計算 """
    if target_cu_conc < 0 or target_cu_conc > stock_cu_conc:
        raise ValueError(f"Target Cu concentration ({target_cu_conc} M) is outside the valid range [0, {stock_cu_conc} M].")
    
    pre1_vol = target_cu_conc * total_vol / stock_cu_conc
    pre2_vol = total_vol - pre1_vol
    
    if pre1_vol < 0 or pre2_vol < 0:
        raise ValueError(f"Calculated negative volume: pre1={pre1_vol}, pre2={pre2_vol}")
        
    return pre1_vol, pre2_vol


# --- execute_echem_task 関数 ---
def execute_echem_task(eclab_instance, mps_file_path, mpr_data_file_path, channel_number=None, 
                       max_start_retries=3, retry_delay=5):
    """
    MPSファイルから設定をロードし、測定を実行し、完了するまで待機する関数。
    
    Args:
        channel_number: 使用するチャンネル番号（Noneの場合はデフォルト）
        max_start_retries: 測定開始の最大リトライ回数（デフォルト: 3）
        retry_delay: リトライ間の待機時間（秒）（デフォルト: 5）
    """
    try:
        # PathオブジェクトをEC-Lab(ctypes)が理解できる「絶対パス文字列」に変換
        mps_file_path_str = str(Path(mps_file_path).resolve())
        mpr_data_file_path_str = str(Path(mpr_data_file_path).resolve())
        
        # EC-Labが複数技法のファイルを生成するため、拡張子を除去してベース名のみを渡す
        # 例: "C:\...\cv_cycle1.mpr" → "C:\...\cv_cycle1"
        mpr_base_path = str(Path(mpr_data_file_path_str).with_suffix(''))

        # === チャンネルの強制停止（前回の測定が残っている可能性への対策） ===
        if channel_number is not None:
            print(f"  [Pre-check] Ensuring channel {channel_number} is stopped...")
            try:
                eclab_instance.stop_channel(channel_number=channel_number)
                sleep(2)  # 停止処理の完了を待つ
                print(f"  [Pre-check] Channel {channel_number} stop command sent")
            except Exception as e:
                print(f"  [Pre-check] Warning: Could not stop channel {channel_number}: {e}")

        if mps_file_path:
            print(f"  Loading settings: {mps_file_path}")
            if channel_number is not None:
                print(f"  Using channel: {channel_number} (Ch{channel_number+1} display)")
            
            eclab_instance.mps_file_path = mps_file_path_str
            eclab_instance.mpr_data_file_path = mpr_base_path  # 拡張子なしで渡す
            
            if not eclab_instance.load_settings(channel_number=channel_number):
                print("  EC-Lab Error: Failed to load settings file.")
                return False
            print("  Settings loaded successfully.")
            
            # チャンネル切り替え後の安定化待機（延長）
            if channel_number is not None:
                print(f"  Waiting 5 seconds for channel {channel_number} to stabilize...")
                sleep(5)  # 3秒→5秒に延長
            
            print("  Waiting additional 5 seconds for measurement preparation...")
            sleep(5)

        # === 測定開始（リトライ機能付き） ===
        print(f"  Starting measurement, saving to: {mpr_base_path} (EC-Lab will add suffixes)")
        
        measurement_started = False
        for attempt in range(max_start_retries):
            try:
                if eclab_instance.run_channel(channel_number=channel_number):
                    measurement_started = True
                    print(f"  ✓ Measurement started successfully (attempt {attempt + 1}/{max_start_retries})")
                    break
                else:
                    print(f"  ⚠️  Failed to start measurement (attempt {attempt + 1}/{max_start_retries})")
                    
                    if attempt < max_start_retries - 1:
                        print(f"  Retrying in {retry_delay} seconds...")
                        print(f"  [Retry] Stopping channel and waiting...")
                        
                        # チャンネルを停止して再試行
                        try:
                            eclab_instance.stop_channel(channel_number=channel_number)
                            sleep(retry_delay)
                        except:
                            sleep(retry_delay)
                    
            except Exception as e:
                print(f"  ⚠️  Exception during start attempt {attempt + 1}: {e}")
                if attempt < max_start_retries - 1:
                    sleep(retry_delay)
        
        if not measurement_started:
            print("  EC-Lab Error: Failed to start measurement after all retries.")
            print("  Possible causes:")
            print("    - Channel is busy or in use by another process")
            print("    - Hardware connection issue")
            print("    - MPS file settings incompatible with channel")
            print("    - EC-Lab software needs restart")
            print("  → Try manually starting/stopping the channel in EC-Lab software")
            return False
        
        sleep(1)

        print("  Measurement in progress...")
        while True:
            try:
                status = eclab_instance.get_measure_status(channel_number=channel_number)
                if status is None:
                    print("  Warning: Could not get measurement status.")
                    sleep(5)
                    continue
                
                is_running = status[0]
                buffer_size = status[14] if len(status) > 14 else 0
                
                # 測定が停止したら終了（buffer_sizeの条件を削除）
                # buffer_sizeは測定中に一時的に0になることがあるため、
                # is_runningのみで判定する
                if is_running == 0:
                    print("  Measurement stopped (is_running = 0).")
                    # バッファが書き込まれるまで少し待機
                    print("  Waiting 3 seconds for data buffer to flush...")
                    sleep(3)
                    print("  Measurement completed.")
                    break
                
                # 定期的に進捗を表示（60秒ごと）
                if not hasattr(execute_echem_task, 'last_progress_time'):
                    execute_echem_task.last_progress_time = {}
                
                import time as time_module
                current_time = time_module.time()
                channel_key = f"ch{channel_number}" if channel_number is not None else "default"
                
                if channel_key not in execute_echem_task.last_progress_time or \
                   current_time - execute_echem_task.last_progress_time[channel_key] > 60:
                    print(f"  [Status] Measurement running... (buffer: {buffer_size} points)")
                    execute_echem_task.last_progress_time[channel_key] = current_time
                    
            except Exception as e:
                print(f"  Error checking status: {e}")
                sleep(5)
            
            sleep(1)

        return True

    except Exception as e:
        print(f"  Unexpected error during EC-Lab task execution: {e}")
        import traceback
        traceback.print_exc()
        return False


# --- 電着後の洗浄関数 ---
def perform_washing_after_dep(mtp1200_controller, pump_operation, cycle_number,
                               deposition_volume_ml=25.0, 
                               extra_wash_volume_ml=2.0,
                               suction_duration_sec=30.0,
                               skip_washing=False):
    """
    電着後の洗浄を実行(Ch0使用)
    """
    if skip_washing:
        print("  Washing after deposition is SKIPPED (for testing)")
        return True
    
    from washing_control import perform_washing_after_deposition
    
    success = perform_washing_after_deposition(
        mtp1200_controller=mtp1200_controller,
        pump_operation=pump_operation,
        deposition_volume_ml=deposition_volume_ml,
        extra_wash_volume_ml=extra_wash_volume_ml,
        suction_duration_sec=suction_duration_sec,
        wash_solution_label="wash_dep",
        channel_number=0  # Ch0を使用
    )
    
    return success


# --- 活性評価後の洗浄関数 ---
def perform_washing_after_act(mtp1200_controller, pump_operation, cycle_number,
                               contec_controller=None,
                               wash_injection_duration_sec=75.0,  # 洗浄液注入時間
                               suction_duration_sec=40.0,
                               skip_washing=False):
    """
    活性評価後の洗浄を実行（Ch1使用）
    順序: 1. 吸引（使用済み電解液除去） → 2. 洗浄液注入
    """
    if skip_washing:
        print("  Washing after activation is SKIPPED (for testing)")
        return True
    
    print(f"\n  === Washing after activation (Cycle {cycle_number}) ===")
    
    # --- 1. 吸引（MTP1200 Ch1）- 使用済み電解液を除去 ---
    print(f"  [1] Suction for {suction_duration_sec} sec (Channel 1)...")
    print(f"      Removing used electrolyte from Container 2...")
    try:
        # Ch1で吸引開始
        mtp1200_controller.start_pumping(channel_number=1)
        print(f"  → Channel 1 started")
        sleep(suction_duration_sec)
        
        # Ch1停止
        mtp1200_controller.stop_pumping(channel_number=1)
        print(f"  → Channel 1 stopped")
        print(f"  ✓ Suction completed ({suction_duration_sec} sec)")
        
    except Exception as e:
        print(f"  ✗ Error during suction: {e}")
        return False
    
    # 吸引後の待機（ポンプ安定化）
    print(f"  Waiting for pump stabilization (5 sec)...")
    sleep(5)
    
    # --- 2. 洗浄液の注入（ContecDigitalOutを使用、DO_address=12） ---
    print(f"  [2] Injecting cleaning solution for {wash_injection_duration_sec} sec...")
    
    if contec_controller is None:
        print("  ⚠️  Warning: ContecDigitalOut controller not provided, skipping cleaning solution injection")
    else:
        try:
            # ポンプON (DO_address=12, value=1)
            success = contec_controller.output(address=12, value=1)
            if not success:
                print(f"  ✗ Failed to turn ON cleaning solution pump (address=12)")
                return False
            
            print(f"  → Cleaning solution pump ON (address=12)")
            sleep(wash_injection_duration_sec)
            
            # ポンプOFF (DO_address=12, value=0)
            success = contec_controller.output(address=12, value=0)
            if not success:
                print(f"  ✗ Failed to turn OFF cleaning solution pump (address=12)")
                return False
            
            print(f"  → Cleaning solution pump OFF")
            print(f"  ✓ Cleaning solution injection completed ({wash_injection_duration_sec} sec)")
            
        except Exception as e:
            print(f"  ✗ Error during cleaning solution injection: {e}")
            return False
    
    print(f"  ✓ Washing after activation completed successfully\n")
    return True


# --- run_single_physical_experiment 関数 ---
def run_single_physical_experiment(cobotta, pump, eclab, mtp1200, contec, experiment_params, 
                                   run_id, cycle_number, results_dir, skip_washing=False):
    """
    NIMOから提案されたパラメータに基づき、物理的な実験を実行する関数。
    
    改良点:
    - 活性評価の前後でCV測定を実施
    - どちらのCVをNIMOに返すかはUSE_CV_BEFORE_ACTIVATIONで設定
    
    実験フロー:
    1. 溶液注入
    2. ロボット移動（待機→電着）
    3. 電着 (Ch2 = EC-Lab内部Ch1)
    4. 電着後洗浄 (MTP1200 Ch0)
    5. ロボット移動（電着→活性評価）
    6. CV測定 (活性評価前) (Ch1 = EC-Lab内部Ch0)
    7. 活性評価測定 (CP/PEIS) (Ch1 = EC-Lab内部Ch0)
    8. CV測定 (活性評価後) (Ch1 = EC-Lab内部Ch0) ← NEW!
    9. 活性評価後洗浄 (MTP1200 Ch1)
    10. ロボット移動（活性評価→帰還）
    
    Args:
        cobotta: CobottaControllerインスタンス
        pump: PumpOperationインスタンス
        eclab: EcLabOleComインスタンス
        mtp1200: MTP1200Controllerインスタンス
        contec: ContecDigitalOutインスタンス
        experiment_params: 実験パラメータの辞書
        run_id: 実験ID文字列
        results_dir: 結果保存先ディレクトリ
        skip_washing: 洗浄をスキップするかどうか（テスト用）
        cycle_number: ロボットのタスク名生成に使用（1から始まる）
    """
    # 実験IDごとの保存先を作成
    cycle_output_dir = create_run_output_dir(results_dir, run_id)

    print(f"\n{'='*70}")
    print(f"  Physical Experiment: {run_id} (Cycle {cycle_number})")
    print(f"  Output directory: {cycle_output_dir}")
    print(f"  Cu={experiment_params.get('Cu_concentration', 0):.2f}M, "
          f"j={experiment_params.get('current_density', 0):.0f}mA/cm², "
          f"t={experiment_params.get('deposition_time', 0):.0f}s")
    print(f"{'='*70}")

    # === 実験条件を即座に保存（解析の成否に依存しない） ===
    try:
        conditions_csv = cycle_output_dir / 'experimental_conditions.csv'
        with open(conditions_csv, 'w', encoding='utf-8') as f:
            f.write("Parameter,Value,Unit\n")
            for key, val in experiment_params.items():
                unit = ""
                if 'concentration' in key.lower(): unit = "M"
                elif 'current' in key.lower(): unit = "mA/cm²"
                elif 'time' in key.lower(): unit = "s"
                f.write(f"{key},{val},{unit}\n")
        print(f"  ✓ Saved experimental conditions to {conditions_csv.name}")
    except Exception as e:
        print(f"  ⚠️  Failed to save experimental conditions: {e}")

    try:
        # --- Step 1: 液量計算 & 溶液注入（電着液のみ） ---
        target_cu_conc = experiment_params['Cu_concentration']

        try:
            pre1_vol, pre2_vol = calculate_injection_volumes(target_cu_conc)
            print(f"\n[Step 1] Deposition solution injection")
            print(f"  Calculated volumes: pre1={pre1_vol:.2f}mL, pre2={pre2_vol:.2f}mL")
        except ValueError as e:
            print(f"  Error calculating volumes: {e}")
            raise

        injection_speed = 25
        print("  Injecting deposition solutions into Container 1...")
        
        # 0mL以下の場合はスキップ
        MIN_VOLUME = 0.001  # ポンプの最小注入量

        # === 電着液注入前の水吸引（前回の電着後に残った水を除去） ===
        print("\n  [Pre-injection] Removing residual water from Container 1...")
        try:
            # MTP1200 Ch0を使用して水を吸引
            if not mtp1200.pump_for_duration(duration_sec=30.0, channel_number=0):
                print("  ⚠️  Warning: Failed to remove water, but continuing...")
            else:
                print("  ✓ Residual water removed successfully")
        except Exception as e:
            print(f"  ⚠️  Warning: Water removal failed ({e}), but continuing...")

        if pre1_vol >= MIN_VOLUME:
            pump.pour(speed=injection_speed, amount=pre1_vol, sol_label="pre1", if_wash=False)
            pump.air_purge()
            pump.wash()
            pump.air_purge()
        else:
            print(f"  ⚠️  pre1の注入量が{MIN_VOLUME}mL未満({pre1_vol:.4f}mL)のためスキップします")
        
        if pre2_vol >= MIN_VOLUME:
            pump.pour(speed=injection_speed, amount=pre2_vol, sol_label="pre2", if_wash=False)
            pump.air_purge()
            pump.wash()
            pump.air_purge()
            pump.air_stir()
        else:
            print(f"  ⚠️  pre2の注入量が{MIN_VOLUME}mL未満({pre2_vol:.4f}mL)のためスキップします")

        # 電解液注入は電着中に並行実行するため、ここでは実施しない
        print("\n  ✓ Deposition solution injection completed")
        print("  (Electrolyte injection will be performed during deposition in Step 3)")

        # --- Step 2: ロボット移動 1 (待機場所→電着容器) ---
        # サイクル番号に応じた座標を使用
        print(f"\n[Step 2] Robot movement: Standby → Deposition cell (Cycle {cycle_number})")
        task_name = f"move_to_deposition_cycle{cycle_number}"
        
        try:
            tasks_set = cobotta.load_tasks(task_name)
            for task_key, task_data in tasks_set.items():
                cobotta.execute_task(task_key, task_data)
                sleep(0.2)
            print(f"  ✓ Successfully moved to deposition cell")
        except Exception as e:
            raise RuntimeError(f"Robot failed to move to deposition cell: {e}")
        
        # --- Step 3: 電着 + 並行電解液注入 ---
        print(f"\n[Step 3] Deposition on Channel 2 (EC-Lab internal: Channel 1)")
        
        deposition_time_sec = experiment_params['deposition_time']
        print(f"  Deposition time: {deposition_time_sec} seconds ({deposition_time_sec/60:.1f} minutes)")
        
        # 電着時間が300秒以上の場合、電着中に電解液注入を並行実行
        if deposition_time_sec >= 300:
            delay_before_injection = deposition_time_sec - 300
            print(f"  → Electrolyte injection will start after {delay_before_injection} seconds ({delay_before_injection/60:.1f} minutes)")
            print(f"  → This allows parallel processing during the last 10 minutes of deposition")
            
            # スレッドで電解液注入を実行
            injection_thread_success = [False]  # スレッドの成功状態を格納
            injection_thread_error = [None]     # エラーメッセージを格納
            
            def inject_electrolyte_parallel():
                """電着中に電解液を注入する並行処理"""
                try:
                    # 1. 待機（電着時間 - 300秒）
                    print(f"\n  [Parallel] Waiting {delay_before_injection} seconds before electrolyte injection...")
                    sleep(delay_before_injection)
                    
                    # 2. 水吸引（Container 2）
                    print(f"\n  [Parallel] Removing residual water from Container 2...")
                    try:
                        if not mtp1200.pump_for_duration(duration_sec=30.0, channel_number=1):
                            print("  [Parallel] ⚠️  Warning: Failed to remove water, but continuing...")
                        else:
                            print("  [Parallel] ✓ Residual water removed successfully")
                    except Exception as e:
                        print(f"  [Parallel] ⚠️  Warning: Water removal failed ({e}), but continuing...")
                    
                    # 3. 電解液注入（Container 2）
                    print(f"\n  [Parallel] Injecting electrolyte into Container 2...")
                    inject_electrolyte_via_contec(
                        do_address=8,
                        injection_time_sec=75,
                        device_name="AIO000",
                        max_retries=3
                    )
                    print("  [Parallel] ✓ Electrolyte injection completed")
                    injection_thread_success[0] = True
                    
                except Exception as e:
                    error_msg = f"Parallel electrolyte injection failed: {e}"
                    print(f"  [Parallel] ✗ {error_msg}")
                    injection_thread_error[0] = error_msg
            
            # 電解液注入スレッドを開始
            injection_thread = threading.Thread(target=inject_electrolyte_parallel, daemon=True)
            injection_thread.start()
            
            # メインスレッドで電着を実行
            deposition_success = run_deposition(
                eclab_instance=eclab,
                params=experiment_params,
                run_id=run_id,
                results_dir=cycle_output_dir,
                template_mps_path= SCRIPT_DIR / "deposition.mps",
                electrode_area_cm2=1.0,
                channel_number=1  # Ch2で電着（EC-Lab内部番号=1）
            )
            
            # 電解液注入スレッドの完了を待つ
            print("\n  Waiting for electrolyte injection to complete...")
            injection_thread.join(timeout=100)  # 最大100秒待機
            
            if injection_thread.is_alive():
                print("  ⚠️  Warning: Electrolyte injection thread is still running")
            
            # 電解液注入の成功確認
            if not injection_thread_success[0]:
                error_msg = injection_thread_error[0] or "Unknown error in parallel injection"
                print(f"  ⚠️  Warning: {error_msg}")
                # 電着が成功していれば続行
                if not deposition_success:
                    raise RuntimeError("Both deposition and electrolyte injection failed")
        
        else:
            # 電着時間が300秒未満の場合、従来通り事前に注入
            print(f"  → Deposition time < 300s: Injecting electrolyte before deposition")
            
            # 水吸引（Container 2）
            print("\n  [Pre-deposition] Removing residual water from Container 2...")
            try:
                if not mtp1200.pump_for_duration(duration_sec=30.0, channel_number=1):
                    print("  ⚠️  Warning: Failed to remove water, but continuing...")
                else:
                    print("  ✓ Residual water removed successfully")
            except Exception as e:
                print(f"  ⚠️  Warning: Water removal failed ({e}), but continuing...")
            
            # 電解液注入
            print("  Injecting electrolyte into Container 2...")
            try:
                inject_electrolyte_via_contec(
                    do_address=8,
                    injection_time_sec=75,
                    device_name="AIO000",
                    max_retries=3
                )
            except Exception as e:
                raise RuntimeError(f"Failed to inject electrolyte via Contec: {e}")
            
            # 電着実行
            deposition_success = run_deposition(
                eclab_instance=eclab,
                params=experiment_params,
                run_id=run_id,
                results_dir=cycle_output_dir,
                template_mps_path= SCRIPT_DIR / "deposition.mps",
                electrode_area_cm2=1.0,
                channel_number=1  # Ch2で電着（EC-Lab内部番号=1）
            )
        
        if not deposition_success:
            raise RuntimeError("Deposition step failed.")
        print("  ✓ Deposition completed.")
        
        # --- Step 4: 電着後の洗浄 ---
        print(f"\n[Step 4] Washing after deposition (MTP1200 Ch0)")
        wash_success = perform_washing_after_dep(
            mtp1200_controller=mtp1200,
            pump_operation=pump,
            cycle_number=cycle_number,
            deposition_volume_ml=25.0,
            extra_wash_volume_ml=2.0,
            suction_duration_sec=30.0,
            skip_washing=skip_washing
        )
        if not wash_success:
            print("  ⚠️  Warning: Washing after deposition failed, but continuing...")
        else:
            print("  ✓ Washing after deposition completed.")

        # --- Step 5: ロボット移動 2 (電着容器→活性評価容器) ---
        print(f"\n[Step 5] Robot movement: Deposition cell → Analysis cell")
        task_name = f"move_to_analysis"
        
        try:
            tasks_set = cobotta.load_tasks(task_name)
            for task_key, task_data in tasks_set.items():
                cobotta.execute_task(task_key, task_data)
                sleep(0.2)
            print(f"  ✓ Successfully moved to analysis cell")
        except Exception as e:
            raise RuntimeError(f"Robot failed to move to analysis cell: {e}")
        
        # --- Step 6: CV測定（活性評価前）--- ※現在スキップ中
        cv_before_success = None  # スキップ時のデフォルト値
        #print(f"\n[Step 6] CV measurement BEFORE activation (Ch1 = EC-Lab internal Ch0)")
        #cv_before_mps_path = SCRIPT_DIR / "CV.mps"
        #cv_before_mpr_path = cycle_output_dir / f"cv_before_activation_{run_id}.mpr"
        #cv_before_success = execute_echem_task(eclab, cv_before_mps_path, str(cv_before_mpr_path), channel_number=0)
        #if not cv_before_success:
        #    raise RuntimeError("CV measurement (before activation) failed.")
        #print("  ✓ CV measurement (before activation) completed.")
        
        # チャンネル0を停止して次の測定に備える
        #print("  Ensuring Channel 0 is ready for next measurement...")
        #try:
        #    eclab.stop_channel(channel_number=0)
        #    sleep(2)
        #except Exception as e:
        #    print(f"  Warning: Could not stop Channel 0: {e}")
            
        # --- Step 7: 活性評価測定 ---
        print(f"\n[Step 7] Activation measurement (CP/PEIS) (Ch1 = EC-Lab internal Ch0)")
        act_mps_path = SCRIPT_DIR / "act.mps"
        act_mpr_path = cycle_output_dir / f"activation_{run_id}.mpr"
        act_success = execute_echem_task(eclab, act_mps_path, str(act_mpr_path), channel_number=0)
        if not act_success:
            raise RuntimeError("Activation measurement failed.")
        print("  ✓ Activation measurement completed.")
        
        # チャンネル0を停止して次の測定に備える
        print("  Ensuring Channel 0 is ready for next measurement...")
        try:
            eclab.stop_channel(channel_number=0)
            sleep(2)
        except Exception as e:
            print(f"  Warning: Could not stop Channel 0: {e}")
        
        # --- Step 7.5: 電極上下移動（CV測定前の準備） ---
        print(f"\n[Step 7.5] Electrode up-down motion (preparation for CV measurement)")
        print("  Executing 'preparetion for CV' sequence twice to ensure proper electrode contact...")
        
        # 泡抜きのための上下移動
        print("\n  up-down motion...")
        try:
            tasks_set = cobotta.load_tasks("preparetion_for_CV")
            for task_key, task_data in tasks_set.items():
                cobotta.execute_task(task_key, task_data)
            print("  ✓ up-down motion completed")
        except Exception as e:
            print(f"  ⚠️  Warning: up-down motion failed: {e}, but continuing...")
        
        sleep(2)  # CV測定前の安定化待機時間
        
        # --- Step 8: CV測定（活性評価後） ---
        print(f"\n[Step 8] CV measurement AFTER activation (Ch1 = EC-Lab internal Ch0)")
        cv_after_mps_path = SCRIPT_DIR / "CV.mps"
        cv_after_mpr_path = cycle_output_dir / f"cv_after_activation_{run_id}.mpr"
        cv_after_success = execute_echem_task(eclab, cv_after_mps_path, str(cv_after_mpr_path), channel_number=0)
        if not cv_after_success:
            print("  ⚠️  Warning: CV measurement (after activation) failed, but continuing...")
        else:
            print("  ✓ CV measurement (after activation) completed.")
        
        # チャンネル0を確実に停止
        print("  Ensuring Channel 0 is stopped...")
        try:
            eclab.stop_channel(channel_number=0)
            sleep(2)
        except Exception as e:
            print(f"  Warning: Could not stop Channel 0: {e}")

        # --- Step 9: 活性評価後の洗浄（電解液吸引→水注入） ---
        print(f"\n[Step 9] Post-activation cleaning (Cycle {cycle_number})")
        
        if not skip_washing:
            # --- Step 9-1: 電解液を吸引（MTP1200 Ch1）---
            print(f"  [9-1] Suction: Removing used electrolyte (Channel 1, 25 sec)...")
            try:
                mtp1200.start_pumping(channel_number=1)
                print(f"    → Channel 1 started")
                sleep(25)  # 25秒間吸引
                mtp1200.stop_pumping(channel_number=1)
                print(f"    → Channel 1 stopped")
                print(f"    ✓ Electrolyte suction completed")
            except Exception as e:
                print(f"    ⚠️  Warning: Suction failed: {e}")
            
            sleep(3)  # ポンプ安定化待機
            
            # --- Step 9-2: 水を注入（Contec DO12）---
            print(f"  [9-2] Injecting water for rinse (DO12, 80 sec)...")
            try:
                success = contec.output(address=12, value=1)
                if success:
                    print(f"    → Water pump ON (address=12)")
                    sleep(75)  # 75秒間注入
                    contec.output(address=12, value=0)
                    print(f"    → Water pump OFF")
                    print(f"    ✓ Water injection completed")
                else:
                    print(f"    ⚠️  Warning: Failed to start water pump")
            except Exception as e:
                print(f"    ⚠️  Warning: Water injection failed: {e}")

            # --- Step 9-3: 水を少量吸引（MTP1200 Ch1）---
            print(f"  [9-3] Suction: tube washing")
            try:
                mtp1200.start_pumping(channel_number=1)
                print(f"    → Channel 1 started")
                sleep(2)  # 2秒間吸引
                mtp1200.stop_pumping(channel_number=1)
                print(f"    → Channel 1 stopped")
                print(f"    ✓ Electrolyte suction completed")
            except Exception as e:
                print(f"    ⚠️  Warning: Suction failed: {e}")
        else:
            print(f"  Washing is SKIPPED (skip_washing=True)")
        
        # --- Step 10: ロボット移動 3 (活性評価容器→帰還場所) ---
        print(f"\n[Step 10] Robot movement: Analysis cell → Return position (Cycle {cycle_number})")
        task_name = f"move_to_return_cycle{cycle_number}"
        
        try:
            tasks_set = cobotta.load_tasks(task_name)
            for task_key, task_data in tasks_set.items():
                cobotta.execute_task(task_key, task_data)
                sleep(0.2)
            print(f"  ✓ Successfully moved to return position")
        except Exception as e:
            raise RuntimeError(f"Robot failed to move to return position: {e}")

        # --- Step 11: 電解液を少量注入（参照極保護用） ---
        # 水のみだと参照極の導通が悪化、少量電解液だと蒸発でコンタミ発生の恐れ
        # → 適度な量の電解液を入れておく
        print(f"\n[Step 11] Electrolyte injection for reference electrode protection (15 sec)")
        
        if not skip_washing:
            try:
                # 活性評価前と同じポンプ（Contec DO8）を使用、15秒間
                success = contec.output(address=8, value=1)
                if success:
                    print(f"  → Electrolyte pump ON (address=8)")
                    sleep(5)  # 5秒間だけ注入
                    contec.output(address=8, value=0)
                    print(f"  → Electrolyte pump OFF")
                    print(f"  ✓ Electrolyte injection completed (15 sec)")
                else:
                    print(f"  ⚠️  Warning: Failed to start electrolyte pump")
            except Exception as e:
                print(f"  ⚠️  Warning: Electrolyte injection failed: {e}")
        else:
            print(f"  Electrolyte injection is SKIPPED (skip_washing=True)")

        print(f"\n{'='*70}")
        print(f"  ✓ Physical Experiment {run_id} COMPLETED")
        print(f"  - CV before activation: {'SKIPPED' if cv_before_success is None else ('SUCCESS' if cv_before_success else 'FAILED')}")
        print(f"  - CV after activation: {'SUCCESS' if cv_after_success else 'FAILED'}")
        print(f"  - Using CV {'BEFORE' if USE_CV_BEFORE_ACTIVATION else 'AFTER'} activation for NIMO")
        print(f"{'='*70}")
        return True

    except Exception as e:
        print(f"\n{'='*70}")
        print(f"  ✗ Error during physical experiment {run_id}: {e}")
        print(f"{'='*70}")
        import traceback
        traceback.print_exc()
        return False
    
    finally:
        # === 確実なチャンネルクリーンアップ ===
        print(f"\n[Cleanup] Ensuring all EC-Lab channels are stopped...")
        try:
            # Ch1（電着用）の停止
            eclab.stop_channel(channel_number=1)
            sleep(1)
            print(f"  ✓ Channel 1 (deposition) stopped")
        except Exception as e:
            print(f"  ⚠️  Could not stop Channel 1: {e}")
        
        try:
            # Ch0（活性評価用）の停止
            eclab.stop_channel(channel_number=0)
            sleep(1)
            print(f"  ✓ Channel 0 (activation) stopped")
        except Exception as e:
            print(f"  ⚠️  Could not stop Channel 0: {e}")
        
        print(f"[Cleanup] Channel cleanup complete.")