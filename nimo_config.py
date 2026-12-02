# nimo_config.py

import numpy as np # 数値リスト作成のためにnumpyをインポート

# --- 探索したいパラメータ空間 (Parameter Space) ---
params_space = {
    "Cu_concentration": {
        "type": "discrete",
        # 0.02から0.09まで0.01刻み + 0.1から1.0まで0.1刻み（合計19個）
        "values": (
            [round(float(x), 2) for x in np.arange(0.02, 0.09 + 0.001, 0.01)] + 
            [round(float(x), 1) for x in np.arange(0.1, 1.0 + 0.01, 0.1)]
        ),
        "unit": "M"
    },
    "current_density": {
        "type": "discrete",
        # -10から-90まで10刻み + -100から-1000まで100刻み（合計19個）
        "values": list(range(-10, -90 - 1, -10)) + list(range(-100, -1000 - 1, -100)),
        "unit": "mA/cm^2"
    },
    "deposition_time": {
        "type": "discrete",
        # 5分から30分まで5分刻み（秒単位、合計6個）
        "values": [5*60, 10*60, 15*60, 20*60, 25*60, 30*60],
        "unit": "s"
    }
}

# --- 最適化の目的 (Objective) ---
objectives = [
    "Overpotential_V", # 過電圧 η (単位 V)
    #"Cdl_mF"           # 電気二重層容量 Cdl (単位 mF)
]
num_objectives = len(objectives)

# --- その他の設定 ---
initial_method = "RE"   # Initial exploration method（Random Exploration）
main_method = "BLOX"    # Exploration method (After 42 experiments, it was changed to "PHYSBO")
proposals_num = 1       # Number of experiments proposed in 1 cycle
cycles_num = 12         # Number of experiments performed in 1 operation
start_cycle = 1         # Start cycle number
                        # Example: start_cycle = 3 → cycle 3, 4, 5,... are performed

# --- 初期ランダム探索の設定 ---
random_exploration_threshold = 4  # この回数まではランダム探索（RE）を使用
                                  # 推奨: パラメータ数 × 2 程度
                                  # 今回は3パラメータなので5-10回が推奨
                                  # 少なすぎるとBLOXが正しく機能しない可能性あり# nimo_config.py
