# analysis_execution.py (最終版 - .mpt/.txt対応)
# EC-Labが生成する.mptまたは.txtファイルを読み込む

import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy import stats
from pathlib import Path
import warnings
import re
import os
from typing import Dict, Tuple, List, Optional

# --- Origin風グラフスタイル設定 ---
plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['font.sans-serif'] = ['Arial', 'DejaVu Sans', 'Helvetica']
plt.rcParams['font.size'] = 12
plt.rcParams['axes.unicode_minus'] = False
plt.rcParams['axes.linewidth'] = 1.5
plt.rcParams['xtick.major.width'] = 1.5
plt.rcParams['ytick.major.width'] = 1.5
plt.rcParams['xtick.direction'] = 'in'
plt.rcParams['ytick.direction'] = 'in'

warnings.filterwarnings('ignore')

# === グローバル設定 ===
ELECTRODE_AREA_CM2 = 1.0  # 電極面積 [cm²]
RHE_CALIBRATION_V = 0.702  # RHE校正電位 [V] pH9.2 B+P = 0.71, pH12.3 P = 0.85

# === 設定: どちらのCVをNIMOに返すか ===
USE_CV_BEFORE_ACTIVATION = False # True: 活性評価前, False: 活性評価後

# CV解析設定
CV_POTENTIAL_WINDOW_CENTER_BEFORE = -0.283  # 電位窓の中心 [V vs Ref] - BEFORE activation
CV_POTENTIAL_WINDOW_CENTER_AFTER = -0.283   # 電位窓の中心 [V vs Ref] - AFTER activation (Cu)-0.29V vs. Ag/AgCl, -0.283V vs. Hg/HgO
CV_POTENTIAL_WINDOW_HALFWIDTH = 0.003  # 電位窓の半幅 [V]
CV_SCAN_RATES_MV_S = [20, 40, 60, 80, 100]  # Cdl計算用のスキャン速度 [mV/s]
# CV_SCAN_RATES_MV_S = [50, 100, 150, 200, 300] Ni用
CV_SCAN_RATE_BACK_MV_S = 100  # 最後の戻りスキャン速度 [mV/s] (Cdl計算には使用しない)

# CP解析設定
CP_CURRENT_DENSITIES_MA_CM2 = [-1000, -800, -600, -400, -200, -100, -10]
CP_CURRENT_DENSITY_BACK_MA_CM2 = -600  # 最後の戻りCP電流密度 [mA/cm²]
CP_OVERPOTENTIAL_LAST_N_POINTS = 15  # 過電圧計算に使用する最後のN点


# ========================================
# ユーティリティ関数
# ========================================

def read_mpr_file(mpr_path: Path) -> pd.DataFrame:
    """
    MPRファイルに対応する.mptまたは.txtファイルを読み込む
    
    優先順位:
    1. galvanostatライブラリを使用してMPRを読み込み
    2. 同名の.mptファイルを読み込み（EC-Lab ASCII形式）
    3. 同名の.txtファイルを読み込み（EC-Labエクスポート形式）
    """
    try:
        # 方法1: galvanostatライブラリを試す
        try:
            from galvanostat import MPRfile
            mpr = MPRfile(str(mpr_path))
            df = pd.DataFrame(mpr.data)
            print(f"    ✓ Read {mpr_path.name} using galvanostat library")
            return df
        except ImportError:
            pass  # galvanostatがない場合は次の方法へ
        
        # 方法2: .mptファイルを読み込む（EC-Lab ASCII形式）
        mpt_path = mpr_path.with_suffix('.mpt')
        
        if mpt_path.exists():
            return read_mpt_file(mpt_path)
        
        # 方法3: .txtファイルを読み込む（EC-Labエクスポート）
        txt_path = mpr_path.with_suffix('.txt')
        
        if txt_path.exists():
            return read_txt_file(txt_path)
        
        print(f"    ⚠️  No readable file found for {mpr_path.name}")
        print(f"    → Please export data as .mpt or .txt from EC-Lab")
        print(f"    → Expected files: {mpt_path} or {txt_path}")
        return None
        
    except Exception as e:
        print(f"  ✗ Error reading {mpr_path.name}: {e}")
        return None


def read_mpt_file(mpt_path: Path) -> pd.DataFrame:
    """
    .mptファイル（EC-Lab ASCII形式）を読み込む
    
    Format:
    - Line 1-2: ヘッダー情報
    - Line 2に "Nb header lines : XX" があり、XXがヘッダー行数
    - ヘッダー後にタブ区切りデータ
    
    重要: "Nb header lines : 68"の場合、68行目がカラム名のヘッダー行。
           skiprows=67で1-67行目をスキップし、68行目をカラム名として読み込む。
    """
    try:
        # ヘッダー行数を取得
        with open(mpt_path, 'r', encoding='latin1') as f:
            second_line = f.readlines()[1]
        
        # "Nb header lines : 68" のような行から数値を抽出
        match = re.search(r'Nb header lines\s*:\s*(\d+)', second_line)
        if match:
            header_lines = int(match.group(1))
        else:
            print(f"    ⚠️  Could not find header line count in {mpt_path.name}")
            header_lines = 68  # デフォルト値
        
        # データを読み込み
        # skiprows=Nは「最初のN行をスキップ」を意味する
        # header_lines行目（例: 68行目）がカラム名なので、その前の行（67行）をスキップ
        df = pd.read_csv(mpt_path, 
                        sep='\t', 
                        encoding='latin1',
                        skiprows=header_lines - 1,  # ★修正: ヘッダー行の直前までスキップ
                        on_bad_lines='skip')
        
        print(f"    ✓ Read {mpt_path.name} (EC-Lab .mpt format, header at line {header_lines})")
        return df
        
    except Exception as e:
        print(f"    ✗ Error reading .mpt file {mpt_path.name}: {e}")
        return None


def read_txt_file(txt_path: Path) -> pd.DataFrame:
    """
    .txtファイル（EC-Labエクスポート形式）を読み込む
    """
    try:
        # ヘッダー行を探す
        with open(txt_path, 'r', encoding='latin1') as f:
            lines = f.readlines()
        
        header_line = 0
        for i, line in enumerate(lines):
            if 'mode' in line.lower() or 'Ewe/V' in line or 'time/s' in line or 'freq/Hz' in line:
                header_line = i
                break
        
        # データを読み込み
        df = pd.read_csv(txt_path, 
                       sep='\t', 
                       encoding='latin1',
                       skiprows=header_line,
                       on_bad_lines='skip')
        
        print(f"    ✓ Read {txt_path.name} (.txt export format)")
        return df
        
    except Exception as e:
        print(f"    ✗ Error reading .txt file {txt_path.name}: {e}")
        return None

# 動的なヘッダー行の検出
def get_header_line_index(file_path, encoding='latin1'):
    """
    MPTファイルのヘッダー行（カラム名が書かれている行）のインデックスを返す。
    行数指定ではなく、キーワード検索で動的に特定する。
    """
    # 検索キーワード (freq/Hz は今回のファイルで確認された表記)
    target_keywords = ['Freq', 'time/s', 'Re(Z)', 'freq/Hz', '<Ewe>/V']
    
    try:
        with open(file_path, 'r', encoding=encoding) as f:
            for i, line in enumerate(f):
                # キーワードのいずれかが含まれていれば、それがヘッダー行
                if any(keyword in line for keyword in target_keywords):
                    # メタデータ行（Nb header linesなど）を除外
                    if "Nb header lines" not in line:
                        return i
                    
        # 見つからなかった場合
        print(f"  Warning: Header keywords not found in {os.path.basename(file_path)}. Using default skiprows=0.")
        return 0
        
    except Exception as e:
        print(f"  Error reading file for header detection: {e}")
        return 0

