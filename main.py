import sys, json, threading
from pynput import keyboard
from PyQt6.QtWidgets import QApplication
from ui import FloatingPill, UISignals
from audio import AudioEngine
from brain import ask_brain

with open("config.json", "r", encoding="utf-8") as f:
    CONFIG = json.load(f)

TARGET_KEY = getattr(keyboard.Key, CONFIG.get("hotkey", "alt_gr"), keyboard.Key.alt_gr)

class VoiceOSApp:
    def __init__(self):
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self.signals = UISignals()
        self.pill = FloatingPill(self.quit_app)
        self.signals.status_changed.connect(self.pill.update_status)
        self.audio = AudioEngine(CONFIG.get("whisper_model", "base"), CONFIG.get("voice", "sk-SK-LukasNeural"))
        self.is_pressed = False

        self.listener = keyboard.Listener(on_press=self.on_press, on_release=self.on_release)
        self.listener.start()

    def on_press(self, key):
        if key == TARGET_KEY and not self.is_pressed:
            self.is_pressed = True
            self.signals.status_changed.emit("Počúvam...", "#00ff88")
            threading.Thread(target=self.audio.start_recording, daemon=True).start()

    def on_release(self, key):
        if key == TARGET_KEY and self.is_pressed:
            self.is_pressed = False
            threading.Thread(target=self.process_pipeline, daemon=True).start()

    def process_pipeline(self):
        self.signals.status_changed.emit("Prepisujem...", "#00a8ff")
        text = self.audio.stop_and_transcribe(CONFIG.get("language", "sk"))
        if not text:
            self.signals.status_changed.emit("", "")
            return
        self.signals.status_changed.emit("Premýšľam...", "#ffaa00")
        reply = ask_brain(text)
        self.signals.status_changed.emit("Odpovedám...", "#a29bfe")
        self.audio.speak(reply, on_done=lambda: self.signals.status_changed.emit("", ""))

    def quit_app(self):
        self.listener.stop()
        self.app.quit()

    def run(self):
        sys.exit(self.app.exec())

if __name__ == "__main__":
    VoiceOSApp().run()
