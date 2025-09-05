# first-livekit-agent

Build and deploy your voice agent

This repository contains the code for building and deploying an AI voice agent using the LiveKit Agents 1.0 framework,
integrated with Twilio for phone calls

The project demonstrates how to create a complete voice agent pipeline featuring Speech-to-Text (STT), Language Model (
LLM), Text-to-Speech (TTS), Voice Activity Detection (VAD), Turn Taking, and Noise Reduction.

## Features

* **LiveKit Agents 1.0:** Core pipeline for the AI voice agent.
* **Twilio Integration:** Handle both inbound and outbound phone calls.
* **Tool Use:** Example implementation of giving the agent access to external tools (e.g., a weather tool).
* **Automated Twilio Setup:** A Python script (`setup_twilio_livekit.py`) to simplify Twilio SIP trunk configuration.
* **Customizable Components:** Easily swap out STT, LLM, and TTS models.

## Architecture Overview

We run two application paths:

1) **Inbound Agent (calls into us)**  
   - Entry: `agent.py`  
   - Use case: Twilio receives a call → LiveKit room → Agent answers and handles the call.  
   - You configure Twilio + SIP trunk and run the agent to **receive** calls.

2) **Outbound Agent (we call others)**  
   - **Pub/Sub app** (event → dispatch): Listens to a GCP Pub/Sub subscription for events like  
     `{"loadId": "...", "phone": "+1..."}` and creates a **LiveKit Agent Dispatch** with that metadata.
   - **Worker app** (dispatch → call): Registers with LiveKit under a specific `agent_name` and executes jobs by dialing
     the `phone_number` from dispatch metadata via SIP and running the conversation.

The Pub/Sub app and Worker app communicate **indirectly** via LiveKit’s Agent Dispatch queue (no direct network calls
between them). Jobs are routed to workers **by `agent_name`**.

---

## Prerequisites

- **LiveKit Cloud**: API Key and Secret.
- **Twilio**: Account SID, Auth Token, and an active voice-capable phone number (for inbound & SIP).
- **AI Service Providers**: API keys for your chosen STT, LLM, and TTS models (e.g., Deepgram, Cartesia, OpenAI, etc.).
- **(Outbound only)** GCP project with Pub/Sub enabled.

---

## Getting Started

1. **Clone the Repository:**
   ```bash
   git clone <repository_url>
   cd <repository_name>
   ```

2. **Install Dependencies:**
   ```bash
   pip3 install -r requirements.txt
   ```

3. **Gather Credentials:**
   Collect all the API keys and credentials listed in the Prerequisites section. Store them securely (e.g., in
   environment variables).

4. **Configure AWS S3:**
   Update the AWS S3 configuration in `agent.py` (or use environment variables if preferred) with your AWS region and S3
   bucket name.

5. **Run Twilio/LiveKit Setup Script:**
   This script configures Twilio to work with LiveKit. You will be prompted to enter details:
   ```bash
   python3 setup_twilio_livekit.py
   ```
   Provide a base name for resources, your Twilio phone number (e.g., `+44...`), a username for SIP authentication, and
   a strong password (minimum 12 characters, including mixed case, numbers, and symbols). You will also need your
   LiveKit SIP URI from the LiveKit Cloud dashboard (Settings -> Project).

6. **Update Agent Code:**
   After running the setup script, it will output a LiveKit outbound SIP trunk ID. Copy this value.
   Open `agent.py`, find the `create_SIP_participant` call, and replace the placeholder SIP trunk ID with the one
   provided by the script.
   Also, ensure the agent name defined in `agent.py` matches the name you used when running `setup_twilio_livekit.py`.

7. **Configure Agent Models/Prompt:**
   In `agent.py`, update the code to use your preferred STT, LLM, and TTS models by providing their respective API keys
   and model names. Customize the agent's system prompt/instructions within the `Assistant` class.

## Running Inbound Agent

To start the agent and have it listen for calls:

```bash
python3 agent.py dev
```
---

## Outbound Calling (Pub/Sub → LiveKit Worker)
**What it is:**    A small Pub/Sub app turns events like { "loadId", "phone" } into LiveKit Agent Dispatches. A separate worker registers with the same agent_name, receives the job, dials via SIP, and runs the conversation.

### Flow
```commandline
[GCP Pub/Sub event] → Pub/Sub app → create_dispatch(agent_name, room, metadata)
                                 ↓
                          LiveKit dispatch queue (routes by agent_name)
                                 ↓
                         Worker (agent_name match) → dial via SIP → talk

```

### Run locally

```commandline
1. Start Pub/Sub app
python3 src/consumers/pubsub_runner.py

2. Start LiveKit worker
python3 main_worker.py

3. Publish a test outbound event
gcloud pubsub topics publish <your-topic> \
  --message='{"loadId":"test-123","phone":"+15555550123"}'
```

### Minimum env vars

Shared: `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_AGENT_NAME={outbound-caller} `

Pub/Sub app: `GCP_PROJECT_ID`, `GCP_SUBSCRIPTION_ID_TASK_EVENTS (+ your other subs)`

Worker: `SIP_TRUNK_ID`

➡️ Full guide: see docs/outbound-agent.md