def apply_ir_correction(df: pd.DataFrame, r_ohmic: float) -> pd.DataFrame:
    """
    iR補正を適用する
    """
    df = df.copy()
    
    # カラム名のバリエーションに対応
    voltage_col = None
    current_col = None
    
    # デバッグ: カラム名を表示
    print(f"    [DEBUG] Available columns: {[repr(col) for col in df.columns.tolist()[:5]]}")
    
    # 電位カラムを探す（複数のバリエーションに対応）
    for col_name in df.columns:
        col_clean = col_name.strip()
        # CVファイル: Ewe/V
        # CPファイル: <Ewe/V>
        # PEISファイル: <Ewe>/V
        if col_clean in ['Ewe/V', 'Ewe', '<Ewe>/V', '<Ewe>', '<Ewe/V>']:
            voltage_col = col_name
            print(f"    [DEBUG] Found voltage column: {repr(voltage_col)}")
            break
    
    # 電流カラムを探す（複数のバリエーションに対応）
    for col_name in df.columns:
        col_clean = col_name.strip()
        if col_clean in ['<I>/mA', 'I/mA', '<I>', 'I']:
            current_col = col_name
            print(f"    [DEBUG] Found current column: {repr(current_col)}")
            break
    
    if voltage_col is None or current_col is None:
        print(f"    ⚠️  Required columns not found in dataframe")
        print(f"    Available columns: {df.columns.tolist()}")
        raise ValueError(f"Required columns not found. Available: {df.columns.tolist()}")
    
    # 電流の単位を確認・変換
    current_values = df[current_col].copy()
    
    # ===重要: 電流単位の正しい解釈===
    # CVファイル: <I>/mA → 既にmA単位で記録されている
    # CPファイル: I/mA → 既にmA単位で記録されている
    # 全てmA単位で統一（μA変換は不要で混乱を招く）
    
    print(f"    → Current values are in mA (unit: mA)")
    # 以前の間違った変換は削除
    
    # iR補正
    # 陰極電流（負）の場合: Ewe - (I_mA/1000) * R = Ewe - (負値/1000) * R = Ewe + 正値
    # → 電位は正側にシフト（これは正しい）
    df['Ewe_iR_corrected'] = df[voltage_col] - (current_values / 1000) * r_ohmic
    
    # RHE変換
    df['E_vs_RHE'] = df['Ewe_iR_corrected'] + RHE_CALIBRATION_V
    
    # 電流密度（正規化）- CPデータ用
    df['j_mA_cm2'] = current_values / ELECTRODE_AREA_CM2
    
    return df


def find_cycle_data_files(cycle_dir: Path, pattern: str) -> List[Path]:
    """
    サイクルフォルダ内から特定パターンのファイルを検索
    """
    files = sorted(cycle_dir.glob(pattern))
    return files


def extract_r_ohmic_from_peis(peis_file: Path) -> float:
    """
    PEISファイルからR_ohmicを抽出する
    """
    try:
        # read_mpr_file関数を使用（.mpt自動検出）
        df = read_mpr_file(peis_file)
        if df is None:
            return None
        
        # 実部（Re(Z)）カラムを探す
        re_z_col = None
        for col_name in df.columns:
            col_clean = col_name.strip()
            if col_clean in ['Re(Z)/Ohm', 'Re(Z)', 'ReZ', 'ReZ/Ohm']:
                re_z_col = col_name
                break
        
        if re_z_col is None:
            print(f"    ⚠️  Re(Z) column not found in {peis_file.name}")
            print(f"    Available columns: {df.columns.tolist()}")
            return None
        
        # 実部（Re(Z)）が最小の点を探す（高周波数領域）
        r_ohmic = df[re_z_col].min()
        
        print(f"    ✓ Extracted R_ohmic = {r_ohmic:.6f} Ω from {peis_file.name}")
        return r_ohmic
        
    except Exception as e:
        print(f"  ✗ Error extracting R_ohmic from {peis_file.name}: {e}")
        return None


# ========================================
# CV解析関数
# ========================================

def analyze_cv_data(cycle_dir: Path, r_ohmic: float, run_id: str, 
                    cv_prefix: str = "cv_before_activation",
                    potential_window_center: float = -0.305) -> Tuple[float, bool]:
    """
    CVデータを解析してCdlを計算
    
    Parameters:
    -----------
    potential_window_center: float - 電位窓の中心 [V vs Ref]
    """
    print(f"\n  === CV解析開始 ({cv_prefix}) ===")
    
    # CV MPRファイルを検索
    # Technique 03: 300 mV/s (activation, 200 cycles) - 除外
    # Technique 04-08: 100, 80, 60, 40, 20 mV/s - Cdl計算用
    # Technique 09: 100 mV/s (back) - プロット用のみ、Cdl計算には使用しない
    cv_files = []
    cv_files_back = []  # 100 mV/s (back)用
    
    # Technique 4-8 (Cdl計算用)
    for technique_num in range(4, 9):
        pattern = f"{cv_prefix}_*_{technique_num:02d}_CV_*.mpr"
        files = find_cycle_data_files(cycle_dir, pattern)
        if files:
            cv_files.extend(files)
    
    # Technique 9 (100 mV/s back)
    pattern_back = f"{cv_prefix}_*_09_CV_*.mpr"
    files_back = find_cycle_data_files(cycle_dir, pattern_back)
    if files_back:
        cv_files_back.extend(files_back)
    
    if not cv_files:
        print(f"  ✗ No {cv_prefix} CV files found in {cycle_dir}")
        return None, False
    
    print(f"  Found {len(cv_files)} CV file(s) for Cdl calculation")
    if cv_files_back:
        print(f"  Found {len(cv_files_back)} CV file(s) for 100 mV/s (back)")
    
    # 各CVファイルを解析
    cv_data_by_scan_rate = {}  # {scan_rate: DataFrame}
    
    # スキャン速度のマッピング（CV.mpsの定義順）
    # Technique 4 → 50 mV/s
    # Technique 5 → 40 mV/s
    # Technique 6 → 30 mV/s
    # Technique 7 → 20 mV/s
    # Technique 8 → 10 mV/s
    #TECHNIQUE_TO_SCAN_RATE = {   Ni用
     #   3: 300,
      #  4: 250,
      #  5: 200,
      #  6: 150,
      #  7: 100,
      #  8: 50
    #}

    TECHNIQUE_TO_SCAN_RATE = {   #Cu用
        3: 300,
        4: 100,
        5: 80,
        6: 60,
        7: 40,
        8: 20
    }
    
    for idx, cv_file in enumerate(sorted(cv_files)):
        print(f"  Processing {cv_file.name}...")
        
        df = read_mpr_file(cv_file)
        if df is None:
            continue
        
        # iR補正を適用
        try:
            df = apply_ir_correction(df, r_ohmic)
        except ValueError as e:
            print(f"    ✗ Failed to apply iR correction: {e}")
            continue
        
        # === 最後の完全なサイクルを選択 ===
        if 'cycle number' not in df.columns:
            print(f"    ⚠️  'cycle number' column not found, using all data")
            selected_cycle = df
        else:
            max_cycle = df['cycle number'].max()
            min_cycle = df['cycle number'].min()
            unique_cycles = df['cycle number'].nunique()
            
            print(f"    [DEBUG] cycle number stats: min={min_cycle}, max={max_cycle}, unique={unique_cycles}")
            
            # max_cycleがNaNの場合（全てのcycle numberがNaN）
            if pd.isna(max_cycle):
                print(f"    ⚠️  'cycle number' column contains only NaN, using all data")
                selected_cycle = df
            else:
                selected_cycle = None
                
                # 最後から遡って完全なサイクルを探す
                for cycle_offset in range(int(max_cycle)):
                    target_cycle = max_cycle - cycle_offset
                    if target_cycle < 1:
                        break
                    
                    cycle_data = df[df['cycle number'] == target_cycle].copy()
                    if len(cycle_data) < 10:  # 最低限のデータ点数
                        continue
                    
                    # 電位範囲をチェック
                    cycle_data['dE'] = cycle_data['Ewe_iR_corrected'].diff()
                    anodic_part = cycle_data[cycle_data['dE'] > 0]
                    cathodic_part = cycle_data[cycle_data['dE'] < 0]
                    
                    if anodic_part.empty or cathodic_part.empty:
                        continue
                    
                    # 電位範囲を計算
                    total_span = cycle_data['Ewe_iR_corrected'].max() - cycle_data['Ewe_iR_corrected'].min()
                    if total_span == 0:
                        continue
                    
                    anodic_span = anodic_part['Ewe_iR_corrected'].max() - anodic_part['Ewe_iR_corrected'].min()
                    cathodic_span = cathodic_part['Ewe_iR_corrected'].max() - cathodic_part['Ewe_iR_corrected'].min()
                    
                    # アノード・カソード両方が全体の80%以上をカバーしているかチェック
                    # (測定が途中で止まった場合に備えて、90%から80%に緩和)
                    completeness_threshold = 0.80
                    anodic_completeness = anodic_span / total_span if total_span > 0 else 0
                    cathodic_completeness = cathodic_span / total_span if total_span > 0 else 0
                    
                    if anodic_completeness > completeness_threshold and \
                       cathodic_completeness > completeness_threshold:
                        selected_cycle = cycle_data
                        print(f"    → Selected cycle {int(target_cycle)} for analysis (completeness: anodic={anodic_completeness:.1%}, cathodic={cathodic_completeness:.1%})")
                        break
                
                if selected_cycle is None:
                    print(f"    ⚠️  No complete cycle found, using all data")
                    selected_cycle = df
        
        df = selected_cycle
        
        # === Technique番号からスキャン速度を決定 ===
        # ファイル名例: cv_before_activation_cycle1_prop0_idx2_04_CV_C01.mpr
        # テクニック番号（数値2桁）を正規表現で抽出
        match = re.search(r'_(\d{2})_[A-Z]+_', cv_file.stem)
        if match:
            technique_num = int(match.group(1))
            
            # Technique 3は300 mV/sなので警告 → 消去
            #if technique_num == 3:
            #    print(f"    ⚠️  Warning: Technique 3 (300 mV/s activation) should not be used for Cdl calculation")
            #    print(f"    → Skipping this file")
            #    continue
            
            # マッピングテーブルから取得
            if technique_num in TECHNIQUE_TO_SCAN_RATE:
                scan_rate = TECHNIQUE_TO_SCAN_RATE[technique_num]
                print(f"    → Technique {technique_num:02d} mapped to {scan_rate} mV/s")
            else:
                print(f"    ⚠️  Unknown technique number {technique_num}, skipping")
                continue
        else:
            print(f"    ✗ Could not extract technique number from filename: {cv_file.name}")
            continue
        
        df['scan_rate_mV_s'] = scan_rate
        cv_data_by_scan_rate[scan_rate] = df
    
    # === 100 mV/s (back) の処理 ===
    if cv_files_back:
        for cv_file_back in sorted(cv_files_back):
            print(f"  Processing {cv_file_back.name} (300 mV/s back)...")
            
            df_back = read_mpr_file(cv_file_back)
            if df_back is None:
                continue
            
            # iR補正を適用
            try:
                df_back = apply_ir_correction(df_back, r_ohmic)
            except ValueError as e:
                print(f"    ✗ Failed to apply iR correction: {e}")
                continue
            
            # 最後のサイクルを選択（同じロジック）
            if 'cycle number' not in df_back.columns:
                selected_cycle_back = df_back
            else:
                max_cycle = df_back['cycle number'].max()
                if pd.isna(max_cycle):
                    selected_cycle_back = df_back
                else:
                    selected_cycle_back = None
                    for cycle_offset in range(int(max_cycle)):
                        target_cycle = max_cycle - cycle_offset
                        if target_cycle < 1:
                            break
                        cycle_data = df_back[df_back['cycle number'] == target_cycle].copy()
                        if len(cycle_data) >= 10:
                            cycle_data['dE'] = cycle_data['Ewe_iR_corrected'].diff()
                            anodic_part = cycle_data[cycle_data['dE'] > 0]
                            cathodic_part = cycle_data[cycle_data['dE'] < 0]
                            if not anodic_part.empty and not cathodic_part.empty:
                                total_span = cycle_data['Ewe_iR_corrected'].max() - cycle_data['Ewe_iR_corrected'].min()
                                if total_span > 0:
                                    anodic_span = anodic_part['Ewe_iR_corrected'].max() - anodic_part['Ewe_iR_corrected'].min()
                                    cathodic_span = cathodic_part['Ewe_iR_corrected'].max() - cathodic_part['Ewe_iR_corrected'].min()
                                    if (anodic_span / total_span > 0.80) and (cathodic_span / total_span > 0.80):
                                        selected_cycle_back = cycle_data
                                        print(f"    → Selected cycle {int(target_cycle)} for 100 mV/s (back)")
                                        break
                    if selected_cycle_back is None:
                        selected_cycle_back = df_back
            
            df_back = selected_cycle_back
            df_back['scan_rate_mV_s'] = 100.0  # 100 mV/s (back)
            
            # "100 (back)" というキーで保存
            cv_data_by_scan_rate['100 (back)'] = df_back
            print(f"    → Added 100 mV/s (back) data")
    
    if not cv_data_by_scan_rate:
        print(f"  ✗ Failed to process any CV files")
        return None, False
    
    # グラフ出力用フォルダ作成
    plots_dir = cycle_dir / 'plots'
    plots_dir.mkdir(exist_ok=True)
    
    # === CV iR補正グラフを各スキャン速度ごとに出力 ===
    plot_cv_ir_corrected_curves(cv_data_by_scan_rate, plots_dir, run_id, cv_prefix)
    
    # === Cdl計算（電位窓法） ===
    cdl_value, cdl_stats = calculate_cdl_from_cv_data(cv_data_by_scan_rate, plots_dir, run_id, cv_prefix,
                                                        potential_window_center=potential_window_center)
    
    if cdl_value is not None:
        print(f"  ✓ Cdl ({cv_prefix}) = {cdl_value:.2f} mF/cm²")
        return cdl_value, cdl_stats, True
    else:
        print(f"  ✗ Failed to calculate Cdl")
        return None, {}, False


