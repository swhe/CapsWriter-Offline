
from util.client_cosmic import console, Cosmic
import numpy as np 
import sounddevice as sd
import asyncio
import sys
import time
from rich import inspect
import threading


def record_callback(indata: np.ndarray, 
                    frames: int,
                    time_info,
                    status: sd.CallbackFlags) -> None:
    if not Cosmic.on:
        return
    asyncio.run_coroutine_threadsafe(
        Cosmic.queue_in.put(
            {'type': 'data',
             'time': time.time(),
             'data': indata.copy(),
             },
        ),
        Cosmic.loop
    )


def stream_close(signum, frame):
    Cosmic.stream.close()

def stream_reopen():
    if not threading.main_thread().is_alive():
        return
    print('重启音频流')

    # 关闭旧流
    Cosmic.stream.close()

    # 重载 PortAudio，更新设备列表
    sd._terminate()
    sd._ffi.dlclose(sd._lib)
    sd._lib = sd._ffi.dlopen(sd._libname)
    sd._initialize()

    # 打开新流
    time.sleep(0.1)
    Cosmic.stream = stream_open()


# 显式挑选录音设备：Linux 上以 root 运行时，PortAudio 的默认输入可能落到
# 没有接麦克风的模拟输入 (hw:0,0)，录到的是静音，识别结果全是“没有”。
# 这里优先选用数字麦克风 DMIC；找不到时回退到系统默认输入。
# 查看本机设备：python3 -c "import sounddevice as sd; print(sd.query_devices())"
MIC_DEVICE_HINT = 'hw:0,6'


def _pick_input_device():
    for dev in sd.query_devices():
        if dev['max_input_channels'] > 0 and MIC_DEVICE_HINT in dev['name']:
            return dev['index']
    return sd.query_devices(kind='input')['index']


def stream_open():
    # 显示录音所用的音频设备
    channels = 1
    device_index = None
    try:
        device_index = _pick_input_device()
        device = sd.query_devices(device_index, 'input')
        channels = min(2, device['max_input_channels'])
        console.print(f'使用音频设备：[italic]{device["name"]}，声道数：{channels}', end='\n\n')
    except UnicodeDecodeError:
        console.print("由于编码问题，暂时无法获得麦克风设备名字", end='\n\n', style='bright_red')
    except sd.PortAudioError:
        console.print("没有找到麦克风设备", end='\n\n', style='bright_red')
        input('按回车键退出'); sys.exit()

    stream = sd.InputStream(
        samplerate=48000,
        blocksize=int(0.05 * 48000),  # 0.05 seconds
        device=device_index,
        dtype="float32",
        channels=channels,
        callback=record_callback,
        finished_callback=stream_reopen,
    ); stream.start()

    return stream

