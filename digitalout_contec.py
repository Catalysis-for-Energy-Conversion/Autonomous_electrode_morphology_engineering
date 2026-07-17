## python xxx.py argv1 argv2 ### 1: address (0-15) 2: off(0) or on(1)

import ctypes
import ctypes.wintypes
import caio
from CommonFunction import *

class ContecDigitalOut:
    """Contec デジタル出力制御クラス"""
    
    def __init__(self, device_name="AIO000", io_port=2):
        """
        Args:
            device_name: Contecデバイス名
            io_port: 入出力方向設定 (2: DIO008-015: OUT, DIO000-007: IN)
        """
        self.device_name = device_name
        self.io_port = io_port
        self.id = ctypes.c_short()
        self.error_buf = ctypes.create_string_buffer(256)
        self.lret = ctypes.c_long()
        
    def initialize(self):
        """デバイスを初期化"""
        # 接続確認
        self.lret.value = caio.AioInit(self.device_name.encode(), ctypes.byref(self.id))
        caio.AioGetErrorString(self.lret, self.error_buf)
        
        if self.lret.value != 0:
            raise Exception(f"Failed to initialize Contec device: {self.error_buf.value.decode('sjis')}")
        
        # 入出力方向設定
        direction = ctypes.c_long(int(self.io_port))
        self.lret.value = caio.AioSetDioDirection(self.id, direction)
        caio.AioGetErrorString(self.lret, self.error_buf)
        
        if self.lret.value != 0:
            raise Exception(f"Failed to set DIO direction: {self.error_buf.value.decode('sjis')}")
    
    def output(self, address, value):
        """
        指定アドレスにデジタル信号を出力
        
        Args:
            address: 出力アドレス (0-15)
            value: 出力値 (0: 0V, 1: 5V)
        
        Returns:
            bool: 成功時True、失敗時False
        """
        if address < 0 or address > 15:
            raise ValueError(f"Invalid address: {address}. Must be 0-15.")
        
        if value not in [0, 1]:
            raise ValueError(f"Invalid value: {value}. Must be 0 or 1.")
        
        bit_no = ctypes.c_short(int(address))
        data = ctypes.c_short(int(value))
        
        self.lret.value = caio.AioOutputDoBit(self.id, bit_no, data)
        caio.AioGetErrorString(self.lret, self.error_buf)
        
        if self.lret.value != 0:
            error_msg = self.error_buf.value.decode('sjis')
            print(f"  [ERROR] Digital output failed: {error_msg}")
            return False
        
        return True
    
    def close(self):
        """デバイスを閉じる"""
        if hasattr(self, 'id'):
            caio.AioExit(self.id)


def main():
    """スタンドアロン実行用のメイン関数（後方互換性のため残す）"""
    error_buf = ctypes.create_string_buffer(256)
    lret = ctypes.c_long()
    id = ctypes.c_short()
    
    device_name = "AIO000"
    lret.value = caio.AioInit(device_name.encode(), ctypes.byref(id))
    caio.AioGetErrorString(lret, error_buf)
    
    IO_port = 2
    direction = ctypes.c_long(int(IO_port))
    lret.value = caio.AioSetDioDirection(id, direction)
    caio.AioGetErrorString(lret, error_buf)
    
    DO_address = 8 # 8 = electrolyte, 12 = water
    bit_no = ctypes.c_short(int(DO_address))
    value =0
    data = ctypes.c_short(int(value))
    lret.value = caio.AioOutputDoBit(id, bit_no, data)
    caio.AioGetErrorString(lret, error_buf)
    
    caio.AioExit(id)


if __name__ == "__main__":
    main()