def plot_cv_ir_corrected_curves(cv_data_by_scan_rate: Dict[float, pd.DataFrame], 
                                  plots_dir: Path, run_id: str, cv_prefix: str):
    """
    CVのiR補正後カーブを各スキャン速度ごとにプロット
    """
    print(f"  Plotting CV curves (iR-corrected) for {cv_prefix}...")
    
    # フォント設定をArialに統一
    plt.rcParams['font.family'] = 'Arial'
    plt.rcParams['mathtext.fontset'] = 'custom'
    plt.rcParams['mathtext.it'] = 'Arial:italic:bold'  # 斜体も太字に
    plt.rcParams['mathtext.rm'] = 'Arial'
    plt.rcParams['mathtext.bf'] = 'Arial:bold'
    
    # スキャン速度でソート（100 (back)は最後に）
    scan_rate_keys = []
    back_key = None
    for key in cv_data_by_scan_rate.keys():
        if isinstance(key, str) and 'back' in key:
            back_key = key
        else:
            scan_rate_keys.append(key)
    
    # 数値でソート（降順）
    sorted_scan_rates = sorted(scan_rate_keys, reverse=True)
    
    # 100 (back)を最後に追加
    if back_key is not None:
        sorted_scan_rates.append(back_key)
    
    colors = plt.cm.Reds(np.linspace(0.9, 0.3, len(sorted_scan_rates)))
    
    fig, ax = plt.subplots(figsize=(10, 7))
    
    for idx, scan_rate in enumerate(sorted_scan_rates):
        df = cv_data_by_scan_rate[scan_rate]
        
        # ラベル作成
        if isinstance(scan_rate, str) and 'back' in scan_rate:
            label = f'{scan_rate} mV/s'
        else:
            label = f'{scan_rate:.0f} mV/s'
        
        ax.plot(df['E_vs_RHE'], df['j_mA_cm2'], 
                color=colors[idx], linewidth=1.5, alpha=0.8,
                label=label)
    
    # ラベルをArialで、変数は斜体に、全て太字
    ax.set_xlabel(r'$\mathbf{\mathit{E}}$ $\mathbf{-}$ $\mathbf{\mathit{i}}$$\mathbf{R}$ / V vs. RHE', 
                  fontsize=16, fontweight='bold')
    ax.set_ylabel(r'$\mathbf{\mathit{j}}$ / mA cm$\mathbf{^{-2}}$', 
                  fontsize=16, fontweight='bold')
    ax.set_title(f'CV (iR-corrected) - {cv_prefix}', fontsize=18, fontweight='bold', fontname='Arial')
    ax.tick_params(labelsize=14, width=1.5, length=6)
    ax.grid(True, alpha=0.3, linewidth=0.8)
    
    for spine in ax.spines.values():
        spine.set_linewidth(1.5)
    
    # 凡例の枠を削除、フォントサイズを1.5倍（12→18）
    ax.legend(fontsize=18, frameon=False, loc='best')
    
    output_path = plots_dir / f'CV_iR_corrected_{cv_prefix}_{run_id}.png'
    fig.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close(fig)
    
    # フォント設定をリセット
    plt.rcParams.update(plt.rcParamsDefault)
    
    print(f"    ✓ Saved: {output_path.name}")




