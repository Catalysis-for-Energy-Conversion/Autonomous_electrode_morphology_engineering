#******************************************************************************************
#* This script is provided as an example and as-is, and is not covered by product support.
#* Please use at your own risk.
#* [TOYO Corporation]
#******************************************************************************************

# validated with python 3.12.8(32-bit) & EC-Lab ver11.61
# MODIFIED: Multi-channel support added

import comtypes.client
import os
import sys
from time import sleep

wait_sec = 0.1

class EcLabOleCom:
    def __init__(self, device_number, channel_number):
        self.device_number = device_number
        self.channel_number = channel_number  # デフォルトチャンネル
        self.current_channel = channel_number  # 現在使用中のチャンネル
        self.mps_file_path = None
        self.mpr_data_file_path = None

        try:
            app_id = "EClabCOM.EClabExe"
            self.ec_lab = comtypes.client.CreateObject(app_id)
        except:
            import traceback
            traceback.print_exc()
            raise Exception("Could not connect to EC-Lab OLE COM server. Please ensure it's registered.")

    def connect_device(self):
        """Connects to a specific device."""
        result = self.ec_lab.ConnectDevice(self.device_number)
        if result == 1:
            print(f"Connected to device {self.device_number}")
            return True
        else:
            print(f"Failed to connect to device {self.device_number}")
            return False

    def disconnect_device(self):
        """Disconnects the specified device."""
        result = self.ec_lab.DisconnectDevice(self.device_number)
        if result == 1:
            print(f"Disconnected device {self.device_number}")
            return True
        else:
            print(f"Failed to disconnect device {self.device_number}")
            return False

    def set_channel(self, channel_number):
        """チャンネルを切り替える（測定開始前に使用）"""
        self.current_channel = channel_number
        print(f"  Switched to channel {channel_number}")

    def load_settings(self, mps_file_path=None, channel_number=None):
        """Loads settings from a .mps file to a specified channel."""
        # チャンネル指定があれば切り替え
        if channel_number is not None:
            self.current_channel = channel_number
            print(f"  Using channel {self.current_channel} for loading settings")
        
        if mps_file_path:
            self.mps_file_path = mps_file_path
        
        if not self.mps_file_path:
            print("Error: No MPS file path specified")
            return False
            
        result = self.ec_lab.LoadSettings(
            self.device_number, 
            self.current_channel,  # 現在のチャンネルを使用
            self.mps_file_path
        )
        if result == 1:
            print(f"Settings loaded for device {self.device_number}, channel {self.current_channel}")
            sleep(wait_sec)
            return True
        else:
            print(f"Failed to load settings for device {self.device_number}, channel {self.current_channel}")
            return False

    def run_channel(self, mpr_data_file_path=None, channel_number=None):
        """Runs a channel with a specified .mpr file path"""
        # チャンネル指定があれば切り替え
        if channel_number is not None:
            self.current_channel = channel_number
            print(f"  Using channel {self.current_channel} for running")
        
        if mpr_data_file_path:
            self.mpr_data_file_path = mpr_data_file_path
            
        if not self.mpr_data_file_path:
            print("Error: No MPR file path specified")
            return False
            
        result = self.ec_lab.RunChannel(
            self.device_number, 
            self.current_channel,  # 現在のチャンネルを使用
            self.mpr_data_file_path
        )
        if result == 1:
            print(f"Run started for device {self.device_number}, channel {self.current_channel}")
            return True
        else:
            print(f"Failed to start run for device {self.device_number}, channel {self.current_channel}")
            return False

    def stop_channel(self, channel_number=None):
        """Stops a channel."""
        # チャンネル指定があれば切り替え
        if channel_number is not None:
            channel = channel_number
        else:
            channel = self.current_channel
            
        result = self.ec_lab.StopChannel(self.device_number, channel)
        if result == 1:
            print(f"Stopped channel for device {self.device_number}, channel {channel}")
            return True
        else:
            print(f"Failed to stop channel for device {self.device_number}, channel {channel}")
            return False

    def get_data_file_name(self, technique_number, channel_number=None):
        """Get the current data file name."""
        # チャンネル指定があれば切り替え
        if channel_number is not None:
            channel = channel_number
        else:
            channel = self.current_channel
            
        filename = self.ec_lab.GetDataFileName(self.device_number, channel, technique_number)
        if filename != 0:
            print(f"Data file for device {self.device_number}, channel {channel} is: {filename}")
            return filename
        else:
            print(f"Failed to get data file name for device {self.device_number}, channel {channel}")
            return None

    def get_measure_status(self, channel_number=None):
        """Retrieves measure status."""
        # チャンネル指定があれば切り替え
        if channel_number is not None:
            channel = channel_number
        else:
            channel = self.current_channel
            
        status = self.ec_lab.MeasureStatus(self.device_number, channel)
        if status is not None:
            # デバッグ用に詳細を表示しない(大量のログを避ける)
            # print(f"Status of device {self.device_number}, channel {channel}: {status}")
            return status
        else:
            print(f"Failed to get status for device {self.device_number}, channel {channel}")
            return None

    def measure_dc_value(self, data_index, channel_number=None):
        """Retrieves DC value."""
        if not self.mpr_data_file_path:
            print("Error: No MPR file path set")
            return None
            
        array_value = self.ec_lab.MeasureDcValue(self.mpr_data_file_path, data_index)
        if array_value:
            print(f"DC values at index {data_index}: {array_value}")
            return array_value
        else:
            print(f"Failed to get dc value for file {self.mpr_data_file_path}, index {data_index}")
            return None

    def measure_eis_value(self, data_index, channel_number=None):
        """Retrieves EIS value."""
        if not self.mpr_data_file_path:
            print("Error: No MPR file path set")
            return None
            
        array_value = self.ec_lab.MeasureEisValue(self.mpr_data_file_path, data_index)
        if array_value:
            print(f"EIS values at index {data_index}: {array_value}")
            return array_value
        else:
            print(f"Failed to get EIS values for file {self.mpr_data_file_path}, index {data_index}")
            return None

    def measure_number_of_points(self):
        """Get number of points of file."""
        if not self.mpr_data_file_path:
            print("Error: No MPR file path set")
            return None
            
        num_points = self.ec_lab.MeasureNumberOfPoints(self.mpr_data_file_path)
        if num_points is not None:
            print(f"Number of points for file {self.mpr_data_file_path} is: {num_points}")
            return num_points
        else:
            print(f"Failed to get number of points for file {self.mpr_data_file_path}")
            return None


