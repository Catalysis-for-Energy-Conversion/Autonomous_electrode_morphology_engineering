# main_nimo_script.py

import nimsos
import pandas as pd
from pathlib import Path
import os
from time import sleep
import sys
import numpy as np
import matplotlib.pyplot as plt
from datetime import datetime

# --- 1. インポート ---
try:
    from nimo_config import (
        params_space, objectives, num_objectives,
        initial_method, main_method, proposals_num,
        cycles_num, start_cycle
    )
    from experiment_execution import run_single_physical_experiment
    from analysis_execution import analyze_single_experiment
    from cobotta_move_v2 import CobottaController
    from operation2 import PumpOperation, load_pump_from_yaml
    from conduct_dep import EcLabOleCom
    from washing_control import MTP1200Controller
    from digitalout_contec import ContecDigitalOut 
except ImportError as e:
    print(f"必要な設定ファイルまたはモジュールが見つかりません: {e}")
    exit()

# --- 2. ファイルパス ---
candidates_file = Path("./candidates.csv")
proposals_file = Path("./proposals.csv")
output_folder = Path("./EXPOutput")
exploration_history_file = Path("./exploration_history.csv")  # 追加: 探索履歴ファイル

# --- 3. フォルダ作成 ---
output_folder.mkdir(exist_ok=True)

# --- 4. candidates.csv の確認 ---
if not candidates_file.exists():
    print(f"エラー: '{candidates_file}' が見つかりません。")
    print("正しいヘッダー行(パラメータ+目的変数)と、")
    print("最低1行のデータ行(目的変数は空欄可)を持つCSVファイルを用意してください。")
    exit()
else:
    try:
        df_check_data = pd.read_csv(candidates_file, encoding='latin1')
        expected_headers = list(params_space.keys()) + objectives
        # 最初の列が必須ヘッダーと一致していればOK（追加列は許容）
        actual_main_headers = list(df_check_data.columns[:len(expected_headers)])
        if actual_main_headers != expected_headers:
             print(f"エラー: '{candidates_file}' のヘッダーが正しくありません。")
             print(f"  期待されるヘッダー（最初の列）: {expected_headers}")
             print(f"  実際のヘッダー（最初の列）: {actual_main_headers}")
             exit()
        if len(df_check_data) < 1:
            print(f"エラー: '{candidates_file}' にはヘッダー行の下に最低1行のデータが必要です。")
            exit()
        print(f"'{candidates_file}' を使用します。")
        # 追加列がある場合は通知
        if len(df_check_data.columns) > len(expected_headers):
            extra_cols = list(df_check_data.columns[len(expected_headers):])
            print(f"  追加情報列: {extra_cols}")
    except Exception as e:
        print(f"'{candidates_file}' の読み込みまたは形式チェック中にエラー: {e}")
        exit()

# --- 5. start_cycle設定の検証 ---
if start_cycle < 1 or start_cycle > cycles_num:
    print(f"エラー: start_cycle ({start_cycle}) は 1 から {cycles_num} の範囲である必要があります。")
    exit()

if start_cycle > 1:
    print(f"\n⚠️  注意: サイクル {start_cycle} から実験を開始します。")
    print(f"  実行されるサイクル: {start_cycle} から {cycles_num}")
    print(f"  総実験回数: {cycles_num - start_cycle + 1} 回")
else:
    print(f"\n実験を開始します。")
    print(f"  総サイクル数: {cycles_num}")

# --- 6. 装置インスタンス作成 ---
print("装置インスタンスを作成中...")
cobotta = CobottaController()
pump = load_pump_from_yaml(Path("./settings2.yml"))
eclab = EcLabOleCom(device_number=0, channel_number=0)

# MTP1200洗浄ポンプコントローラー（Contec経由）
mtp1200 = MTP1200Controller(
    device_name="AIO000",      # Contecデバイス名
    channel_number=0,          # アナログ出力チャンネル番号
    pumping_voltage=5.0        # ポンプ駆動電圧 [V]
)

