#================================================================
#================================================================
# API-AIO(WDM)
# アナログ簡易出力サンプル
# mainファイル
#                                                CONTEC Co., Ltd.
#================================================================
#================================================================
#----------------------------------------
# インポートモジュール
#----------------------------------------
import ctypes
import ctypes.wintypes
import sys
import caio
import time
from CommonFunction import *


#========================================
# 関数名    main
# 引数      なし
# 詳細      main処理を行う関数になります
# 戻り値    なし
#========================================
def main(): ##(voltage):
    error_buf = ctypes.create_string_buffer(256)    # エラーコード文字列
    lret = ctypes.c_long()                          # 戻り値取得用
    id = ctypes.c_short()                           # デバイスアクセス用ID
    ao_range = ctypes.c_short()                     # レンジ
    ao_channel = ctypes.c_short()                   # チャネル番号
    ao_data_single = ctypes.c_float()               # 指定チャネル出力データ
    ao_channels = ctypes.c_short()                  # チャネル数
    ao_data_multi_type = ctypes.c_float * 256       # 配列タイプを作成(複数チャネル出力データ)
    ao_data_multi = ao_data_multi_type()            # 複数チャネル出力データ

    lret.value = caio.AioGetAoRange(id, 0, ctypes.byref(ao_range))
    if lret.value != 0:
        ao_range_string = "-"
    else:
        ao_range_string = GetRangeString(ao_range)    


    device_name = "AIO000"
    channel_number = 0
    voltage = 0 ##sys.argv[1] ## 2.1以上に設定しないと動きません・・・
    voltage_stop = 0
    #----------------------------------------
    # 設定パラメータの取得
    #----------------------------------------
    #--------------------
    # レンジ値を取得
    #--------------------
    lret.value = caio.AioInit(device_name.encode(), ctypes.byref(id))
    caio.AioGetErrorString(lret, error_buf)
#    print(f"\nAioInit Ret = {lret.value} {error_buf.value.decode('sjis')}\n")
    
    ao_channel = ctypes.c_short(int(channel_number)) ## input address you selected
    ao_data_single = ctypes.c_float(float(voltage))
    ao_data_single_stop = ctypes.c_float(float(voltage_stop))
    #----------------------------------------
    # 指定チャネルを1回アナログ出力
    #----------------------------------------

    # pumping sequence
    lret.value = caio.AioSingleAoEx(id, ao_channel, ao_data_single)
    caio.AioGetErrorString(lret, error_buf)
#    print(f"\nAioSingleAoEx Ret = {lret.value} {error_buf.value.decode('sjis')}\n")

    ## stop sequence
    lret.value = caio.AioSingleAoEx(id, ao_channel, ao_data_single_stop)
    caio.AioGetErrorString(lret, error_buf)

    print(f"\ncompleted!\n")

if __name__ == "__main__":
    main() ##(voltage=sys.argv[1])


