
from flask import Flask, request, jsonify, render_template_string
import requests
import os
import threading
import re

app = Flask(__name__)

HOWDIES_LOGIN = "https://api.howdies.app/api/login"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

GROQ_MODEL = os.environ.get(
    "GROQ_MODEL",
    "openai/gpt-oss-120b"
)

# Master Yasin's Howdies user ID from your logs
MASTER_USER_ID = "9736507"

MEMORY = {}
MEMORY_LOCK = threading.Lock()
LAST_REPLY = {}
SEEN_MESSAGES = set()
SEEN_LOCK = threading.Lock()

HTML = r"""
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Howdies AI Bot</title>

<style>
body {
    background:#10131b;
    color:white;
    font-family:Arial,sans-serif;
    padding:18px;
}
.panel {
    max-width:520px;
    margin:auto;
    background:#1b2030;
    padding:20px;
    border-radius:15px;
}
h2 { color:#65d6ff; }

input,button {
    width:100%;
    box-sizing:border-box;
    padding:13px;
    margin:7px 0;
    border:0;
    border-radius:8px;
}
input {
    background:#292f40;
    color:white;
}
button {
    background:#168dcc;
    color:white;
    font-weight:bold;
}
.stop { background:#b94343; }

.logs {
    background:#090c12;
    padding:12px;
    height:300px;
    overflow:auto;
    white-space:pre-wrap;
    overflow-wrap:anywhere;
    font-size:12px;
    border-radius:8px;
}
.actions {
    display:flex;
    gap:8px;
}
.actions button { flex:1; }
.note {
    color:#aeb8ca;
    font-size:12px;
}
</style>
</head>

<body>
<div class="panel">

<h2>HOWDIES • AI BOT</h2>
<p>Funny AI Chat + AudioRoom</p>

<input id="username" placeholder="BOT ID">
<input id="password" type="password" placeholder="PASSWORD">
<input id="room" placeholder="ROOM NAME">
<input id="roomPassword" type="password" placeholder="ROOM PASSWORD">

<button onclick="connectBot()">CONNECT BOT</button>
<button class="stop" onclick="stopBot()">STOP BOT</button>

<p class="note">
Bot replies when mentioned. Master Yasin is also recognized.
</p>

<h3>Live Logs</h3>

<div class="actions">
<button onclick="copyLogs()">COPY</button>
<button onclick="clearLogs()">CLEAR</button>
</div>

<button onclick="downloadLogs()">DOWNLOAD LOGS</button>

<div id="logs" class="logs"></div>

</div>

<script>
let ws = null;
let active = false;
let savedLogs = [];
let generatedId = null;
let roomId = null;
let receivedMessages = [];

let replying = false;
let recentKeys = new Set();
let lastSentAt = 0;

const MASTER_ID = "9736507";

function log(message) {
    const line =
        "[" + new Date().toLocaleTimeString() + "] " + message;

    savedLogs.push(line);

    const box = document.getElementById("logs");
    box.textContent += line + "\n";
    box.scrollTop = box.scrollHeight;
}

function clearLogs() {
    savedLogs = [];
    document.getElementById("logs").textContent = "";
}

function downloadLogs() {
    const blob = new Blob(
        [savedLogs.join("\n")],
        {type:"text/plain;charset=utf-8"}
    );

    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");

    a.href = url;
    a.download = "howdies-bot-logs.txt";

    document.body.appendChild(a);
    a.click();
    a.remove();

    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function copyLogs() {
    try {
        await navigator.clipboard.writeText(savedLogs.join("\n"));
        log("Logs copied.");
    } catch(e) {
        log("Copy failed.");
    }
}

function send(data) {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
        log("WebSocket is not connected.");
        return false;
    }

    ws.send(JSON.stringify(data));

    // Never print passwords or tokens in logs.
    const safeData = {...data};

    if (safeData.password) {
        safeData.password = "[HIDDEN]";
    }

    log("SEND: " + JSON.stringify(safeData));

    return true;
}

function waitForMessage(test, timeout=15000) {
    return new Promise((resolve, reject) => {
        const start = Date.now();

        const timer = setInterval(() => {
            const index = receivedMessages.findIndex(test);

            if (index >= 0) {
                const msg = receivedMessages.splice(index, 1)[0];
                clearInterval(timer);
                resolve(msg);

            } else if (Date.now() - start > timeout) {
                clearInterval(timer);
                reject(new Error("Server response timeout"));
            }
        }, 100);
    });
}

function openSocket(token) {
    return new Promise((resolve, reject) => {

        ws = new WebSocket(
            "wss://app.howdies.app/howdies?token=" +
            encodeURIComponent(token)
        );

        const timeout = setTimeout(() => {
            reject(new Error("WebSocket connection timeout"));
        }, 15000);

        ws.onopen = () => {
            clearTimeout(timeout);
            log("WebSocket connected.");
            resolve();
        };

        ws.onmessage = event => {
            let data;

            try {
                data = JSON.parse(event.data);
            } catch(e) {
                log("Received non-JSON message.");
                return;
            }

            receivedMessages.push(data);

            if (data.handler === "gifts") {
                log("RECEIVED: gifts update.");
            } else {
                log("RECEIVED: " + JSON.stringify(data));
            }

            handleIncoming(data);
        };

        ws.onerror = () => {
            log("WebSocket error.");
        };

        ws.onclose = () => {
            log("WebSocket disconnected.");
            active = false;
        };
    });
}

function shouldReply(message) {

    const botName =
        document.getElementById("username").value.trim();

    const senderId = String(message.userid || "");
    const text = String(message.text || "");

    // Master Yasin can talk without mentioning bot.
    if (senderId === MASTER_ID) {
        return true;
    }

    // Other users must mention the bot's login username.
    if (!botName) return false;

    return text.toLowerCase().includes(botName.toLowerCase());
}

async function handleIncoming(data) {

    // Exact incoming handler confirmed from your logs.
    if (data.handler !== "chatroommessage") return;

    if (!active || !roomId || replying) return;

    const message = {
        roomid: String(data.roomid || ""),
        userid: String(data.userid || ""),
        username: String(data.username || "friend"),
        text: String(data.text || "").trim(),
        id: String(data.id || "")
    };

    if (message.roomid !== String(roomId)) return;
    if (!message.text || message.text.length > 1500) return;

    // Ignore bot's own messages.
    if (message.userid === String(generatedId)) return;

    if (!shouldReply(message)) return;

    // Prevent duplicate message replies.
    const key = message.id ||
        message.userid + "|" + message.text;

    if (recentKeys.has(key)) return;

    recentKeys.add(key);

    if (recentKeys.size > 300) {
        recentKeys = new Set(
            Array.from(recentKeys).slice(-150)
        );
    }

    // Small delay between replies.
    if (Date.now() - lastSentAt < 1800) return;

    replying = true;

    try {

        log(
            "CHAT: " +
            message.username +
            ": " +
            message.text
        );

        const response = await fetch("/api/ai-reply", {
            method:"POST",

            headers:{
                "Content-Type":"application/json"
            },

            body:JSON.stringify({
                roomId:message.roomid,
                senderId:message.userid,
                senderName:message.username,

                // The login username becomes the AI's name.
                botName:
                    document.getElementById("username").value.trim(),

                text:message.text
            })
        });

        const result = await response.json();

        if (!response.ok || !result.reply) {
            throw new Error(result.error || "AI reply failed");
        }

        if (!active) return;

        const reply = String(result.reply).trim().slice(0, 500);

        if (!reply) return;

        const sent = send({
            handler:"chatroommessage",
            id:String(generatedId),
            type:"text",
            roomid:String(roomId),
            text:reply,
            url:"",
            length:String(reply.length)
        });

        if (sent) {
            lastSentAt = Date.now();
            log("AI REPLY: " + reply);
        }

    } catch(error) {
        log("AI ERROR: " + error.message);

    } finally {
        replying = false;
    }
}

async function connectBot() {

    if (active) {
        log("Bot is already running.");
        return;
    }

    const username =
        document.getElementById("username").value.trim();

    const password =
        document.getElementById("password").value;

    const room =
        document.getElementById("room").value.trim();

    const roomPassword =
        document.getElementById("roomPassword").value;

    if (!username || !password || !room) {
        log("Enter Bot ID, password and room name.");
        return;
    }

    active = true;
    receivedMessages = [];
    roomId = null;
    recentKeys = new Set();

    try {

        log("STEP 1: Requesting Howdies token.");

        const response = await fetch("/api/token", {
            method:"POST",

            headers:{
                "Content-Type":"application/json"
            },

            body:JSON.stringify({
                username:username,
                password:password
            })
        });

        const result = await response.json();

        if (!response.ok || result.error !== 0 || !result.token) {
            throw new Error(
                result.message || "Token generation failed."
            );
        }

        generatedId = result.id;

        log("Token generated. Account ID: " + generatedId);

        log("STEP 2: Connecting WebSocket.");

        await openSocket(result.token);

        log("STEP 3: Sending login.");

        send({
            handler:"login",
            username:username,
            password:password
        });

        const login = await waitForMessage(
            m => m.handler === "login"
        );

        if (login.status !== "success") {
            throw new Error("Howdies login failed.");
        }

        log("Login successful.");

        await new Promise(resolve => setTimeout(resolve, 1000));

        log("STEP 4: Joining chatroom.");

        send({
            handler:"joinchatroom",
            id:String(generatedId),
            name:room,
            roomPassword:roomPassword
        });

        const joined = await waitForMessage(
            m => m.handler === "joinchatroom"
        );

        if (Number(joined.error) !== 0) {
            throw new Error("Chatroom join failed.");
        }

        roomId =
            joined.roomid ||
            joined.roomId ||
            joined.id ||
            (joined.data &&
                (joined.data.roomid || joined.data.roomId));

        if (!roomId) {
            throw new Error("Room ID not found.");
        }

        log("Chatroom joined. Room ID: " + roomId);

        log("STEP 5: Joining AudioRoom.");

        send({
            handler:"audioroom",
            action:"join",
            roomId:String(roomId)
        });

        log("AI chat is ready.");
        log("Bot name: " + username);
        log("Master Yasin ID: " + MASTER_ID);

    } catch(error) {

        log("ERROR: " + error.message);

        active = false;

        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.close();
        }
    }
}

function stopBot() {

    active = false;
    replying = false;

    if (ws && ws.readyState === WebSocket.OPEN) {

        if (roomId) {
            send({
                handler:"leavechatroom",
                id:String(generatedId),
                roomid:String(roomId)
            });
        }

        ws.close();
    }

    log("Bot stopped.");
}
</script>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/api/token", methods=["POST"])
def token():

    data = request.get_json(silent=True) or {}

    username = data.get("username", "")
    password = data.get("password", "")

    if not username or not password:
        return jsonify({
            "error": 1,
            "message": "Username and password required"
        }), 400

    try:

        response = requests.post(
            HOWDIES_LOGIN,
            json={
                "username": username,
                "password": password
            },
            timeout=20
        )

        try:
            result = response.json()
        except ValueError:
            return jsonify({
                "error": 1,
                "message": "Invalid JSON from Howdies API"
            }), 502

        if response.status_code != 200:
            return jsonify({
                "error": 1,
                "message": "Howdies token API HTTP " +
                str(response.status_code)
            }), 502

        return jsonify(result), 200

    except requests.RequestException as e:

        return jsonify({
            "error": str(e)
        }), 502


@app.route("/api/ai-reply", methods=["POST"])
def ai_reply():

    api_key = os.environ.get("GROQ_API_KEY", "").strip()

    if not api_key:
        return jsonify({
            "error": "GROQ_API_KEY missing in Render Environment"
        }), 503

    data = request.get_json(silent=True) or {}

    text_in = str(data.get("text", "")).strip()
    room_id = str(data.get("roomId", "room"))
    sender_id = str(data.get("senderId", "unknown"))
    sender_name = str(data.get("senderName", "friend"))[:80]
    bot_name = str(data.get("botName", "")).strip()[:80]

    if not bot_name:
        bot_name = "Unknown"

    if not text_in:
        return jsonify({"error": "Empty message"}), 400

    text_in = text_in[:1500]

    memory_key = room_id + ":" + sender_id

    with MEMORY_LOCK:

        history = MEMORY.get(memory_key, [])

        messages = [
            {
                "role":"system",
                "content":(
                    f"Your name is {bot_name}. "
                    f"If someone asks your name, say {bot_name}. "
                    "You are a funny, witty, playful girl in a Howdies chatroom. "
                    "Your master is Yasin, Howdies user ID 9736507. "
                    "Recognize him and treat him with friendly respect. "
                    "Never confuse your name with your master's name. "
                    "Reply in the same language and style as the latest message. "
                    "Understand Hinglish, Hindi, Urdu, English, Arabic, Somali "
                    "and other languages. "
                    "Keep replies short, usually one sentence and under 18 words. "
                    "Use clever teasing, light jokes and natural comebacks. "
                    "Light flirting is okay only when invited. "
                    "Never be pushy, explicit or harsh. "
                    "Do not sound like a customer support bot. "
                    "Do not repeat catchphrases. "
                    "Answer the actual message directly."
                )
            }
        ] + history[-10:] + [
            {
                "role":"user",
                "content":f"{sender_name}: {text_in}"
            }
        ]

    try:

        response = requests.post(
            GROQ_URL,

            headers={
                "Authorization":"Bearer " + api_key,
                "Content-Type":"application/json"
            },

            json={
                "model":GROQ_MODEL,
                "messages":messages,
                "temperature":0.85,
                "max_tokens":90
            },

            timeout=35
        )

        if response.status_code != 200:

            try:
                detail = response.json().get(
                    "error", {}
                ).get("message", response.text[:300])

            except Exception:
                detail = response.text[:300]

            return jsonify({
                "error":"Groq API: " + str(detail)
            }), 502

        result = response.json()

        reply = result["choices"][0]["message"]["content"].strip()

        if not reply:
            return jsonify({
                "error":"Groq returned empty reply"
            }), 502

        with MEMORY_LOCK:

            updated = MEMORY.get(memory_key, [])

            updated.extend([
                {
                    "role":"user",
                    "content":f"{sender_name}: {text_in}"
                },
                {
                    "role":"assistant",
                    "content":reply
                }
            ])

            MEMORY[memory_key] = updated[-10:]

        return jsonify({
            "reply":reply
        })

    except requests.RequestException as e:

        return jsonify({
            "error":"Groq connection failed: " + str(e)
        }), 502

    except (KeyError, IndexError, TypeError, ValueError):

        return jsonify({
            "error":"Unexpected Groq response"
        }), 502


if __name__ == "__main__":

    port = int(os.environ.get("PORT", 5000))

    app.run(
        host="0.0.0.0",
        port=port
    )