# ContecDigitalOut（電解液・洗浄液ポンプ制御用）
contec = ContecDigitalOut(
    device_name="AIO000",      # Contecデバイス名
    io_port=2                  # 入出力方向設定 (2: DIO008-015: OUT, DIO000-007: IN)
)

print("装置インスタンス作成完了。")

# --- 6. NIMSOS用のcandidates.csvクリーンアップ関数 ---
def prepare_candidates_for_nimsos(candidates_file, params_space, objectives):
    """
    candidates.csvから必須列のみを抽出し、NIMSOS用の一時ファイルを作成
    
    Parameters:
    -----------
    candidates_file : Path
        元のcandidates.csvファイル
    params_space : dict
        パラメータ空間の定義
    objectives : list
        目的変数のリスト
    
    Returns:
    --------
    temp_file : Path
        NIMSOS用の一時ファイルパス
    """
    # 必須列
    required_cols = list(params_space.keys()) + objectives
    
    # 元のファイルを読み込み
    df = pd.read_csv(candidates_file, encoding='latin1')
    
    # 必須列のみを抽出
    df_clean = df[required_cols].copy()
    
    # 一時ファイルに保存
    temp_file = candidates_file.parent / "candidates_for_nimsos.csv"
    df_clean.to_csv(temp_file, index=False)
    
    print(f"  NIMSOS用に必須列のみ抽出: {temp_file.name}")
    
    return temp_file

# --- 6.5. 探索履歴への追記関数 ---
def append_to_exploration_history(history_file, experiment_data, cycle_number, method):
    """
    実験結果を探索履歴ファイルに追記
    
    Parameters:
    -----------
    history_file : Path
        探索履歴CSVファイル
    experiment_data : dict
        実験データ {Cu_concentration, current_density, deposition_time, 
                     Overpotential_V, Cdl_mF, Tafel_slope_mV, Date, Cycle_Folder, File_Path}
    cycle_number : int
        サイクル番号（使用されない - 通し番号を自動計算）
    method : str
        探索方法 ('RE' or 'BLOX')
    """
    # 履歴ファイルが存在しない場合、ヘッダーを作成
    if not history_file.exists():
        header = ['Cycle', 'Method', 'Cu_concentration', 'current_density', 'deposition_time',
                  'Overpotential_V', 'Cdl_mF', 'Tafel_slope_mV', 'Date', 'Cycle_Folder', 'File_Path', 'Timestamp']
        df_header = pd.DataFrame(columns=header)
        df_header.to_csv(history_file, index=False)
        print(f"  探索履歴ファイルを作成: {history_file.name}")
        next_cycle = 1
    else:
        # 既存の履歴ファイルから最大Cycle番号を取得
        try:
            df_existing = pd.read_csv(history_file)
            if len(df_existing) > 0 and 'Cycle' in df_existing.columns:
                next_cycle = df_existing['Cycle'].max() + 1
            else:
                next_cycle = 1
        except Exception as e:
            print(f"  警告: 履歴ファイルの読み込みエラー: {e}")
            next_cycle = 1
    
    # 新しい行を作成（通し番号を使用）
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    new_row = {
        'Cycle': next_cycle,  # 通し番号を使用
        'Method': method,
        'Cu_concentration': experiment_data.get('Cu_concentration', ''),
        'current_density': experiment_data.get('current_density', ''),
        'deposition_time': experiment_data.get('deposition_time', ''),
        'Overpotential_V': experiment_data.get('Overpotential_V', ''),
        'Cdl_mF': experiment_data.get('Cdl_mF', ''),
        'Tafel_slope_mV': experiment_data.get('Tafel_slope_mV', ''),
        'Date': experiment_data.get('Date', ''),
        'Cycle_Folder': experiment_data.get('Cycle_Folder', ''),
        'File_Path': experiment_data.get('File_Path', ''),
        'Timestamp': timestamp
    }
    
    # 既存の履歴ファイルに追記
    df_new = pd.DataFrame([new_row])
    df_new.to_csv(history_file, mode='a', header=False, index=False)