"""


    #----------------------------------------
    # 入力待ちループ
    #----------------------------------------
    while True:
        #----------------------------------------
        # 設定パラメータの取得
        #----------------------------------------
        #--------------------
        # レンジ値を取得
        #--------------------
        lret.value = caio.AioGetAoRange(id, 0, ctypes.byref(ao_range))
        if lret.value != 0:
            ao_range_string = "-"
        else:
            ao_range_string = GetRangeString(ao_range)
        #----------------------------------------
        # 設定パラメータの表示
        #----------------------------------------
        print("========================================")
        print("設定パラメータ")
        print("========================================")
        print(f"レンジ : {ao_range_string}")
        #----------------------------------------
        # コマンドの表示
        #----------------------------------------
        print("========================================")
        print("メニュー")
        print("========================================")
        print("1 : AioInit")
        print("2 : AioSetAoRangeAll")
        print("3 : AioSingleAoEx")
        print("4 : AioMultiAoEx")
        print("5 : AioExit")
        print("q : 終了")
        print("コマンドを入力してください : ", end='', flush=True)
        #----------------------------------------
        # 入力待ち
        #----------------------------------------
        buf = input()
        #----------------------------------------
        # コマンドの識別
        #----------------------------------------
        #--------------------
        # AioInit
        #--------------------
        if buf == "1":
            #----------------------------------------
            # デバイス名を入力
            #----------------------------------------
            print("\nデバイス名を入力してください : ", end='', flush=True)
            #----------------------------------------
            # 入力待ち
            #----------------------------------------
            buf = input()
            #----------------------------------------
            # 初期化
            #----------------------------------------
            lret.value = caio.AioInit(buf.encode(), ctypes.byref(id))
            caio.AioGetErrorString(lret, error_buf)
            print(f"\nAioInit Ret = {lret.value} {error_buf.value.decode('sjis')}\n")
        #--------------------
        # AioSetAoRangeAll
        #--------------------
        elif buf == "2":
            #----------------------------------------
            # レンジを入力
            #----------------------------------------
            print("\n----------------------------------------")
            print("パラメータ(レンジ)")
            print("----------------------------------------")
            print(" 0 : ±10[V]\t\t 50 : 0-10[V]")
            print(" 1 : ±5[V]\t\t 51 : 0-5[V]")
            print(" 2 : ±2.5[V]\t\t 53 : 0-2.5[V]")
            print(" 3 : ±1.25[V]\t\t 54 : 0-1.25[V]")
            print("             \t\t100 : 0-20[mA]")
            print("             \t\t101 : 4-20[mA]")
            print("             \t\t150 : 1-5[V]")
            while True:
                print("レンジを入力してください : ", end='', flush=True)
                #----------------------------------------
                # 入力待ち
                #----------------------------------------
                buf = input()
                #----------------------------------------
                # 入力値が数値かとうかをチェック
                #----------------------------------------
                if False == isnum(buf, 10):
                    continue
                break
            ao_range = ctypes.c_short(int(buf))
            #----------------------------------------
            # レンジ設定
            #----------------------------------------
            lret.value = caio.AioSetAoRangeAll(id, ao_range)
            caio.AioGetErrorString(lret, error_buf)
            print(f"\nAioSetAoRangeAll Ret = {lret.value} {error_buf.value.decode('sjis')}")
            if lret.value == 0:
                ao_range_string = GetRangeString(ao_range)
                print(f"レンジ = {ao_range.value}({ao_range_string})")
            print("")
        #--------------------
        # AioSingleAoEx
        #--------------------
        elif buf == "3":
            print("\n----------------------------------------")
            print("AioSingleAoExを開始します")
            print("----------------------------------------")
            #----------------------------------------
            # チャネル番号を入力
            #----------------------------------------
            while True:
                print("チャネル番号を入力してください : ", end='', flush=True)
                #----------------------------------------
                # 入力待ち
                #----------------------------------------
                buf = input()
                #----------------------------------------
                # 入力値が数値かとうかをチェック
                #----------------------------------------
                if False == isnum(buf, 10):
                    continue
                break
            ao_channel = ctypes.c_short(int(buf))
            #----------------------------------------
            # 出力データを入力
            #----------------------------------------
            print("")
            while True:
                print("出力データを入力してください : ", end='', flush=True)
                #----------------------------------------
                # 入力待ち
                #----------------------------------------
                buf = input()
                #----------------------------------------
                # 入力値が数値かとうかをチェック
                #----------------------------------------
                if False == isnum(buf, 0):
                    continue
                break
            ao_data_single = ctypes.c_float(float(buf))
            #----------------------------------------
            # 指定チャネルを1回アナログ出力
            #----------------------------------------
            lret.value = caio.AioSingleAoEx(id, ao_channel, ao_data_single)
            caio.AioGetErrorString(lret, error_buf)
            print(f"\nAioSingleAoEx Ret = {lret.value} {error_buf.value.decode('sjis')}\n")
        #--------------------
        # AioMultiAoEx
        #--------------------
        elif buf == "4":
            print("\n----------------------------------------")
            print("AioMultiAoExを開始します")
            print("----------------------------------------")
            #----------------------------------------
            # チャネル数を入力
            #----------------------------------------
            while True:
                print("チャネル数を入力してください : ", end='', flush=True)
                #----------------------------------------
                # 入力待ち
                #----------------------------------------
                buf = input()
                #----------------------------------------
                # 入力値が数値かとうかをチェック
                #----------------------------------------
                if False == isnum(buf, 10):
                    continue
                break
            ao_channels = ctypes.c_short(int(buf))
            #----------------------------------------
            # 出力データを入力
            #----------------------------------------
            print("")
            print("出力データを入力してください")
            if (ao_range.value == caio.P20MA) or (ao_range.value == caio.P4TO20MA):
                for i in range(0, ao_channels.value):
                    while True:
                        print(f"チャネル{i:<3d}[mA] : ", end='', flush=True)
                        #----------------------------------------
                        # 入力待ち
                        #----------------------------------------
                        buf = input()
                        #----------------------------------------
                        # 入力値が数値かとうかをチェック
                        #----------------------------------------
                        if False == isnum(buf, 0):
                            continue
                        break
                    ao_data_multi[i] = ctypes.c_float(float(buf))
            else:
                for i in range(0, ao_channels.value):
                    while True:
                        print(f"チャネル{i:<3d}[V] : ", end='', flush=True)
                        #----------------------------------------
                        # 入力待ち
                        #----------------------------------------
                        buf = input()
                        #----------------------------------------
                        # 入力値が数値かとうかをチェック
                        #----------------------------------------
                        if False == isnum(buf, 0):
                            continue
                        break
                    ao_data_multi[i] = ctypes.c_float(float(buf))
            #----------------------------------------
            # 複数チャネルを1回アナログ出力
            #----------------------------------------
            lret.value = caio.AioMultiAoEx(id, ao_channels, ao_data_multi)
            caio.AioGetErrorString(lret, error_buf)
            print(f"\nAioMultiAoEx Ret = {lret.value} {error_buf.value.decode('sjis')}\n")
        #--------------------
        # AioExit
        #--------------------
        elif buf == "5":
            #----------------------------------------
            # 終了処理
            #----------------------------------------
            lret.value = caio.AioExit(id)
            caio.AioGetErrorString(lret, error_buf)
            print(f"\nAioExit Ret = {lret.value} {error_buf.value.decode('sjis')}\n")
        #--------------------
        # 終了
        #--------------------
        elif buf == "q":
            break
        #--------------------
        # Error Number
        #--------------------
        else:
            print("\n範囲外の番号になります。\nもう一度入力してください。\n")
            continue
    #----------------------------------------
    # 終了処理
    #----------------------------------------
    caio.AioExit(id)
    #----------------------------------------
    # アプリケーション終了
    #----------------------------------------
    sys.exit()


#----------------------------------------
# main関数呼び出し
#----------------------------------------
if __name__ == "__main__":
    main()
    
"""