def calculate_cdl_from_cv_data(cv_data_by_scan_rate: Dict[float, pd.DataFrame], 
                                 plots_dir: Path, run_id: str, cv_prefix: str,
                                 potential_window_center: float = -0.305) -> Tuple[float, Dict]:
    """
    電位窓法でCdlを計算
    
    Parameters:
    -----------
    potential_window_center: float - 電位窓の中心 [V vs Ref]
    
    Returns:
    --------
    cdl_value: float - Cdl値 (mF/cm²)
    stats_dict: dict - 統計情報 {slope, intercept, r_squared, equation}
    """
    print(f"  Calculating Cdl using potential window method for {cv_prefix}...")
    
    e_min = potential_window_center - CV_POTENTIAL_WINDOW_HALFWIDTH
    e_max = potential_window_center + CV_POTENTIAL_WINDOW_HALFWIDTH
    
    print(f"    Potential window: {e_min:.3f} to {e_max:.3f} V vs. Ref (center: {potential_window_center:.3f})")
    
    # 電流カラム名を取得（最初のDataFrameから）
    first_df = next(iter(cv_data_by_scan_rate.values()))
    current_col = None
    for col in first_df.columns:
        col_clean = col.strip().strip("'\"")
        if col_clean in ['<I>/mA', 'I/mA', '<I>', 'I']:
            current_col = col
            break
    
    if current_col is None:
        print(f"    ✗ Current column not found in CV data")
        return None, {}
    
    print(f"    [DEBUG] Using current column: {repr(current_col)}")
    
    scan_rates = []
    delta_currents = []
    anodic_currents = []  # 追加
    cathodic_currents = []  # 追加
    
    # 100 mV/s (back)用の変数（プロット用のみ）
    scan_rate_back = None
    delta_current_back = None
    anodic_current_back = None  # 追加
    cathodic_current_back = None  # 追加
    
    for scan_rate, df in cv_data_by_scan_rate.items():
        if 'Ewe_iR_corrected' in df.columns:
            # E_vs_Ref は iR補正後の電位そのもの（参照電極に対する電位）
            df['E_vs_Ref'] = df['Ewe_iR_corrected']
        else:
            print(f"    ⚠️  Cannot find iR-corrected potential for {scan_rate} mV/s")
            continue
        
        # デバッグ: 電位範囲を表示
        e_min_data = df['E_vs_Ref'].min()
        e_max_data = df['E_vs_Ref'].max()
        
        # スキャン速度を表示用に文字列化
        if isinstance(scan_rate, str) and 'back' in scan_rate:
            print(f"    [DEBUG] 100 mV/s (back): E_vs_Ref range = {e_min_data:.3f} to {e_max_data:.3f} V")
        else:
            print(f"    [DEBUG] {scan_rate} mV/s: E_vs_Ref range = {e_min_data:.3f} to {e_max_data:.3f} V")
        
        mask = (df['E_vs_Ref'] >= e_min) & (df['E_vs_Ref'] <= e_max)
        window_data = df[mask].copy()
        
        if len(window_data) < 2:
            if isinstance(scan_rate, str) and 'back' in scan_rate:
                print(f"    ⚠️  Insufficient data in potential window for 100 mV/s (back) (found {len(window_data)} points)")
            else:
                print(f"    ⚠️  Insufficient data in potential window for {scan_rate} mV/s (found {len(window_data)} points)")
            continue
        
        # スキャン方向の判定：電位の微分で前進/後退を分離
        window_data['dE'] = window_data['E_vs_Ref'].diff()
        anodic_scan = window_data[window_data['dE'] > 0]  # 電位上昇（アノードスキャン）
        cathodic_scan = window_data[window_data['dE'] < 0]  # 電位下降（カソードスキャン）
        
        if len(anodic_scan) < 2 or len(cathodic_scan) < 2:
            if isinstance(scan_rate, str) and 'back' in scan_rate:
                print(f"    ⚠️  Insufficient anodic or cathodic data for 100 mV/s (back)")
            else:
                print(f"    ⚠️  Insufficient anodic or cathodic data for {scan_rate} mV/s")
            continue
        
        # mA単位の電流値を使用し、電流密度に変換
        i_anodic = anodic_scan[current_col].mean() / ELECTRODE_AREA_CM2  # mA/cm²
        i_cathodic = cathodic_scan[current_col].mean() / ELECTRODE_AREA_CM2  # mA/cm²
        delta_i = abs(i_anodic - i_cathodic)  # mA/cm²
        
        # 100 (back) は Cdl計算から除外、但しプロット用に保存
        if isinstance(scan_rate, str) and 'back' in scan_rate:
            print(f"    100 mV/s (back): Δi = {delta_i:.6f} mA/cm² (for plotting only)")
            # Extract numeric scan rate from key (e.g., '300 (back)' → 300)
            back_rate_mV = float(scan_rate.split()[0]) if isinstance(scan_rate, str) else scan_rate
            scan_rate_back = back_rate_mV / 1000  # mV/s → V/s
            delta_current_back = delta_i
            anodic_current_back = i_anodic  
            cathodic_current_back = i_cathodic  
        else:
            scan_rates.append(scan_rate / 1000)  # mV/s → V/s
            delta_currents.append(delta_i)
            anodic_currents.append(i_anodic)  # 追加
            cathodic_currents.append(i_cathodic)  # 追加
            print(f"    {scan_rate} mV/s: Δi = {delta_i:.6f} mA/cm²")
    
    if len(scan_rates) < 3:
        print(f"    ✗ Insufficient scan rates for linear regression (need ≥3)")
        return None, {}
    
    scan_rates_arr = np.array(scan_rates)
    delta_currents_arr = np.array(delta_currents)
    
    slope, intercept, r_value, p_value, std_err = stats.linregress(scan_rates_arr, delta_currents_arr)
    r_squared = r_value ** 2
    
    # 正しいCdl計算（電流密度ベース）
    # Δi (mA/cm²) / (2 × ν (V/s)) = mF/cm²
    # slope = Δi / ν の単位: (mA/cm²) / (V/s) = mA·s/(cm²·V) = mF/cm²
    # したがって、slope の単位は既に mF/cm²
    cdl_value = slope / 2  # mF/cm²
    
    # 回帰式の文字列表記
    equation = f"Δi = {slope:.4f}ν + {intercept:.4f}"
    
    # 統計情報をまとめる
    stats_dict = {
        'slope': slope,
        'intercept': intercept,
        'r_squared': r_squared,
        'equation': equation,
        'n_points': len(scan_rates)
    }
    
    print(f"    Linear regression: slope = {slope:.6f} (mA/cm²)/(V/s), R² = {r_squared:.4f}")
    print(f"    Equation: {equation}")
    print(f"    Cdl = {cdl_value:.2f} mF/cm²")
    
    plot_cdl_regression(scan_rates_arr, delta_currents_arr,
                        np.array(anodic_currents), np.array(cathodic_currents),  # 追加
                        slope, intercept, r_value, 
                        cdl_value, plots_dir, run_id, cv_prefix,
                        scan_rate_back, delta_current_back,
                        anodic_current_back, cathodic_current_back)  # 追加
    
    return cdl_value, stats_dict