# --- 7. Cdl-η関係プロット生成関数 ---
def plot_cdl_eta_relationship(candidates_file, output_folder, cycle_number):
    """
    candidates.csvから完了した実験のCdlとηの関係をプロット
    
    2種類のプロットを生成:
    1. Cdl vs η (線形スケール)
    2. log(Cdl) vs η (片対数スケール)
    
    Parameters:
    -----------
    candidates_file : Path
        candidates.csvファイル
    output_folder : Path
        プロット保存先フォルダ
    cycle_number : int
        現在のサイクル番号
    """
    try:
        # candidates.csvを読み込み
        df = pd.read_csv(candidates_file, encoding='latin1')
        
        # 完了した実験（Cdl、ηが両方埋まっている）を抽出
        completed = df.dropna(subset=['Cdl_mF', 'Overpotential_V'])
        
        if len(completed) == 0:
            print("  ⚠️  完了した実験データがないため、Cdl-ηプロットをスキップします。")
            return
        
        # データを取得
        cdl_values = completed['Cdl_mF'].values
        eta_values = completed['Overpotential_V'].values
        
        print(f"\n  Cdl-η関係プロットを生成中... (完了実験数: {len(completed)})")
        
        # フォント設定（Tafel plotと同じ）
        plt.rcParams['font.family'] = 'Arial'
        plt.rcParams['mathtext.fontset'] = 'custom'
        plt.rcParams['mathtext.it'] = 'Arial:italic:bold'
        plt.rcParams['mathtext.rm'] = 'Arial'
        plt.rcParams['mathtext.bf'] = 'Arial:bold'
        
        # === プロット1: Cdl vs η (線形スケール) ===
        fig1, ax1 = plt.subplots(figsize=(10, 8))
        
        ax1.plot(cdl_values, eta_values, 'o', 
                markersize=10, color='#2E86AB',
                markerfacecolor='#A23B72', markeredgewidth=2, markeredgecolor='#2E86AB',
                label='Experimental data', zorder=3)
        
        # ラベル（Tafel plotと同じスタイル）
        ax1.set_xlabel(r'Double layer capacitance, $\mathbf{\mathit{C}_{dl}}$ / mF', 
                      fontsize=16, fontweight='bold')
        ax1.set_ylabel(r'Overpotential, $\mathbf{\eta}$ / V', 
                      fontsize=16, fontweight='bold')
        ax1.set_title(f'Cdl-η Relationship (Cycle {cycle_number})', 
                     fontsize=18, fontweight='bold', fontname='Arial')
        ax1.tick_params(labelsize=14, width=1.5, length=6)
        ax1.grid(True, alpha=0.3, linewidth=0.8)
        
        # 軸の太さを設定
        for spine in ax1.spines.values():
            spine.set_linewidth(1.5)
        
        # 凡例
        ax1.legend(fontsize=12, frameon=True, fancybox=False, edgecolor='black', loc='best')
        
        # 保存
        output_path1 = output_folder / f'Cdl_eta_linear_cycle{cycle_number}.png'
        fig1.savefig(output_path1, dpi=300, bbox_inches='tight')
        plt.close(fig1)
        print(f"    ✓ 線形プロット保存: {output_path1.name}")
        
        # === プロット2: log(Cdl) vs η (片対数スケール) ===
        fig2, ax2 = plt.subplots(figsize=(10, 8))
        
        ax2.semilogx(cdl_values, eta_values, 'o', 
                    markersize=10, color='#2E86AB',
                    markerfacecolor='#A23B72', markeredgewidth=2, markeredgecolor='#2E86AB',
                    label='Experimental data', zorder=3)
        
        # ラベル（Tafel plotと同じスタイル）
        ax2.set_xlabel(r'Double layer capacitance, $\mathbf{\mathit{C}_{dl}}$ / mF', 
                      fontsize=16, fontweight='bold')
        ax2.set_ylabel(r'Overpotential, $\mathbf{\eta}$ / V', 
                      fontsize=16, fontweight='bold')
        ax2.set_title(f'Cdl-η Relationship (log scale, Cycle {cycle_number})', 
                     fontsize=18, fontweight='bold', fontname='Arial')
        ax2.tick_params(labelsize=14, width=1.5, length=6)
        ax2.grid(True, alpha=0.3, linewidth=0.8, which='both')
        
        # 軸の太さを設定
        for spine in ax2.spines.values():
            spine.set_linewidth(1.5)
        
        # 凡例
        ax2.legend(fontsize=12, frameon=True, fancybox=False, edgecolor='black', loc='best')
        
        # 保存
        output_path2 = output_folder / f'Cdl_eta_log_cycle{cycle_number}.png'
        fig2.savefig(output_path2, dpi=300, bbox_inches='tight')
        plt.close(fig2)
        print(f"    ✓ 片対数プロット保存: {output_path2.name}")
        
        # フォント設定をリセット
        plt.rcParams.update(plt.rcParamsDefault)
        
    except Exception as e:
        print(f"  ⚠️  Cdl-ηプロット生成中にエラー: {e}")
        import traceback
        traceback.print_exc()


