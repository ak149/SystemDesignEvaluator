# 🏗️ System Design Evaluator

An AI system design interview partner. It reads the diagram you're drawing in **Excalidraw** in real time and gives feedback through natural conversation, so practice feels like a real interview instead of a checklist.

## ✨ Features

- **Live diagram reading**: pulls your Excalidraw canvas through the Chrome DevTools Protocol, so there's nothing to export or screenshot
- **Multi-agent evaluation**: separate HLD and LLD evaluator agents, coordinated by an orchestrator
- **Structured rubrics**: scoring criteria live in editable YAML (`rubrics/hld.yaml`, `rubrics/lld.yaml`)
- **Practice mode**: mock interviews on classic problems (URL shortener, rate limiter, news feed, distributed cache, ride sharing, notification system, file storage)
- **Adaptive weakness tracking**: remembers low-scoring areas across sessions and steers future practice toward them
- **Chat UI**: Streamlit app with saved past sessions

## 🧱 How it works

```
Streamlit chat UI  ──►  Interviewer agent (Gemini 2.5 Flash)
                              │
                              ├── reads diagram ──► Chrome DevTools Protocol ──► Excalidraw tab
                              ├── HLD evaluator ──┐
                              ├── LLD evaluator ──┴─► YAML rubrics ──► scored report
                              └── session store (SQLite) ──► weakness tracking
```

## 🚀 Getting started

**Prerequisites:** Python 3.10+, Google Chrome, and a [Gemini API key](https://aistudio.google.com).

```bash
git clone https://github.com/ak149/SystemDesignEvaluator.git
cd SystemDesignEvaluator

python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env             # then add your GEMINI_API_KEY
```

Launch Chrome with remote debugging enabled, then open [excalidraw.com](https://excalidraw.com) and start drawing:

```bash
chrome.exe --remote-debugging-port=9222 --remote-allow-origins=*
streamlit run main.py
```

On Windows, `setup.ps1` automates the environment setup and checks that Chrome DevTools is reachable.

## 📁 Project structure

```
agents/      interviewer, HLD/LLD evaluators, orchestrator, tool definitions
tools/       Chrome DevTools Protocol client for reading Excalidraw
memory/      SQLite-backed session and weakness store
rubrics/     YAML scoring rubrics
problems/    practice problem definitions (JSON)
main.py      Streamlit app
```

## 🛠️ Tech stack

Python · Streamlit · Google Gemini 2.5 Flash · Chrome DevTools Protocol · SQLite · YAML

## 📝 Notes

- Sessions are stored locally in `sessions.db` and never leave your machine.
- Add your own practice problems by dropping a JSON file into `problems/`.