def plot_cdl_regression(scan_rates, delta_currents, anodic_currents, cathodic_currents,
                        slope, intercept, r_value,
                        cdl_mF_cm2, plots_dir: Path, run_id: str, cv_prefix: str,
                        scan_rate_back=None, delta_current_back=None,
                        anodic_current_back=None, cathodic_current_back=None):
    """
    Cdl計算用の線形回帰プロット（2枚構成）
    - プロット1: Δi vs スキャン速度（Cdl計算用）
    - プロット2: アノード・カソード電流 vs スキャン速度（詳細解析用）
    
    Parameters:
    -----------
    scan_rates : array - スキャン速度 [V/s]
    delta_currents : array - Δi（アノード-カソード電流差）[mA/cm²]
    anodic_currents : array - アノード電流 [mA/cm²]
    cathodic_currents : array - カソード電流 [mA/cm²]
    slope, intercept, r_value : float - 線形回帰パラメータ
    cdl_mF_cm2 : float - Cdl値 [mF/cm²]
    plots_dir : Path - 保存先ディレクトリ
    run_id : str - 実験ID
    cv_prefix : str - CVプレフィックス
    scan_rate_back : float or None - 100 mV/s (back)のスキャン速度 [V/s]
    delta_current_back : float or None - 100 mV/s (back)のΔi [mA/cm²]
    anodic_current_back : float or None - 100 mV/s (back)のアノード電流 [mA/cm²]
    cathodic_current_back : float or None - 100 mV/s (back)のカソード電流 [mA/cm²]
    """
    print(f"  Plotting Cdl regression (2 plots) for {cv_prefix}...")
    
    # フォント設定をArialに統一
    plt.rcParams['font.family'] = 'Arial'
    plt.rcParams['mathtext.fontset'] = 'custom'
    plt.rcParams['mathtext.it'] = 'Arial:italic:bold'
    plt.rcParams['mathtext.rm'] = 'Arial'
    plt.rcParams['mathtext.bf'] = 'Arial:bold'
    
    # ========================================
    # プロット1: Δi vs スキャン速度
    # ========================================
    fig1, ax1 = plt.subplots(figsize=(10, 7))
    
    # 回帰計算に使用した5点をプロット
    ax1.scatter(scan_rates * 1000, delta_currents, s=150, marker='o', 
               color='blue', edgecolors='black', linewidths=1.5, alpha=0.7, 
               label='Data (for regression)', zorder=5)
    
    # 100 mV/s (back)をプロット（異なるマーカー）
    if scan_rate_back is not None and delta_current_back is not None:
        ax1.scatter(scan_rate_back * 1000, delta_current_back, s=150, marker='s', 
                   color='#FF6B6B', edgecolors='#8B0000', linewidths=1.5, alpha=0.7, 
                   label='100 mV/s (back)', zorder=4)
    
    # 回帰直線
    scan_rate_fit = np.linspace(scan_rates.min(), scan_rates.max(), 100)
    delta_i_fit = slope * scan_rate_fit + intercept
    ax1.plot(scan_rate_fit * 1000, delta_i_fit, 'r--', linewidth=2, 
            label=f'Fit: Cdl = {cdl_mF_cm2:.2f} mF/cm² (R² = {r_value**2:.4f})', zorder=3)
    
    # ラベル設定
    ax1.set_xlabel(r'Scan rate / mV s$\mathbf{^{-1}}$', fontsize=16, fontweight='bold')
    ax1.set_ylabel(r'$\mathbf{\Delta}$$\mathbf{\mathit{i}}$ / mA cm$\mathbf{^{-2}}$', 
                  fontsize=16, fontweight='bold')
    ax1.set_title(f'Cdl Calculation - {cv_prefix}', fontsize=18, fontweight='bold', fontname='Arial')
    ax1.tick_params(labelsize=14, width=1.5, length=6)
    ax1.grid(True, alpha=0.3, linewidth=0.8)
    
    for spine in ax1.spines.values():
        spine.set_linewidth(1.5)
    
    ax1.legend(fontsize=12, frameon=True, fancybox=False, edgecolor='black', framealpha=1)
    legend = ax1.get_legend()
    legend.get_frame().set_linewidth(1.5)
    
    # プロット1を保存
    output_path1 = plots_dir / f'Cdl_regression_{cv_prefix}_{run_id}.png'
    fig1.savefig(output_path1, dpi=300, bbox_inches='tight')
    plt.close(fig1)
    print(f"    ✓ Saved: {output_path1.name}")
    
    # ========================================
    # プロット2: アノード・カソード電流 vs スキャン速度
    # ========================================
    fig2, ax2 = plt.subplots(figsize=(10, 7))
    
    # アノード電流
    ax2.scatter(scan_rates * 1000, anodic_currents, s=150, marker='^', 
               color='#FF4444', edgecolors='black', linewidths=1.5, alpha=0.7, 
               label='Anodic current', zorder=5)
    
    # カソード電流
    ax2.scatter(scan_rates * 1000, cathodic_currents, s=150, marker='v', 
               color='#4444FF', edgecolors='black', linewidths=1.5, alpha=0.7, 
               label='Cathodic current', zorder=5)
    
    # 100 mV/s (back) - アノード
    if scan_rate_back is not None and anodic_current_back is not None:
        ax2.scatter(scan_rate_back * 1000, anodic_current_back, s=150, marker='s', 
                   color='#FF6B6B', edgecolors='#8B0000', linewidths=1.5, alpha=0.7, 
                   label='100 mV/s (back) - anodic', zorder=4)
    
    # 100 mV/s (back) - カソード
    if scan_rate_back is not None and cathodic_current_back is not None:
        ax2.scatter(scan_rate_back * 1000, cathodic_current_back, s=150, marker='s', 
                   color='#6B6BFF', edgecolors='#00008B', linewidths=1.5, alpha=0.7, 
                   label='100 mV/s (back) - cathodic', zorder=4)
    
    # 線形フィット - アノード
    slope_anodic, intercept_anodic, r_anodic, _, _ = stats.linregress(scan_rates, anodic_currents)
    anodic_fit = slope_anodic * scan_rate_fit + intercept_anodic
    ax2.plot(scan_rate_fit * 1000, anodic_fit, '--', linewidth=2, color='#CC0000',
            label=f'Anodic fit: R² = {r_anodic**2:.4f}', zorder=3)
    
    # 線形フィット - カソード
    slope_cathodic, intercept_cathodic, r_cathodic, _, _ = stats.linregress(scan_rates, cathodic_currents)
    cathodic_fit = slope_cathodic * scan_rate_fit + intercept_cathodic
    ax2.plot(scan_rate_fit * 1000, cathodic_fit, '--', linewidth=2, color='#0000CC',
            label=f'Cathodic fit: R² = {r_cathodic**2:.4f}', zorder=3)
    
    # ラベル設定
    ax2.set_xlabel(r'Scan rate / mV s$\mathbf{^{-1}}$', fontsize=16, fontweight='bold')
    ax2.set_ylabel(r'$\mathbf{\mathit{i}}$ / mA cm$\mathbf{^{-2}}$', 
                  fontsize=16, fontweight='bold')
    ax2.set_title(f'Anodic & Cathodic Currents - {cv_prefix}', fontsize=18, fontweight='bold', fontname='Arial')
    ax2.tick_params(labelsize=14, width=1.5, length=6)
    ax2.grid(True, alpha=0.3, linewidth=0.8)
    
    for spine in ax2.spines.values():
        spine.set_linewidth(1.5)
    
    ax2.legend(fontsize=11, frameon=True, fancybox=False, edgecolor='black', framealpha=1)
    legend = ax2.get_legend()
    legend.get_frame().set_linewidth(1.5)
    
    # プロット2を保存
    output_path2 = plots_dir / f'Cdl_anodic_cathodic_{cv_prefix}_{run_id}.png'
    fig2.savefig(output_path2, dpi=300, bbox_inches='tight')
    plt.close(fig2)
    print(f"    ✓ Saved: {output_path2.name}")
    
    # フォント設定をリセット
    plt.rcParams.update(plt.rcParamsDefault)





# ========================================
# CP解析関数
# ========================================

