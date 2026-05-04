import speech_recognition as sr

recognizer = sr.Recognizer()
_calibrated = False

# ✅ Your laptop mic index (from your list)
MIC_DEVICE_INDEX = 1  # "Microphone Array (2- Realtek(R) Audio)"

def _calibrate(source):
    global _calibrated
    if _calibrated:
        return
    recognizer.dynamic_energy_threshold = True
    recognizer.pause_threshold = 0.8
    recognizer.phrase_threshold = 0.3
    recognizer.non_speaking_duration = 0.4
    recognizer.adjust_for_ambient_noise(source, duration=0.8)
    _calibrated = True

def listen_once(phrase_time_limit=7) -> str:
    try:
        with sr.Microphone(device_index=MIC_DEVICE_INDEX) as source:
            _calibrate(source)
            print("Listening (Laptop Mic Array)...")
            audio = recognizer.listen(source, phrase_time_limit=phrase_time_limit)

        try:
            text = recognizer.recognize_google(audio)
            print("You:", text)
            return (text or "").lower().strip()
        except sr.UnknownValueError:
            return ""
        except sr.RequestError:
            from core.voice import speak
            speak("Network issue.")
            return ""
    except KeyboardInterrupt:
        raise
    except Exception as e:
        print("Mic error:", e)
        return ""

def get_input(mode="voice") -> str:
    if mode == "voice":
        return listen_once()
    return input("Enter your command: ").lower().strip()