def execute_measurement(device_number, channel_number, mps_file_path, mpr_data_file_path):
    """Main function to load settings, run, and get data."""

    if not os.path.exists(mps_file_path):
        print(f"Error: mps file not found at {mps_file_path}")
        return

    if os.path.exists(mpr_data_file_path):
        print(f"Warning: the mpr file will be overwritten at {mpr_data_file_path}")
        os.remove(mpr_data_file_path)

    ole_com = EcLabOleCom(device_number, channel_number)

    if not ole_com.connect_device():
        print("connect error")
        return

    if not ole_com.load_settings(mps_file_path):
        print("load error")
        return

    if not ole_com.run_channel(mpr_data_file_path):
        print("run error")
        return

    # Wait for the experiment to complete
    while True:
        measure_status = ole_com.get_measure_status()
        if not measure_status:
            break
            
        is_running = measure_status[0]
        buffer_size = measure_status[14] if len(measure_status) > 14 else 0
        
        if is_running == 0 and buffer_size == 0:
            print("Stop status was detected.")
            break

        sequence_number = measure_status[6]
        cycle_number = measure_status[10]
        elapsed_time_sec = measure_status[15]
        ewe_v = measure_status[16]
        ece_v = measure_status[17]
        eoc_v = measure_status[18]
        current_ampere = measure_status[19]
        print(f"sequence:{sequence_number}, cycle:{cycle_number}, time[s]:{elapsed_time_sec}, "
              f"Ewe[V]:{ewe_v}, Ece[V]:{ece_v}, Eoc[V]:{eoc_v}, I[mA]:{current_ampere * 1000}")

        sleep(wait_sec)


if __name__ == "__main__":
    device_number = 0
    channel_number = 0
    mps_file_path = r"C:\python\experiment\deposition.mps"
    mpr_data_file_path = r"C:\python\experiment\result_dep\deposition.mpr"

    execute_measurement(device_number, channel_number, mps_file_path, mpr_data_file_path)
    sys.exit()