def analyze_cp_data(cycle_dir: Path, run_id: str) -> Tuple[float, Dict, bool]:
    """
    CPデータを解析して過電圧を計算（各CPに対応するPEISでiR補正）
    
    Returns:
    --------
    overpotential_for_nimo: float - NIMO用の過電圧（-600 mAでの値、前半）
    cp_details: dict - 全CPの詳細データ
    success: bool - 成功フラグ
    """
    print(f"\n  === CP解析開始 ===")
    
    # 前半のCP/PEISペア
    cp_peis_pairs = [
        (2, 3, -1000),
        (4, 5, -800),
        (6, 7, -600),
        (8, 9, -400),
        (10, 11, -200),
        (12, 13, -100),
        (14, 15, -10),
    ]
    
    # 後半のCP/PEISペア（-600 mA back, -10 mA back）
    cp_peis_pairs_back = [
        (16, 17, -600, 'back'),
        (18, 19, -10, 'back'),
    ]
    
    cp_data_list = []
    cp_data_list_back = []  # -600 mA (back)用
    cp_details = {}  # 各CPの詳細情報を格納
    
    for cp_tech, peis_tech, current_mA in cp_peis_pairs:
        print(f"\n  Processing CP @ {current_mA} mA (Technique {cp_tech:02d})...")
        
        cp_pattern = f"activation_*_{cp_tech:02d}_CP_*.mpr"
        cp_files = find_cycle_data_files(cycle_dir, cp_pattern)
        
        if not cp_files:
            print(f"    ⚠️  CP file not found for technique {cp_tech:02d}")
            continue
        
        cp_file = cp_files[0]
        
        peis_pattern = f"activation_*_{peis_tech:02d}_PEIS_*.mpr"
        peis_files = find_cycle_data_files(cycle_dir, peis_pattern)
        
        if not peis_files:
            print(f"    ⚠️  PEIS file not found for technique {peis_tech:02d}")
            continue
        
        peis_file = peis_files[0]
        
        r_ohmic = extract_r_ohmic_from_peis(peis_file)
        if r_ohmic is None:
            print(f"    ✗ Failed to extract R_ohmic from {peis_file.name}")
            continue
        
        df = read_mpr_file(cp_file)
        if df is None:
            continue
        
        try:
            df = apply_ir_correction(df, r_ohmic)
        except ValueError as e:
            print(f"    ✗ Failed to apply iR correction: {e}")
            continue
        
        # デバッグ: 電流値の範囲を確認
        if 'I/mA' in df.columns:
            i_min = df['I/mA'].min()
            i_max = df['I/mA'].max()
            i_mean = df['I/mA'].mean()
            print(f"    [DEBUG] CP current range: {i_min:.2f} to {i_max:.2f} mA (mean: {i_mean:.2f})")
            print(f"    [DEBUG] Expected current: {current_mA} mA")
        
        if len(df) < CP_OVERPOTENTIAL_LAST_N_POINTS:
            print(f"    ⚠️  Insufficient data points ({len(df)} < {CP_OVERPOTENTIAL_LAST_N_POINTS})")
            continue
        
        last_points = df.iloc[-CP_OVERPOTENTIAL_LAST_N_POINTS:]
        
        # デバッグ: 各電位の値を確認
        voltage_col_name = next((col for col in df.columns if 'Ewe' in col and 'iR' not in col), None)
        ewe_raw_mean = None
        if voltage_col_name:
            ewe_raw_mean = last_points[voltage_col_name].mean()
            print(f"    [DEBUG] Ewe (raw) = {ewe_raw_mean:.4f} V")
        
        ewe_ir_mean = last_points['Ewe_iR_corrected'].mean()
        overpotential_V = last_points['E_vs_RHE'].mean()
        
        print(f"    R_ohmic = {r_ohmic:.6f} Ω")
        print(f"    [DEBUG] Ewe (iR-corrected) = {ewe_ir_mean:.4f} V")
        print(f"    [DEBUG] E vs. RHE = {overpotential_V:.4f} V")
        print(f"    Overpotential = {overpotential_V:.4f} V vs. RHE")
        
        current_density_mA_cm2 = current_mA / ELECTRODE_AREA_CM2
        
        # 詳細情報を保存
        cp_details[current_mA] = {
            'current_density_mA_cm2': current_density_mA_cm2,
            'r_ohmic_Ohm': r_ohmic,
            'ewe_raw_V': ewe_raw_mean,
            'ewe_iR_corrected_V': ewe_ir_mean,
            'overpotential_vs_RHE_V': overpotential_V
        }
        
        cp_data_list.append((current_density_mA_cm2, overpotential_V, df))
    
    # === -600 mA (back) の処理 ===
    for cp_tech, peis_tech, current_mA, label in cp_peis_pairs_back:
        print(f"\n  Processing CP @ {current_mA} mA ({label}) (Technique {cp_tech:02d})...")
        
        cp_pattern = f"activation_*_{cp_tech:02d}_CP_*.mpr"
        cp_files = find_cycle_data_files(cycle_dir, cp_pattern)
        
        if not cp_files:
            print(f"    ⚠️  CP file not found for technique {cp_tech:02d}")
            continue
        
        cp_file = cp_files[0]
        
        peis_pattern = f"activation_*_{peis_tech:02d}_PEIS_*.mpr"
        peis_files = find_cycle_data_files(cycle_dir, peis_pattern)
        
        if not peis_files:
            print(f"    ⚠️  PEIS file not found for technique {peis_tech:02d}")
            continue
        
        peis_file = peis_files[0]
        
        r_ohmic = extract_r_ohmic_from_peis(peis_file)
        if r_ohmic is None:
            print(f"    ✗ Failed to extract R_ohmic from {peis_file.name}")
            continue
        
        df = read_mpr_file(cp_file)
        if df is None:
            continue
        
        try:
            df = apply_ir_correction(df, r_ohmic)
        except ValueError as e:
            print(f"    ✗ Failed to apply iR correction: {e}")
            continue
        
        if len(df) < CP_OVERPOTENTIAL_LAST_N_POINTS:
            print(f"    ⚠️  Insufficient data points ({len(df)} < {CP_OVERPOTENTIAL_LAST_N_POINTS})")
            continue
        
        last_points = df.iloc[-CP_OVERPOTENTIAL_LAST_N_POINTS:]
        
        # ewe_raw（iR補正前）の取得
        voltage_col_name = next((col for col in df.columns if 'Ewe' in col and 'iR' not in col), None)
        ewe_raw_mean = None
        if voltage_col_name:
            ewe_raw_mean = last_points[voltage_col_name].mean()
            print(f"    [DEBUG] Ewe (raw) = {ewe_raw_mean:.4f} V")
        
        ewe_ir_mean = last_points['Ewe_iR_corrected'].mean()
        overpotential_V = last_points['E_vs_RHE'].mean()
        
        print(f"    R_ohmic = {r_ohmic:.6f} Ω")
        print(f"    [DEBUG] Ewe (iR-corrected) = {ewe_ir_mean:.4f} V")
        print(f"    [DEBUG] E vs. RHE = {overpotential_V:.4f} V")
        print(f"    Overpotential = {overpotential_V:.4f} V vs. RHE")
        
        current_density_mA_cm2 = current_mA / ELECTRODE_AREA_CM2
        
        # 詳細情報を保存（-600 (back), -10 (back)として）
        cp_details[f'{current_mA} (back)'] = {
            'current_density_mA_cm2': current_density_mA_cm2,
            'r_ohmic_Ohm': r_ohmic,
            'ewe_raw_V': ewe_raw_mean,
            'ewe_iR_corrected_V': ewe_ir_mean,
            'overpotential_vs_RHE_V': overpotential_V
        }
        
        cp_data_list_back.append((current_density_mA_cm2, overpotential_V, df, 'back'))
    
    if not cp_data_list:
        print(f"  ✗ Failed to process any CP files")
        return None, {}, False
    
    # -600 mA（3番目）の過電圧をNIMO用に使用（前半のみ）
    if len(cp_data_list) >= 3:
        overpotential_for_nimo = cp_data_list[2][1]  # -600 mA (前半)
        print(f"  ✓ Overpotential (from -600 mA CP) = {overpotential_for_nimo:.4f} V vs. RHE")
    elif len(cp_data_list) >= 2:
        # -600 mAがない場合は-800 mAを使用
        overpotential_for_nimo = cp_data_list[1][1]
        print(f"  ⚠️  -600 mA CP not available, using -800 mA instead")
        print(f"  ✓ Overpotential (from -800 mA CP) = {overpotential_for_nimo:.4f} V vs. RHE")
    else:
        # -800 mAもない場合は-1000 mAを使用
        overpotential_for_nimo = cp_data_list[0][1]
        print(f"  ⚠️  -600 mA and -800 mA CP not available, using -1000 mA instead")
        print(f"  ✓ Overpotential (from -1000 mA CP) = {overpotential_for_nimo:.4f} V vs. RHE")
    
    # Tafel plotを作成（backも含む）
    plots_dir = cycle_dir / 'plots'
    plots_dir.mkdir(exist_ok=True)
    plot_tafel(cp_data_list, cp_data_list_back, plots_dir, run_id)
    
    return overpotential_for_nimo, cp_details, True


def plot_tafel(cp_data_list, cp_data_list_back, plots_dir: Path, run_id: str):
    """
    Tafel plotを作成
    
    Parameters:
    -----------
    cp_data_list : list of tuples
        [(current_density_mA_cm2, overpotential_V, df), ...] - 前半7点
    cp_data_list_back : list of tuples
        [(current_density_mA_cm2, overpotential_V, df, 'back'), ...] - back scan data (-600 mA, -10 mA)
    """
    print(f"\n  Creating Tafel plot...")
    
    # データを抽出（前半7点）
    current_densities = []
    overpotentials = []
    
    for j_mA_cm2, eta_V, df in cp_data_list:
        # 負の電流密度を正の値に変換（陰極電流）
        current_densities.append(abs(j_mA_cm2))
        # 過電圧の絶対値を使用
        overpotentials.append(abs(eta_V))
    
    current_densities = np.array(current_densities)
    overpotentials = np.array(overpotentials)
    
    # Back scan data (-600 mA, -10 mA)のデータを抽出
    current_densities_back = []
    overpotentials_back = []
    
    for j_mA_cm2, eta_V, df, label in cp_data_list_back:
        current_densities_back.append(abs(j_mA_cm2))
        overpotentials_back.append(abs(eta_V))
    
    # フォント設定をArialに統一
    plt.rcParams['font.family'] = 'Arial'
    plt.rcParams['mathtext.fontset'] = 'custom'
    plt.rcParams['mathtext.it'] = 'Arial:italic:bold'  # 斜体も太字に
    plt.rcParams['mathtext.rm'] = 'Arial'
    plt.rcParams['mathtext.bf'] = 'Arial:bold'
    
    # プロット作成
    fig, ax = plt.subplots(figsize=(10, 8))
    
    # 前半7点をプロット
    ax.semilogx(current_densities, overpotentials, 'o-', 
                markersize=10, linewidth=2, color='#2E86AB',
                markerfacecolor='#A23B72', markeredgewidth=2, markeredgecolor='#2E86AB',
                label='CP data', zorder=3)
    
    # -600 mA (back) と -10 mA (back)をプロット（同じマーカー）
    if current_densities_back:
        ax.semilogx(current_densities_back, overpotentials_back, 's', 
                    markersize=10, color='#FF6B6B',
                    markerfacecolor='#FF6B6B', markeredgewidth=2, markeredgecolor='#8B0000',
                    label='Back scan data', zorder=2)
    
    # ラベルをArialで、変数は斜体に、全て太字
    ax.set_xlabel(r'Current density, |$\mathbf{\mathit{j}}$| / mA cm$\mathbf{^{-2}}$', 
                  fontsize=16, fontweight='bold')
    ax.set_ylabel(r'Overpotential, |$\mathbf{\eta}$| / V', 
                  fontsize=16, fontweight='bold')
    ax.set_title(f'Tafel Plot - {run_id}', fontsize=18, fontweight='bold', fontname='Arial')
    ax.tick_params(labelsize=14, width=1.5, length=6)
    ax.grid(True, alpha=0.3, linewidth=0.8, which='both')
    
    # 軸の太さを設定
    for spine in ax.spines.values():
        spine.set_linewidth(1.5)
    
    # 凡例を追加
    ax.legend(fontsize=12, frameon=True, fancybox=False, edgecolor='black', loc='upper left')
    
    output_path = plots_dir / f'Tafel_plot_{run_id}.png'
    fig.savefig(output_path, dpi=300, bbox_inches='tight')
    plt.close(fig)
    
    # フォント設定をリセット
    plt.rcParams.update(plt.rcParamsDefault)
    
    print(f"    ✓ Saved: {output_path.name}")


