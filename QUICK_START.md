# 🎯 JARVIS AI - QUICK START GUIDE

## 🚀 GETTING STARTED

### Launch Jarvis AI
```bash
cd "C:\Users\DELL\OneDrive\Desktop\Jarvis Ai"
.\.venv\Scripts\python.exe Main.py
```

Wait for GUI to appear (~2 seconds), then say "**Hey Max**" or "**Max**" to activate.

When you minimize Jarvis, a small 🤖 button stays at the bottom-right of the screen.
Click it to reopen Jarvis and start listening for your next command. While minimized,
Jarvis also continues to wait for its configured wake word.

---

## ⚙️ SETTINGS PANEL

Click the **⚙️ Settings** button to access:

### Toggle Options:
- **Offline Mode** - Responds without internet (instant, local knowledge)
- **Voice Emotion** - Detects if you sound sad/angry/stressed
- **Face Emotion** - Scans camera to detect facial emotions
- **Always Listening** - Listen without wake word (say "Max" not needed)

---

## 🎤 VOICE COMMANDS

### **Information & Help**
- "What's the time?"
- "What's today's date?"
- "Tell me a joke"
- "Who are you?"
- "What can you do?"

### **App Control** 💻
```
"open notepad"
"open calculator"
"open chrome"
"open file explorer"
"open task manager"
"close app"
```

### **Find Local Documents** 📄
```
"find document budget report"
"search documents for school project"
"find my files named invoice"
"open document meeting notes"
```

Jarvis opens File Explorer search, scoped to your Windows user folder, and a
focused web search in your default browser. It opens up to four relevant document
sources in browser tabs and lists them as numbered options. Review them, then say
```
"download option 2"
"download the best one"
```
The best option means the highest-ranked result with a verified direct download.
Local results depend on Windows Search indexing.

To download a specific document, paste or say its direct HTTPS link:
```
"download https://example.com/report.pdf"
```
You can ask Jarvis to find a topic without providing a link:
```
"search all chemical reactions class 10 in one PDF and download it"
```
After reviewing the opened sources, the follow-up download command uses the latest
document search from the current Jarvis session.

### **Voice Output**
Deepgram **Aura** can generate Jarvis speech with a Deepgram API key. Add these
settings to `.env` (use your own key; do not share it):
```env
TTS_PROVIDER=deepgram
DEEPGRAM_API_KEY=your_deepgram_api_key
DEEPGRAM_TTS_MODEL=aura-2-thalia-en
```
Flux is Deepgram's speech-recognition (STT) model, not its TTS service. If Aura
and Edge TTS are unavailable, Jarvis uses the installed Windows speech voice
(currently Microsoft Zira Desktop by default). Set `WINDOWS_TTS_VOICE` in `.env`
to another installed Windows voice name if desired.
A prerecorded MP3 is only a recording; it cannot speak new responses unless a
voice-cloning TTS provider creates a reusable voice from it. The downloaded voice
preview is not automatically uploaded or cloned.

Supported document types (PDF, Word, Excel, PowerPoint, RTF, TXT, and CSV) from
a direct link are saved in your Downloads folder (up to 1 GB). Automatic search
downloads only verified direct HTTPS document files; web pages and other file
types are not automatically downloaded.

### **Music Playback** 🎵
```
"play [song or artist]"      → Plays a YouTube result
"pause music"
"resume music"
"next song" / "skip track"
"previous song"
"stop music"
```

Playback controls use the system media keys, so they control the currently active
music player when it supports those keys.

### **Text & Keyboard**
```
"type hello world"        → Types text (use after opening app)
"press enter"             → Press keyboard key
"click"                   → Mouse click at current position
"scroll down"             → Scroll down
"scroll up"               → Scroll up
"take screenshot"         → Save screenshot
```

### **Task Automation**
```
"open notepad with hello"
"open file explorer documents"
"minimize all windows"
"calculate 25 plus 17"
"search for python"
```

### **Conversation**
```
"How are you?"
"What's the weather like?"
"Tell me about artificial intelligence"
"What's my name?"
"Remember this: [your info]"
```

---

## 😊 EMOTION FEATURES

### **Voice Emotion Detection**
When enabled, Jarvis detects your tone:
- **Sad** 😢 - System asks: "Are you okay? You sound sad..."
- **Angry** 😠 - System asks: "Is everything alright? You sound upset..."
- **Stressed** 😰 - System asks: "Seems like you're stressed..."
- **Excited** 😄 - System responds enthusiastically
- **Calm** 😌 - Normal conversation
- **Neutral** 😐 - Default response

### **Face Emotion Detection**
When enabled (camera on):
- **Emoji display** in header shows detected emotion
- **Confidence score** shows accuracy
- **5-second scan intervals** minimize lag
- System adapts responses based on facial expression

---

## 🎨 GUI FEATURES