# NIMSOS用の一時ファイルを作成
candidates_file_for_nimsos = prepare_candidates_for_nimsos(candidates_file, params_space, objectives)

# --- 7. 履歴オブジェクトの初期化 ---
try:
    res_history = nimsos.history(input_file=str(candidates_file_for_nimsos),
                                 num_objectives=num_objectives)
    print("初期履歴オブジェクトを作成しました (ループ内で更新されます)。")
except Exception as e:
    print(f"初期履歴オブジェクトの作成に失敗: {e}")
    exit()

# --- 8. メイン実験ループ ---
try:
    print("\n装置に接続中...")
    cobotta.connect()
    pump.initialize()
    eclab.connect_device()
    mtp1200.initialize()  # MTP1200コントローラー初期化
    contec.initialize()   # ContecDigitalOut初期化
    print("装置接続完了。")

    # start_cycleから開始（K = start_cycle - 1 から cycles_num - 1 まで）
    for K in range(start_cycle - 1, cycles_num):
        current_cycle_display = K + 1
        print(f"\n===== Start Cycle {current_cycle_display}/{cycles_num} =====")

        # --- 7a. NIMOによる提案 ---
        try:
            current_candidates_df_check = pd.read_csv(candidates_file, encoding='latin1')
            
            # 実験結果がある行の数をカウント
            completed_experiments = current_candidates_df_check[objectives].notna().all(axis=1).sum()
            
        except Exception as e:
             print(f"'{candidates_file}' の読み込みエラー: {e}")
             break

        # NIMSOの推奨: 最初の数回はランダム探索（RE）、その後ベイズ最適化（BLOX）
        # ランダム探索を行う実験数の閾値（nimo_config.pyで設定可能）
        try:
            from nimo_config import random_exploration_threshold
        except ImportError:
            random_exploration_threshold = 5  # デフォルト: 5回の実験まではランダム探索
        
        # メソッドの選択ロジック
        if completed_experiments < random_exploration_threshold:
            method = initial_method  # ランダム探索（RE）
            current_method = method  # 履歴記録用に保存
            print(f"  初期探索フェーズ: {completed_experiments}/{random_exploration_threshold} 完了")
        else:
            method = main_method  # ベイズ最適化（BLOX）
            current_method = method  # 履歴記録用に保存
            print(f"  最適化フェーズ: {completed_experiments} 個の実験結果から学習")

        print(f"NIMSOS selection を実行中 (Method: {method})...")
        try:
            # NIMSOS用に必須列のみを抽出
            candidates_file_for_nimsos = prepare_candidates_for_nimsos(candidates_file, params_space, objectives)
            
            nimsos.selection(method=method,
                             input_file=str(candidates_file_for_nimsos),
                             output_file=str(proposals_file),
                             num_objectives=num_objectives,
                             num_proposals=proposals_num)
            print(f"提案ファイルを '{proposals_file}' に生成しました。")
        except Exception as e:
            print(f"NIMSOS selection でエラーが発生しました: {e}")
            break

        # --- 7b. 物理実験の実行 ---
        try:
            proposals_df = pd.read_csv(proposals_file)
        except Exception as e:
            print(f"提案ファイル '{proposals_file}' の読み込みに失敗しました: {e}")
            break

        successful_runs_info = []
        failed_runs_info = []
        run_id_map = {}
        experiment_failed = False  # 実験失敗フラグ

        current_candidates_df_before_run = pd.read_csv(candidates_file, encoding='latin1')

        for prop_index, proposal_row in proposals_df.iterrows():
            param_keys = list(params_space.keys())
            
            match_condition = (np.isclose(current_candidates_df_before_run[param_keys].astype(float),
                                          proposal_row[param_keys].astype(float)).all(axis=1)) & \
                              (current_candidates_df_before_run[objectives].isna().all(axis=1))

            matching_rows = current_candidates_df_before_run[match_condition]

            if not matching_rows.empty:
                 experiment_index = matching_rows.index[0]
                 run_id = f"cycle{current_cycle_display}_prop{prop_index}_idx{experiment_index}"
                 run_id_map[experiment_index] = run_id
                 experiment_params = proposal_row.to_dict()

                 print(f"\nRunning physical experiment for {run_id}...")
                 success = run_single_physical_experiment(
                     cobotta=cobotta, pump=pump, eclab=eclab,
                     mtp1200=mtp1200, contec=contec,  # ContecDigitalOutを追加
                     experiment_params=experiment_params,
                     run_id=run_id,
                     cycle_number=current_cycle_display,
                     results_dir=output_folder
                 )

                 if success:
                     successful_runs_info.append({'params': experiment_params, 'index': experiment_index, 'run_id': run_id})
                 else:
                     failed_runs_info.append({'params': experiment_params, 'index': experiment_index, 'run_id': run_id})
                     print(f"\n{'='*70}")
                     print(f"  ✗ 実験が失敗しました: {run_id}")
                     print(f"  安全のため、次のサイクル以降の実験を中止します。")
                     print(f"  これまでの実験結果は保存されています。")
                     print(f"{'='*70}\n")
                     # 実験失敗フラグを立てる
                     experiment_failed = True
                     break  # proposalループを抜ける
            else:
                 print(f"警告: proposals.csv の提案に対応する行が candidates.csv に見つかりません。提案: {proposal_row.to_dict()}")

            sleep(5)
        
        # 実験失敗フラグチェック
        if experiment_failed:
            print("\n実験が失敗したため、次のサイクルをスキップします。")
            break  # メインサイクルループを抜ける

        # --- 7c. 解析と candidates.csv への記録 ---
        print("\n実験結果を解析し、候補ファイルを更新中...")
        try:
            current_candidates_df_update = pd.read_csv(candidates_file, encoding='latin1',
                                           dtype={'Date': str, 'Cycle_Folder': str, 'File_Path': str})
            
                    # 追加列がない場合は作成
            if 'Date' not in current_candidates_df_update.columns:
                current_candidates_df_update['Date'] = ''
            if 'Cycle_Folder' not in current_candidates_df_update.columns:
                current_candidates_df_update['Cycle_Folder'] = ''
            if 'File_Path' not in current_candidates_df_update.columns:
                current_candidates_df_update['File_Path'] = ''
            
            updated_rows_count = 0

            for run_info in successful_runs_info:
                idx_to_update = run_info['index']
                run_id = run_id_map.get(idx_to_update)
                if run_id is None: continue
                
                # 実験パラメータを取得
                experiment_params = run_info.get('params', {})

                print(f"  解析中: {run_id}")
                
                # 実験パラメータを含めて解析関数を呼び出し
                analysis_results = analyze_single_experiment(
                    cycle_number=current_cycle_display,
                    run_id=run_id,
                    exp_output_dir_str=str(output_folder),
                    experiment_params=experiment_params 
                )

                if analysis_results and analysis_results.get('success', False):
                    # 目的変数に結果を記録
                    if 'Overpotential_V' in objectives and analysis_results.get('Overpotential_V') is not None:
                        current_candidates_df_update.loc[idx_to_update, 'Overpotential_V'] = analysis_results['Overpotential_V']
                    if 'Cdl_mF' in objectives and analysis_results.get('Cdl_mF') is not None:
                        current_candidates_df_update.loc[idx_to_update, 'Cdl_mF'] = analysis_results['Cdl_mF']
                    
                    # Cdl, Tafel slopeを記録（目的変数ではなくても参考情報として常に記録）
                    if analysis_results.get('Cdl_mF') is not None and 'Cdl_mF' not in objectives:
                        current_candidates_df_update.loc[idx_to_update, 'Cdl_mF'] = analysis_results['Cdl_mF']
                    if analysis_results.get('Tafel_slope_mV') is not None:
                        current_candidates_df_update.loc[idx_to_update, 'Tafel_slope_mV'] = analysis_results['Tafel_slope_mV']
                    
                    # ファイル参照情報を記録
                    if 'date_folder' in analysis_results:
                        current_candidates_df_update.loc[idx_to_update, 'Date'] = analysis_results['date_folder']
                    if 'cycle_folder' in analysis_results:
                        current_candidates_df_update.loc[idx_to_update, 'Cycle_Folder'] = analysis_results['cycle_folder']
                    if 'file_path' in analysis_results:
                        current_candidates_df_update.loc[idx_to_update, 'File_Path'] = analysis_results['file_path']
                    
                    updated_rows_count += 1
                    tafel_str = f", Tafel={analysis_results.get('Tafel_slope_mV'):.2f} mV/dec" if analysis_results.get('Tafel_slope_mV') else ""
                    cdl_str = f"{analysis_results['Cdl_mF']:.2f} mF" if analysis_results.get('Cdl_mF') is not None else "N/A"
                    eta_str = f"{analysis_results['Overpotential_V']:.4f} V" if analysis_results.get('Overpotential_V') is not None else "N/A"
                    print(f"    結果を記録: Cdl={cdl_str}, η={eta_str}{tafel_str}")
                    print(f"    ファイル: {analysis_results.get('file_path', 'N/A')}")
                    
                    # --- 探索履歴に追記 ---
                    try:
                        # このサイクルで使用した探索方法を使用（current_methodはLine 345/348で設定）
                        exploration_method = current_method
                        
                        # 実験データを準備
                        history_data = {
                            'Cu_concentration': experiment_params.get('Cu_concentration', ''),
                            'current_density': experiment_params.get('current_density', ''),
                            'deposition_time': experiment_params.get('deposition_time', ''),
                            'Overpotential_V': analysis_results.get('Overpotential_V') or '',
                            'Cdl_mF': analysis_results.get('Cdl_mF') or '',
                            'Tafel_slope_mV': analysis_results.get('Tafel_slope_mV') or '',
                            'Date': analysis_results.get('date_folder', ''),
                            'Cycle_Folder': analysis_results.get('cycle_folder', ''),
                            'File_Path': analysis_results.get('file_path', '')
                        }
                        
                        # 履歴ファイルに追記
                        # append_to_exploration_historyは追記後のCycle番号を返さないので、
                        # 事前に次のCycle番号を計算して表示
                        try:
                            df_existing = pd.read_csv(exploration_history_file)
                            next_cycle_num = df_existing['Cycle'].max() + 1 if len(df_existing) > 0 else 1
                        except:
                            next_cycle_num = 1
                        
                        append_to_exploration_history(exploration_history_file, history_data, current_cycle_display, exploration_method)
                        print(f"    探索履歴に追記: Cycle {next_cycle_num}, Method={exploration_method}")
                    except Exception as hist_err:
                        print(f"    警告: 探索履歴への追記に失敗しました: {hist_err}")
                    
                else:
                    print(f"    解析失敗: {run_id}")

            current_candidates_df_update.to_csv(candidates_file, index=False)
            print(f"'{candidates_file}' を {updated_rows_count} 件の結果で更新しました。")
            
            # --- 7c-2. Cdl-η関係プロットの生成 ---
            print("\nCdl-η関係プロットを生成中...")
            
            # 最新の日付フォルダを取得（最後に解析した実験の日付フォルダ）
            date_folder = None
            if successful_runs_info:
                # 最後の実験の解析結果から日付フォルダを取得
                last_run_info = successful_runs_info[-1]
                idx = last_run_info['index']
                if pd.notna(current_candidates_df_update.loc[idx, 'Date']):
                    date_folder_name = current_candidates_df_update.loc[idx, 'Date']
                    date_folder = output_folder / date_folder_name
            
            # 日付フォルダが取得できない場合は、現在の日付を使用
            if date_folder is None or not date_folder.exists():
                date_folder_name = datetime.now().strftime("%Y-%m-%d")
                date_folder = output_folder / date_folder_name
                date_folder.mkdir(exist_ok=True)
                print(f"  日付フォルダを作成: {date_folder_name}")
            
            # プロットを日付フォルダ内に保存
            plot_cdl_eta_relationship(candidates_file, date_folder, current_cycle_display)

        except Exception as e:
            print(f"candidates.csv の更新中にエラーが発生しました: {e}")
            import traceback
            traceback.print_exc()
            print(f"  ⚠️  解析に失敗しましたが、次のサイクルを続行します。")
            # break を削除 - 解析失敗でも実験は続行

        # --- 7d. 履歴オブジェクトの更新 ---
        try:
            # NIMSOS用に必須列のみを抽出
            candidates_file_for_nimsos = prepare_candidates_for_nimsos(candidates_file, params_space, objectives)
            
            res_history = nimsos.history(input_file=str(candidates_file_for_nimsos),
                                         num_objectives=num_objectives,
                                         itt=K,
                                         history_file=res_history)
            print(f"サイクル {current_cycle_display} の履歴を更新しました (プロット用)。")

        except Exception as e:
            print(f"履歴の更新に失敗しました: {e}")
        
        # --- サイクル終了サマリー ---
        print(f"\n{'='*70}")
        print(f"  サイクル {current_cycle_display} 終了")
        print(f"  - 成功した実験: {len(successful_runs_info)}")
        print(f"  - 失敗した実験: {len(failed_runs_info)}")
        if failed_runs_info:
            print(f"  失敗した実験の詳細:")
            for failed_run in failed_runs_info:
                print(f"    - {failed_run['run_id']}: {failed_run['params']}")
        print(f"{'='*70}\n")

