# ⏱️ CommitCatcher — Real-Time Promise & Goal Detector

> **"Don't just record meetings. Catch commitments & track life goals in real-time."**

**Built for the Omi AI Hackathon — Bengaluru 2026**

![Python](https://img.shields.io/badge/Python-3.12+-blue?logo=python)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-green?logo=fastapi)
![Omi](https://img.shields.io/badge/Omi-AI%20Wearable-purple)
![Gemini](https://img.shields.io/badge/Google-Gemini%201.5%20Flash-orange?logo=google-gemini)

---

## 🎯 What It Does

Most AI apps just transcribe. **CommitCatcher listens for intent.**

As you speak into your Omi wearable, it instantly detects:

### 1. 🔔 Commitments (The "Business" Side)
- **Promises**: "I'll send the report by 5 PM"
- **Decisions**: "We've decided to launch on Monday"
- **Tasks**: "John needs to fix the login bug"
- **Blockers**: "I'm stuck waiting for API access"

### 2. 🎯 Life Goals (The "Personal" Side)
- **Fitness**: "I went for a run this morning" → *Insight: "Consistent running boosts energy!"*
- **Food**: "I ate panipuri for lunch" → *Insight: "Tracking meals helps with health goals."*
- **Work/Study**: Matches speech to your career & learning goals.

---

## 🏗️ Architecture Flowchart

```mermaid
graph TD
    user[🗣️ You Speak] -->|Audio| omi_app[📱 Omi App]
    omi_app -->|Transcribe| omi_cloud[☁️ Omi Cloud]
    omi_cloud -->|Webhook POST /webhook/realtime| server[💻 CommitCatcher Server]
    
    subgraph "⚡ Real-Time Processing"
    server -->|Transcript Segment| gemini{🤖 Gemini 1.5 Flash}
    gemini -->|Analyze Context| detector[🔍 Detection Engine]
    
    detector -->|Commitment?| commit[🔔 Promise / ⚖️ Decision]
    detector -->|Goal Match?| goal[🎯 Goal Insight]
    end
    
    commit -->|SSE Event| dashboard[🖥️ Live Dashboard]
    goal -->|SSE Event| dashboard
    
    commit -->|Webhook Response| notification[📲 Omi App Notification]
    goal -->|Webhook Response| notification
    
    style gemini fill:#f9f,stroke:#333,stroke-width:2px
    style dashboard fill:#bbf,stroke:#333,stroke-width:2px
    style notification fill:#bfb,stroke:#333,stroke-width:2px
```

---

## 🚀 Key Features

- **⚡ Real-Time Detection**: < 1 second latency from speech to dashboard.
- **🧠 Goal-Aware AI**: Knows if you're talking about fitness, food, work, or family.
- **📲 Two-Way Communication**: Sends notifications **back to your Omi app** with insights.
- **📊 Smart Dashboard**:
  - Live animated feed (glassmorphism UI)
  - Confidence scores (e.g., "95% confident this is a promise")
  - Session history & export

---

## 🛠️ Quick Start

### 1. Install
```bash
# Clone & Enter
git clone https://github.com/yourusername/commitcatcher.git
cd commitcatcher

# Setup Env
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Keys
Create a `.env` file:
```bash
GEMINI_API_KEY=your_google_gemini_key  # Get free from aistudio.google.com
```

### 3. Run Server
```bash
python main.py
# Dashboard running at http://localhost:8000
```

### 4. Connect Omi
Expose your local server:
```bash
ngrok http 8000
```
Update your Omi App Developer Settings:
- **Real-Time Transcript Webhook**: `https://your-ngrok-url.ngrok-free.dev/webhook/realtime`

---

## 🧪 Demo Script (Guaranteed to Work)

Speak these exact phrases to test the detection:

| Phrase to Say | Result |
|---------------|--------|
| *"I went for a **run** this morning"* | 🏃 **Fitness Goal** (Purple Card) |
| *"I ate **panipuri** for lunch"* | 🥗 **Food Tracking** (Purple Card) |
| *"I **promise** to finish the code by tonight"* | 🔔 **Promise** (Yellow Card) + 📲 Notification |
| *"I have a **meeting** about the **project**"* | 💼 **Work Goal** (Purple Card) |

---

## 📁 Project Structure

```
├── main.py                    # FastAPI server (Webhooks + SSE)
├── services/
│   ├── realtime_detector.py   # Gemini AI + Keyword Fallback Engine
│   └── ...
├── static/
│   ├── index.html             # Dashboard UI
│   ├── style.css              # Glassmorphism Styling
│   └── app.js                 # Frontend Logic
├── data/                      # Local JSON Session Storage
└── requirements.txt           # Python Dependencies
```

---

*Made with ❤️ for the Omi AI Hackathon, Bengaluru 2026*
