
from flask import Flask, request, jsonify, render_template_string
import requests
import os

app = Flask(__name__)

HOWDIES_LOGIN = "https://api.howdies.app/api/login"

HTML = r"""
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Howdies Audio Bot</title>
<style>
body {
    background:#10131b;
    color:#fff;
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
input { background:#292f40;color:white; }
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
</style>
</head>
<body>
<div class="panel">
<h2>HOWDIES • AUDIO</h2>
<p>Bot Control Panel</p>

<input id="username" placeholder="BOT ID">
<input id="password" type="password" placeholder="PASSWORD">
<input id="room" placeholder="ROOM NAME">
<input id="roomPassword" type="password" placeholder="ROOM PASSWORD">

<button onclick="connectBot()">CONNECT BOT</button>
<button class="stop" onclick="stopBot()">STOP BOT</button>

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

function log(message) {
    const line = "[" + new Date().toLocaleTimeString() + "] " + message;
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
    a.download = "howdies-bot-logs-" +
        new Date().toISOString().replace(/[:.]/g,"-") + ".txt";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    log("Log file download requested.");
}

async function copyLogs() {
    try {
        await navigator.clipboard.writeText(savedLogs.join("\n"));
        log("Logs copied.");
    } catch(e) {
        log("Copy failed. Use DOWNLOAD LOGS instead.");
    }
}

function send(data) {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
        log("WebSocket is not connected.");
        return;
    }
    const message = JSON.stringify(data);
    ws.send(message);
    log("SEND: " + message);
}

function waitForMessage(test, timeout=15000) {
    return new Promise((resolve,reject) => {
        const start = Date.now();
        const timer = setInterval(() => {
            const index = receivedMessages.findIndex(test);
            if (index >= 0) {
                const msg = receivedMessages.splice(index,1)[0];
                clearInterval(timer);
                resolve(msg);
            } else if (Date.now() - start > timeout) {
                clearInterval(timer);
                reject(new Error("Server response timeout"));
            }
        },100);
    });
}

function openSocket(token) {
    return new Promise((resolve,reject) => {
        ws = new WebSocket(
            "wss://app.howdies.app/howdies?token=" +
            encodeURIComponent(token)
        );

        const timeout = setTimeout(() => {
            reject(new Error("WebSocket connection timeout"));
        },15000);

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

            // Avoid dumping huge gift arrays and sensitive data.
            if (data.handler === "gifts") {
                log("RECEIVED: gifts update.");
            } else {
                log("RECEIVED: " + JSON.stringify(data));
            }
        };

        ws.onerror = () => log("WebSocket error.");
        ws.onclose = () => log("WebSocket disconnected.");
    });
}

async function connectBot() {
    if (active) {
        log("Bot is already running.");
        return;
    }

    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;
    const room = document.getElementById("room").value.trim();
    const roomPassword = document.getElementById("roomPassword").value;

    if (!username || !password || !room) {
        log("Enter Bot ID, password and room name.");
        return;
    }

    active = true;
    receivedMessages = [];
    roomId = null;

    try {
        log("STEP 1: Requesting fresh Howdies token.");

        const response = await fetch("/api/token", {
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify({username,password})
        });

        const result = await response.json();

        if (!response.ok || result.error !== 0 || !result.token) {
            throw new Error(result.message || "Token generation failed.");
        }

        const token = result.token;
        generatedId = result.id;

        log("Fresh token generated successfully.");
        log("Generated account ID: " + generatedId);

        log("STEP 2: Connecting with generated token.");
        await openSocket(token);

        log("STEP 3: Sending WebSocket login.");
        send({
            handler:"login",
            username:username,
            password:password
        });

        const login = await waitForMessage(m =>
            m.handler === "login"
        );

        if (login.status !== "success") {
            throw new Error("Howdies login was not successful.");
        }

        log("Login successful. Waiting exactly 1 second.");

        await new Promise(resolve => setTimeout(resolve,1000));

        log("STEP 4: Joining chatroom.");

        send({
            handler:"joinchatroom",
            id:String(generatedId),
            name:room,
            roomPassword:roomPassword
        });

        const joined = await waitForMessage(m =>
            m.handler === "joinchatroom"
        );

        log("Chatroom response: " + JSON.stringify(joined));

        roomId = joined.roomid || joined.roomId ||
                 joined.id || (joined.data &&
                 (joined.data.roomid || joined.data.roomId));

        if (!roomId) {
            throw new Error("Chatroom response received but room ID not found.");
        }

        log("Chatroom joined. Room ID: " + roomId);
        log("STEP 5: Sending AudioRoom join request.");

        send({
            handler:"audioroom",
            action:"join",
            roomId:String(roomId)
        });

        log("AudioRoom join request sent.");
        log("Waiting for AudioRoom response.");

    } catch(error) {
        log("ERROR: " + error.message);
        active = false;
    }
}

function stopBot() {
    active = false;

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

        result = response.json()

        if response.status_code != 200:
            return jsonify({
                "error": 1,
                "message": "Howdies token API HTTP " +
                           str(response.status_code)
            }), 502

        return jsonify(result), 200

    except requests.RequestException as e:
        return jsonify({
            "error": 1,
            "message": str(e)
        }), 502
    except ValueError:
        return jsonify({
            "error": 1,
            "message": "Invalid JSON from Howdies API"
        }), 502

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
    