except KeyboardInterrupt:
    print("\n===== 実験が中断されました =====")
except Exception as e:
    print(f"\n===== 予期せぬエラーにより実験が中断されました: {e} =====")
    import traceback
    traceback.print_exc()

finally:
    # --- 8. 装置の切断 (連続実験では必要) ---
    print("\n装置を切断中...")
    try: cobotta.disconnect()
    except Exception as e: print(f"ロボットの切断エラー: {e}")
    try: eclab.disconnect_device()
    except Exception as e: print(f"EC-Labの切断エラー: {e}")
    try: mtp1200.close()  # MTP1200コントローラー終了
    except Exception as e: print(f"MTP1200の切断エラー: {e}")
    try: contec.close()   # ContecDigitalOut終了
    except Exception as e: print(f"ContecDigitalOutの切断エラー: {e}")
    print("装置切断完了。")

    # --- 9. 最終的な履歴プロット ---
    print("\n最終結果をプロット中...")
    try:
        final_history_for_plot = nimsos.history(input_file=str(candidates_file),
                                                num_objectives=num_objectives)
        
        nimsos.visualization.plot_history.cycle(input_file=final_history_for_plot, num_cycles=cycles_num)
        nimsos.visualization.plot_history.best(input_file=final_history_for_plot, num_cycles=cycles_num)
        print("履歴プロットを生成しました。")
    except Exception as e:
        print(f"履歴プロットの生成に失敗しました: {e}")

print("\n===== 全プロセス終了 =====")