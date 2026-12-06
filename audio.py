import os, time, asyncio, tempfile, subprocess
import numpy as np
import sounddevice as sd
from scipy.io.wavfile import write
from faster_whisper import WhisperModel
import edge_tts

def find_best_mic():
    devices = sd.query_devices()
    # Najprv hlada priamo Arctis Nova alebo SteelSeries Sonar (MME/DirectSound/WASAPI)
    for priority in ["Arctis Nova", "SteelSeries Sonar - Microphone", "Realtek"]:
        for idx, d in enumerate(devices):
            if d["max_input_channels"] > 0 and priority.lower() in d["name"].lower():
                hostapi = sd.query_hostapis(d["hostapi"])["name"]
                if "WDM-KS" not in hostapi:
                    print(f"Vybrany mikrofon [{idx}]: {d['name']} ({hostapi})")
                    return idx
    return None

class AudioEngine:
    def __init__(self, model_size="small", voice="sk-SK-LukasNeural"):
        self.fs = 16000
        self.recording = False
        self.frames = []
        self.voice = voice
        self.mic_id = find_best_mic()
        print("Nacitavam hlasovy model, chvilu pockaj...")
        self.model = WhisperModel(model_size, device="cpu", compute_type="int8")
        print("VoiceOS PRIPRAVENY! Mozes drzat pravy Alt.")
        self.tts_proc = None

    def start_recording(self):
        self.stop_speaking()
        self.frames = []
        self.recording = True
        self.stream = sd.InputStream(device=self.mic_id, samplerate=self.fs, channels=1, dtype="int16", callback=self._callback)
        self.stream.start()

    def _callback(self, indata, frames, time, status):
        if self.recording:
            self.frames.append(indata.copy())

    def stop_and_transcribe(self, lang="sk"):
        self.recording = False
        self.stream.stop()
        self.stream.close()
        if not self.frames:
            print("CHYBA: Ziadny zvuk z mikrofonu!")
            return ""
        audio = np.concatenate(self.frames, axis=0)
        peak = np.max(np.abs(audio))
        print(f"Hlasitost nahravky: {peak}")
        if peak < 150:
            print("UPOZORNENIE: Mikrofon je prilis tichy alebo mas stiseny mikrofon na sluchadlach!")
            return ""
        audio = np.clip(audio.astype(np.float32) * (25000.0 / peak), -32768, 32767).astype(np.int16)
        tmp_wav = os.path.join(tempfile.gettempdir(), f"voiceos_in_{int(time.time()*1000)}.wav")
        write(tmp_wav, self.fs, audio)
        segments, _ = self.model.transcribe(
            tmp_wav, language=lang, beam_size=5,
            initial_prompt="Ahoj, ako sa máš? Otvor YouTube, Spotify, kalkulačku, prehliadač v Bratislave."
        )
        text = " ".join([s.text for s in segments]).strip()
        print("TY:", text)
        return text

    def speak(self, text, on_done=None):
        clean_text = text.replace("*", "").replace("#", "").strip()
        print("ASISTENT:", clean_text)
        async def _gen():
            tmp_mp3 = os.path.join(tempfile.gettempdir(), f"voiceos_out_{int(time.time()*1000)}.mp3")
            communicate = edge_tts.Communicate(clean_text, self.voice)
            await communicate.save(tmp_mp3)
            ps_cmd = (
                f"Add-Type -AssemblyName presentationCore; "
                f"$p = New-Object System.Windows.Media.MediaPlayer; "
                f"$p.Open([uri]'{tmp_mp3}'); $p.Volume = 1.0; $p.Play(); "
                f"Start-Sleep -Milliseconds 400; "
                f"while ($p.Position -lt $p.NaturalDuration.TimeSpan) {{ Start-Sleep -Milliseconds 100 }}; "
                f"$p.Close()"
            )
            self.tts_proc = subprocess.Popen(["powershell", "-NoProfile", "-Command", ps_cmd])
            self.tts_proc.wait()
            try: os.remove(tmp_mp3)
            except: pass
            if on_done:
                on_done()
        asyncio.run(_gen())

    def stop_speaking(self):
        if self.tts_proc and self.tts_proc.poll() is None:
            self.tts_proc.terminate()