### **Header**
- **🤖 Title**: "MAX.AI // INTERACTIVE INTERFACE"
- **● Status**: Green when online, red when offline
- **Emotion**: Emoji showing detected emotion + confidence
- **Gradient background**: Purple-to-blue theme

### **Chat Area**
- **User bubbles**: Magenta color (#ff00ff)
- **Max bubbles**: Cyan color (#00ffff)
- **Smooth scrolling**: Blue gradient scrollbar

### **Input Area**
- **💬 Input box**: Type your question or command
- **➤ SEND button**: Green button with hover effect

---

## 💡 TIPS & TRICKS

### **Remote Control Mode**
1. Enable "Always Listening"
2. No need to say wake word
3. Perfect for controlling apps hands-free
4. Say app names and actions directly

### **Offline Use**
1. Enable "Offline Mode" in settings
2. Jarvis uses local knowledge (no internet needed)
3. Instant responses (~100ms)
4. Useful for privacy or no wifi

### **App Automation**
1. Open app: "open notepad"
2. Wait for app to open
3. Control it: "type hello" or "click"
4. Press keys: "press ctrl+s" (to save)

### **Emotional Awareness**
1. Enable "Voice Emotion" & "Face Emotion"
2. Speak naturally - Jarvis detects your tone
3. Make facial expressions - camera reads emotions
4. Jarvis adapts responses to your mood

---

## ⚡ PERFORMANCE TIPS

### **Faster Startup**
- GUI loads immediately
- Don't wait for "Listening..." status
- System initializes in background

### **Smooth Operation**
- Face emotion: Scans every 5 seconds (not constant)
- Voice emotion: Analyzes during transcription
- App control: Direct mouse/keyboard control

### **Best Results**
- Speak clearly near microphone
- Good lighting for face detection
- Use specific app names ("notepad" not "text editor")
- One command at a time

---

## 🔄 COMMON WORKFLOWS

### **Write a Quick Note**
```
1. "open notepad"              (opens Notepad)
2. "type my grocery list"      (types text)
3. "press ctrl+s"              (saves file)
4. "close app"                 (closes Notepad)
```

### **Calculate Something**
```
1. "open calculator"
2. "type 25"
3. "press plus"
4. "type 17"
5. "press enter"
```

### **Browse Files**
```
1. "open file explorer"
2. "type path"                 (navigate)
3. "double click"              (open files)
```

---

## 🆘 TROUBLESHOOTING

### **Jarvis not responding**
- Try wake word again: "Hey Max" or "Max"
- Enable "Always Listening" to skip wake word
- Check microphone is plugged in

### **No voice emotion detected**
- Make sure "Voice Emotion" is enabled in settings
- Speak more expressively
- Check microphone sensitivity

### **Camera shows emotion but lag**
- Normal - camera scans every 5 seconds
- Reduces CPU usage
- Disable if too distracting

### **App control not working**
- Make sure app name is correct
- Some apps may need alternative names
- Try "open file explorer" vs "open files"

### **Offline mode not responding**
- Enable in settings first
- Jarvis uses local knowledge base
- Not all queries may have answers

---

## 📊 STATUS INDICATORS

| Indicator | Meaning |
|-----------|---------|
| ● GREEN | Online & Connected |
| ● RED | Offline Mode Active |
| 😊 EMOJI | Face emotion detected |
| **LISTENING** | Ready for voice input |
| **PROCESSING** | Working on your request |

---

## 🎓 EXAMPLE SESSIONS

### **Session 1: Check Emotions**
```
You: "Hey Max, how are you?"
Max: "I'm doing great! I'm Max, your AI assistant."
You: "I'm so tired today" (sad voice tone)
Max: "I notice you sound tired... are you feeling okay?"
```

### **Session 2: App Automation**
```
You: "Open notepad"
Max: "Opened Notepad"
You: "Type this is a test"
Max: "Typed text"
You: "Press ctrl+s"
Max: "Saved file"
```

### **Session 3: Offline**
```
[Enable Offline Mode]
You: "What's my name?"
Max: "Your name is [from memory]"
[No internet used - instant response]
```

### **Session 4: Always Listen**
```
[Enable Always Listening]
You: "open calculator" (no wake word)
Max: "Calculator opened"
You: "type 100" (directly control app)
Max: "Typed value"
```

---

## 🔗 FILE STRUCTURE

Key files to know:
```
Main.py                    - Main application launcher
Frontend/GUI.py            - Visual interface
Backend/Chatbot.py         - Response generation
Backend/VoiceEmotion.py    - Tone detection
Backend/FaceEmotion.py     - Camera emotions
Backend/AppControl.py      - App automation
Frontend/Files/Settings.json - Your preferences
```

---

## 📞 SUPPORT

For technical details, see:
- **FINAL_REPORT.md** - Comprehensive documentation
- **IMPLEMENTATION_SUMMARY.md** - Feature breakdown
- **test_components.py** - Validation tests
- **test_features.py** - Feature tests

---

**Enjoy your upgraded Jarvis AI! 🚀**

*Last updated: 2024*
