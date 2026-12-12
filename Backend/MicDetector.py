import pyaudio

def get_active_mic():
    """Windows default mic automatically detect karo"""
    pa = pyaudio.PyAudio()
    
    try:
        # Windows ka default input device use karo
        # Index 0 = Microsoft Sound Mapper = jo bhi Windows ne default set kiya hai
        default = pa.get_default_input_device_info()
        index = default["index"]
        name = default["name"]
        print(f"[MicDetector] Active mic: {name} (Index {index})")
        return index
    except:
        return 0
    finally:
        pa.terminate()