def save_cp_summary_csv(cp_details: Dict, cycle_dir: Path, run_id: str):
    """
    CP解析結果をCSVファイルとして保存する。
    Excelへのコピペで即座にTafelプロット等が作れる形式。
    
    出力列:
      label, I_mA, j_mA_cm2, log10_abs_j, Ewe_raw_V, R_ohmic_Ohm, 
      Ewe_iR_corrected_V, E_vs_RHE_V
    
    Parameters
    ----------
    cp_details : dict
        analyze_cp_data()から返されるCP詳細辞書
    cycle_dir : Path
        サイクルフォルダのパス
    run_id : str
        実験ID
    """
    import csv
    import math
    
    if not cp_details:
        print("  ⚠️  No CP details to save")
        return
    
    output_path = cycle_dir / f"cp_summary_{run_id}.csv"
    
    # CP条件のキーを取得
    cp_keys = list(cp_details.keys())
    
    # 前半（数値キー）と後半（backキー）を分離してソート
    forward_keys = sorted([k for k in cp_keys if isinstance(k, (int, float))], reverse=False)
    back_keys = [k for k in cp_keys if isinstance(k, str)]
    ordered_keys = forward_keys + back_keys
    
    rows = []
    for key in ordered_keys:
        d = cp_details[key]
        
        # ラベル作成
        if isinstance(key, str):
            label = key  # e.g. "-600 (back)"
        else:
            label = str(int(key))  # e.g. "-1000"
        
        i_mA = float(key.split()[0]) if isinstance(key, str) else float(key)
        j = d.get('current_density_mA_cm2', i_mA / ELECTRODE_AREA_CM2)
        log_j = math.log10(abs(j)) if j != 0 else None
        ewe_raw = d.get('ewe_raw_V', None)
        r_ohmic = d.get('r_ohmic_Ohm', None)
        ewe_ir = d.get('ewe_iR_corrected_V', None)
        eta = d.get('overpotential_vs_RHE_V', None)
        
        rows.append({
            'label': label,
            'I_mA': i_mA,
            'j_mA_cm2': j,
            'log10_abs_j': log_j,
            'Ewe_raw_V': ewe_raw,
            'R_ohmic_Ohm': r_ohmic,
            'Ewe_iR_corrected_V': ewe_ir,
            'E_vs_RHE_V': eta,
        })
    
    # CSV書き出し
    fieldnames = ['label', 'I_mA', 'j_mA_cm2', 'log10_abs_j',
                  'Ewe_raw_V', 'R_ohmic_Ohm', 'Ewe_iR_corrected_V', 'E_vs_RHE_V']
    
    try:
        with open(output_path, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                # None値を空文字列に変換、数値は適切な桁数でフォーマット
                formatted = {}
                for k, v in row.items():
                    if v is None:
                        formatted[k] = ''
                    elif k == 'label':
                        formatted[k] = v
                    elif k in ('I_mA', 'j_mA_cm2'):
                        formatted[k] = f'{v:.5g}'
                    elif k == 'log10_abs_j':
                        formatted[k] = f'{v:.5g}'
                    elif k == 'R_ohmic_Ohm':
                        formatted[k] = f'{v:.6f}'
                    else:
                        formatted[k] = f'{v:.5g}'
                writer.writerow(formatted)
        
        print(f"  ✓ Saved CP summary: {output_path.name}")
    except Exception as e:
        print(f"  ⚠️  Failed to save CP summary CSV: {e}")





def analyze_single_experiment(cycle_number, run_id, exp_output_dir_str="EXPOutput", 
                             experiment_params=None):
    """
    指定サイクルの実験データを解析し、結果を返すメイン関数
    
    Parameters:
    -----------
    cycle_number : int
        解析するサイクル番号
    run_id : str
        実験のID（例: "cycle1_prop0_idx0"）
    exp_output_dir_str : str
        実験結果の出力ディレクトリ（デフォルト: "EXPOutput"）
    experiment_params : dict, optional
        実験条件のパラメータ {'Cu_concentration': float, 'current_density': float, 'deposition_time': float}
    """
    print(f"\n{'='*70}")
    print(f"  Analyzing Cycle {cycle_number} ({run_id})")
    print(f"{'='*70}")

    exp_output_dir = Path(exp_output_dir_str).resolve()
    
    # 実験IDから測定データの保存先を直接指定
    cycle_dir = exp_output_dir / run_id
    if not cycle_dir.is_dir():
        print(f"  Error: Experiment directory not found: {cycle_dir}")
        return {"Cdl_mF": None, "Overpotential_V": None, "success": False}

    print(f"  Output directory: {cycle_dir}")

    # === Step 1 & 2: 活性評価前のCV解析（オプション） ===
    cdl_before = None
    cdl_before_stats = {}
    cv_before_success = False
    cv_before_r_ohmic = None
    
    cv_before_peis_files = find_cycle_data_files(cycle_dir, "cv_before_activation_*_02_PEIS_*.mpr")
    
    if cv_before_peis_files:
        print(f"\n  Step 1: Extracting R_ohmic for CV (before activation) from PEIS (Technique 02)...")
        cv_before_peis_file = cv_before_peis_files[0]
        cv_before_r_ohmic = extract_r_ohmic_from_peis(cv_before_peis_file)
        
        if cv_before_r_ohmic is not None:
            cdl_before, cdl_before_stats, cv_before_success = analyze_cv_data(
                cycle_dir, cv_before_r_ohmic, run_id, 
                cv_prefix="cv_before_activation",
                potential_window_center=CV_POTENTIAL_WINDOW_CENTER_BEFORE)
        else:
            print(f"  ⚠️  Failed to extract R_ohmic from {cv_before_peis_file.name}")
    else:
        print(f"\n  Step 1: CV (before activation) not found - skipping")
    
    # === Step 3: 活性評価後のCV解析 (オプション) ===
    cdl_after = None
    cdl_after_stats = {}
    cv_after_success = False
    
    cv_after_peis_files = find_cycle_data_files(cycle_dir, "cv_after_activation_*_02_PEIS_*.mpr")
    
    if cv_after_peis_files:
        print(f"\n  Step 3: Extracting R_ohmic for CV (after activation) from PEIS (Technique 02)...")
        cv_after_peis_file = cv_after_peis_files[0]
        cv_after_r_ohmic = extract_r_ohmic_from_peis(cv_after_peis_file)
        
        if cv_after_r_ohmic is not None:
            cdl_after, cdl_after_stats, cv_after_success = analyze_cv_data(
                cycle_dir, cv_after_r_ohmic, run_id,
                cv_prefix="cv_after_activation",
                potential_window_center=CV_POTENTIAL_WINDOW_CENTER_AFTER)
    else:
        print(f"\n  Step 3: CV (after activation) not found - skipping")
    
    # === Step 4: CP解析 ===
    overpotential, cp_details, cp_success = analyze_cp_data(cycle_dir, run_id)
    
    # === Step 4.5: CP summary CSVの出力 ===
    if cp_details:
        save_cp_summary_csv(cp_details, cycle_dir, run_id)
    
    # === どちらのCdlをNIMOに返すか決定 ===
    if USE_CV_BEFORE_ACTIVATION:
        if cdl_before is not None:
            cdl_for_nimo = cdl_before
            cdl_stats_for_nimo = cdl_before_stats
            cv_success_for_nimo = cv_before_success
            cv_source = "BEFORE activation"
        elif cdl_after is not None:
            print("  ⚠️  CV before activation not available, using CV after activation")
            cdl_for_nimo = cdl_after
            cdl_stats_for_nimo = cdl_after_stats
            cv_success_for_nimo = cv_after_success
            cv_source = "AFTER activation (fallback)"
        else:
            print("  ⚠️  No CV data available")
            cdl_for_nimo = None
            cdl_stats_for_nimo = {}
            cv_success_for_nimo = False
            cv_source = "N/A"
    else:
        if cdl_after is not None:
            cdl_for_nimo = cdl_after
            cdl_stats_for_nimo = cdl_after_stats
            cv_success_for_nimo = cv_after_success
            cv_source = "AFTER activation"
        elif cdl_before is not None:
            print("  ⚠️  CV after activation not available, using CV before activation")
            cdl_for_nimo = cdl_before
            cdl_stats_for_nimo = cdl_before_stats
            cv_success_for_nimo = cv_before_success
            cv_source = "BEFORE activation (fallback)"
        else:
            print("  ⚠️  No CV data available")
            cdl_for_nimo = None
            cdl_stats_for_nimo = {}
            cv_success_for_nimo = False
            cv_source = "N/A"
    
    # === 結果まとめ ===
    # 過電圧またはCdlのどちらか一方でも取得できていれば成功とみなす
    success = cv_success_for_nimo or cp_success
    
    # === 実験条件をファイルに保存 ===
    if experiment_params:
        # CSVファイルとして保存
        conditions_csv = cycle_dir / 'experimental_conditions.csv'
        try:
            with open(conditions_csv, 'w', encoding='utf-8') as f:
                f.write("Parameter,Value,Unit\n")
                f.write(f"Cu_concentration,{experiment_params.get('Cu_concentration', 'N/A'):.2f},M\n")
                f.write(f"Current_density,{experiment_params.get('current_density', 'N/A'):.1f},mA/cm²\n")
                f.write(f"Deposition_time,{experiment_params.get('deposition_time', 'N/A'):.1f},s\n")
                f.write(f"Deposition_time,{experiment_params.get('deposition_time', 0)/60:.1f},min\n")
            print(f"  ✓ Saved experimental conditions to {conditions_csv.name}")
        except Exception as e:
            print(f"  ⚠️  Failed to save experimental conditions: {e}")
        
        # テキストファイルとしても保存（読みやすさのため）
        conditions_txt = cycle_dir / 'experimental_conditions.txt'
        try:
            with open(conditions_txt, 'w', encoding='utf-8') as f:
                f.write("="*50 + "\n")
                f.write(f"  Experimental Conditions - Cycle {cycle_number}\n")
                f.write("="*50 + "\n\n")
                f.write(f"Run ID: {run_id}\n\n")
                f.write(f"Cu concentration:  {experiment_params.get('Cu_concentration', 'N/A'):.2f} M\n")
                f.write(f"Current density:   {experiment_params.get('current_density', 'N/A'):.1f} mA/cm²\n")
                f.write(f"Deposition time:   {experiment_params.get('deposition_time', 'N/A'):.1f} s")
                f.write(f" ({experiment_params.get('deposition_time', 0)/60:.1f} min)\n")
                f.write("\n" + "="*50 + "\n")
            print(f"  ✓ Saved experimental conditions to {conditions_txt.name}")
        except Exception as e:
            print(f"  ⚠️  Failed to save experimental conditions txt: {e}")
    
    # === 詳細な結果出力 ===
    print(f"\n{'='*70}")
    print(f"  DETAILED ANALYSIS RESULTS - Cycle {cycle_number}")
    print(f"{'='*70}\n")
    
    # 1. 実験条件（CSV形式）
    if experiment_params:
        print(f"  [Experimental Conditions]")
        print(f"Parameter,Value,Unit")
        print(f"Cu_concentration,{experiment_params.get('Cu_concentration', 'N/A'):.2f},M")
        print(f"Current_density,{experiment_params.get('current_density', 'N/A'):.1f},mA/cm²")
        print(f"Deposition_time,{experiment_params.get('deposition_time', 'N/A'):.1f},s")
        print(f"Deposition_time,{experiment_params.get('deposition_time', 0)/60:.1f},min")
        print()
    
    # 2. Cdl測定結果（Before）- CSV形式
    print(f"  [Cdl Measurement - BEFORE Activation]")
    if cdl_before and cdl_before_stats:
        print(f"Parameter,Value")
        print(f"R_ohmic(Ω),{cv_before_r_ohmic:.6f}")
        print(f"Cdl(mF/cm²),{cdl_before:.2f}")
        print(f"Slope,{cdl_before_stats.get('slope', 0):.6f}")
        print(f"Intercept,{cdl_before_stats.get('intercept', 0):.6f}")
        print(f"Regression_equation,{cdl_before_stats.get('equation', 'N/A')}")
        print(f"R²,{cdl_before_stats.get('r_squared', 0):.4f}")
        print(f"N_points,{cdl_before_stats.get('n_points', 0)}")
    else:
        print(f"Cdl value,N/A")
    print()
    
    # 3. Cdl測定結果（After）- CSV形式
    if cdl_after:
        print(f"  [Cdl Measurement - AFTER Activation]")
        if cdl_after_stats:
            print(f"Parameter,Value")
            print(f"R_ohmic(Ω),{cv_after_r_ohmic:.6f}")
            print(f"Cdl(mF/cm²),{cdl_after:.2f}")
            print(f"Slope,{cdl_after_stats.get('slope', 0):.6f}")
            print(f"Intercept,{cdl_after_stats.get('intercept', 0):.6f}")
            print(f"Regression_equation,{cdl_after_stats.get('equation', 'N/A')}")
            print(f"R²,{cdl_after_stats.get('r_squared', 0):.4f}")
            print(f"N_points,{cdl_after_stats.get('n_points', 0)}")
        else:
            print(f"Cdl value,{cdl_after:.2f}")
        print()
    
    # 4. CP測定結果（各電流値での詳細）- CSV形式
    print(f"  [CP Measurements - Activation Test]")
    if cp_details:
        # ヘッダー（カンマ区切り）
        print(f"Current(mA),j(mA/cm²),R_ohmic(Ω),E_iR(V),η_vs_RHE(V)")
        # データ（-1000から-10の順、カンマ区切り）
        # 数値キーのみをソート（'-600 (back)'は除外）
        numeric_keys = [k for k in cp_details.keys() if isinstance(k, (int, float))]
        for current_mA in sorted(numeric_keys, reverse=False):
            details = cp_details[current_mA]
            j = details['current_density_mA_cm2']
            r = details['r_ohmic_Ohm']
            e_ir = details['ewe_iR_corrected_V']
            eta = details['overpotential_vs_RHE_V']
            print(f"{current_mA:.0f},{j:.1f},{r:.6f},{e_ir:.4f},{eta:.4f}")
        
        # -600 (back)がある場合は追加
        if '-600 (back)' in cp_details:
            details_back = cp_details['-600 (back)']
            j_back = details_back['current_density_mA_cm2']
            r_back = details_back['r_ohmic_Ohm']
            e_ir_back = details_back['ewe_iR_corrected_V']
            eta_back = details_back['overpotential_vs_RHE_V']
            print(f"-600 (back),{j_back:.1f},{r_back:.6f},{e_ir_back:.4f},{eta_back:.4f}")
        
        # -10 (back)がある場合は追加
        if '-10 (back)' in cp_details:
            details_back = cp_details['-10 (back)']
            j_back = details_back['current_density_mA_cm2']
            r_back = details_back['r_ohmic_Ohm']
            e_ir_back = details_back['ewe_iR_corrected_V']
            eta_back = details_back['overpotential_vs_RHE_V']
            print(f"-10 (back),{j_back:.1f},{r_back:.6f},{e_ir_back:.4f},{eta_back:.4f}")
    else:
        print(f"No CP data available")
    print()
    
    # 5. NIMO用サマリー
    print(f"  [Summary for NIMO]")
    if experiment_params:
        print(f"    Cu_concentration:         {experiment_params.get('Cu_concentration', 'N/A'):.2f} M")
        print(f"    Current_density:          {experiment_params.get('current_density', 'N/A'):.1f} mA/cm²")
        print(f"    Deposition_time:          {experiment_params.get('deposition_time', 'N/A'):.1f} s ({experiment_params.get('deposition_time', 0)/60:.1f} min)")
    print(f"    Cdl (from {cv_source}):   {cdl_for_nimo:.2f} mF/cm²" if cdl_for_nimo else "    Cdl:                      N/A")
    if cdl_stats_for_nimo:
        print(f"    Cdl R² quality:           {cdl_stats_for_nimo.get('r_squared', 0):.4f}")
    print(f"    Overpotential @ -800mA:   {overpotential:.4f} V vs. RHE" if overpotential else "    Overpotential:            N/A")
    print(f"    Analysis status:          {'SUCCESS ✓' if success else 'FAILED ✗'}")
    if success and not (cv_success_for_nimo and cp_success):
        print(f"    (Partial: CP={'✓' if cp_success else '✗'}, CV={'✓' if cv_success_for_nimo else '✗'})")
    print(f"\n{'='*70}\n")
    
    return {
        'Cdl_mF': cdl_for_nimo,
        'Cdl_before_mF': cdl_before,
        'Cdl_after_mF': cdl_after,
        'Overpotential_V': overpotential,
        'cv_source': cv_source,
        'cdl_stats': cdl_stats_for_nimo,
        'cdl_before_stats': cdl_before_stats,
        'cdl_after_stats': cdl_after_stats,
        'cp_details': cp_details,
        'experiment_params': experiment_params,
        'success': success,
        'cp_success': cp_success,
        'cv_success': cv_success_for_nimo
    }


if __name__ == "__main__":
    exp_output_dir = Path("EXPOutput")
    cycle_number = 1
    run_id = "cycle1_prop0_idx0"
    
    results = analyze_single_experiment(cycle_number, run_id, exp_output_dir_str="EXPOutput")
    print(f"\nFinal results: {results}")