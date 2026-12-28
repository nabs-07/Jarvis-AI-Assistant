import threading
import time
import traceback

from PySide6.QtCore import QThread, Signal

from core import brain, config, confirm, control, stt, tools, tts, wakeword
from core import news as news_tool
from core import pc_tools

GOODBYE_LINE = "Very good. Standing by."
STOPPED_LINE = "Stopped."
FILLER = f"One moment, {config.USER_TITLE}."


class VoiceWorker(QThread):
    """Runs the whole voice loop in the background so the interface never freezes."""

    state = Signal(str)
    log = Signal(str)
    command = Signal(str)
    bubble = Signal(str)
    level = Signal(float)
    flag = Signal(str, str, bool)
    news = Signal(str, list)   # topic, list of headlines (for the NEWS panel)
    ready = Signal()   # models loaded, JARVIS is listening for the wake word
    wake = Signal()    # wake word heard: open the screen
    sleep = Signal()   # conversation over: hide the screen
    ui_visible = Signal(bool)   # hide or show the screen for a moment (used for screenshots)

    def __init__(self):
        super().__init__()
        self._abort = False
        self._filler_played = False
        self._manual_wake = threading.Event()   # set when the on-screen mic button starts listening
        self.phase = "STANDBY"
        self.in_conversation = False

    def stop(self):
        self._abort = True
        tts.stop()

    def _st(self, name):
        """Change the visible state and remember it."""
        self.phase = name
        self.state.emit(name)

    def mic_pressed(self):
        """The on-screen microphone button.

        While JARVIS is listening: "I have finished talking", so stop listening and process now.
        While JARVIS is busy or speaking: stop.
        When idle: start listening.
        """
        if self.phase == "LISTENING":
            control.request_finish()
            self.log.emit("Microphone button: done speaking")
            return
        if self.phase in ("RESPONDING", "THINKING", "EXECUTING") or tts.is_speaking():
            control.request_stop()
            self.log.emit("Microphone button: stop")
            return
        if control.is_paused():
            return
        self._manual_wake.set()

    def _stopped_by_user(self, why):
        control.clear()
        confirm.cancel()
        self.log.emit(f"Stopped by the user ({why})")
        self._st("RESPONDING")
        self.bubble.emit(STOPPED_LINE)

    def run(self):
        try:
            self.bubble.emit("Starting up...")
            self.log.emit("Loading speech models")
            stt.load_model()
            wakeword.load_model()
            threading.Thread(target=brain.warm_up, daemon=True).start()
            from core import warmup
            warmup.start()
            # When the AI runs an action: show EXECUTING, say a short filler once, log it
            def action_started(name):
                self._st("EXECUTING")
                self.bubble.emit("Carrying out your request...")
                if not self._filler_played:
                    self._filler_played = True
                    threading.Thread(target=tts.speak, args=(FILLER,), daemon=True).start()

            tools.on_start = action_started
            tools.on_action = lambda text: self.log.emit(text)
            news_tool.on_news = lambda topic, items: self.news.emit(topic, items)
            pc_tools.set_ui_visible = lambda visible: self.ui_visible.emit(visible)

            # prepare the short spoken phrases now so they play instantly later
            threading.Thread(
                target=lambda: [tts.synthesize(p) for p in (FILLER, GOODBYE_LINE, STOPPED_LINE)],
                daemon=True,
            ).start()

            self.flag.emit("MICROPHONE", "LIVE", True)
            self.flag.emit("WAKE WORD", "ACTIVE", True)
            self.log.emit("Voice system ready")
            self.ready.emit()

            paused_shown = False
            while not self._abort:
                # ---- listening can be paused from the tray menu ----
                if control.is_paused():
                    self._manual_wake.clear()
                    if not paused_shown:
                        paused_shown = True
                        self._st("STANDBY")
                        self.bubble.emit("Listening is paused. Use the tray menu to resume.")
                    time.sleep(0.5)
                    continue
                paused_shown = False

                # ---- waiting for the wake word, or for the on-screen mic button ----
                self._st("STANDBY")
                self.bubble.emit("Standing by. Say \u201CHey Jarvis\u201D to wake me.")
                woke = wakeword.wait_for_wake_word(
                    lambda: self._abort or control.is_paused() or self._manual_wake.is_set()
                )
                if woke:
                    self.log.emit("Wake word detected")
                elif self._manual_wake.is_set() and not self._abort and not control.is_paused():
                    self._manual_wake.clear()
                    self.log.emit("Microphone button pressed: listening")
                else:
                    continue   # aborted or paused: the loop checks again
                control.clear()
                self.wake.emit()
                brain.reset()   # a new conversation starts with a clean memory
                self.in_conversation = True

                # ---- conversation: keeps going until silence or goodbye ----
                first = True
                after_stop = False   # after a stop, the screen stays open and JARVIS keeps listening
                while not self._abort:
                    if control.stopped():
                        self._stopped_by_user("screen stays open")
                        after_stop = True
                        time.sleep(0.5)

                    self._st("LISTENING")
                    self.bubble.emit(
                        "I'm listening... tap the mic when you finish."
                        if first else "Anything else? Tap the mic when you finish."
                    )
                    if after_stop:
                        wait = config.AFTER_STOP_SECONDS
                    else:
                        wait = config.MAX_WAIT_SECONDS if first else config.FOLLOWUP_SECONDS
                    control.clear_finish()   # forget any old press of the mic button
                    audio = stt.record_until_silence(on_level=self.level.emit, max_wait=wait)
                    if self._abort:
                        break

                    text = ""
                    t_stt = 0.0
                    if audio is not None:
                        # the user stopped talking: show THINKING right away
                        self._st("THINKING")
                        self.bubble.emit("Working on it...")
                        t0 = time.perf_counter()
                        text = stt.transcribe(audio)
                        t_stt = time.perf_counter() - t0

                    if not text:
                        if first:
                            self.log.emit("No speech heard")
                            self.bubble.emit("I didn't catch that.")
                            time.sleep(1.5)
                        else:
                            self.log.emit("Conversation ended (no follow-up)")
                        break
                    first = False
                    after_stop = False

                    self.command.emit(text)
                    self.log.emit(f'Heard: "{text}"')

                    # "stop" / "cancel" cuts things off but keeps the screen open
                    if control.is_stop_phrase(text):
                        self._stopped_by_user("by voice")
                        tts.speak(STOPPED_LINE)
                        after_stop = True
                        continue

                    # an action is waiting for a yes / no (checked by code, not by the AI)
                    if confirm.has_pending():
                        self._st("EXECUTING")
                        self.bubble.emit("Working on it...")
                        handled, result = confirm.resolve(text)
                        if handled:
                            self.log.emit(f"Confirmation: {result}")
                            self._st("RESPONDING")
                            self.bubble.emit(result)
                            tts.speak_streaming(result)
                            time.sleep(0.4)
                            continue

                    if brain.is_goodbye(text):
                        bye_audio = tts.synthesize(GOODBYE_LINE)
                        self._st("RESPONDING")
                        self.bubble.emit(GOODBYE_LINE)
                        tts.play(bye_audio)
                        break

                    self._filler_played = False
                    t0 = time.perf_counter()
                    answer = brain.reply(text)
                    t_brain = time.perf_counter() - t0
                    self.flag.emit("AI LINK", "ONLINE" if brain.last_ok else "OFFLINE", brain.last_ok)
                    self.log.emit(f"Timing: heard {t_stt:.1f}s, thought {t_brain:.1f}s")

                    if control.stopped():            # stop was pressed while thinking: drop the answer
                        self._stopped_by_user("answer discarded")
                        after_stop = True
                        continue

                    if confirm.has_pending():
                        answer = confirm.prompt()   # exact words, so names and addresses are never garbled

                    # speak sentence by sentence; show the answer when the voice starts
                    t0 = time.perf_counter()

                    def voice_started():
                        self.log.emit(f"Voice started after {time.perf_counter() - t0:.1f}s")
                        self._st("RESPONDING")
                        self.bubble.emit(answer)

                    if not tts.speak_streaming(answer, on_first_audio=voice_started):
                        if not control.stopped():
                            self._st("RESPONDING")
                            self.bubble.emit(answer)
                            self.log.emit("Speech output failed (check your internet)")
                            time.sleep(2.5)
                    time.sleep(0.4)  # let the room echo fade before listening again

                confirm.cancel()   # anything still waiting for a yes is dropped
                if not self._abort:
                    self.in_conversation = False
                    time.sleep(0.8)
                    self.sleep.emit()   # hide the screen, go back to waiting
        except Exception as e:
            traceback.print_exc()
            self.log.emit(f"Voice error: {e}")
            self.flag.emit("MICROPHONE", "ERROR", False)