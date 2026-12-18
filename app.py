from flask import Flask, request, jsonify, render_template_string
import os

app = Flask(__name__)

# Howdies integration is intentionally not guessed.
# Add the real Howdies login + room-discovery endpoints here when provided.
HOWDIES_LOGIN_CONFIGURED = False

PAGE = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Howdies Audio Bot</title>
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;
background:radial-gradient(circle at 20% 10%,#263b68 0,#10182c 42%,#080d18 100%);
font-family:Arial,sans-serif;color:#f4f7ff;padding:20px}
.panel{width:min(100%,390px);padding:28px;border:1px solid #344568;border-radius:22px;
background:rgba(15,24,43,.94);box-shadow:0 22px 70px #0008}
.logo{font-size:12px;letter-spacing:4px;color:#8daeff;font-weight:bold}
h1{font-size:27px;margin:10px 0 7px}.sub{color:#9eacc8;font-size:13px;margin:0 0 25px}
label{display:block;font-size:12px;color:#c5d0e7;margin:0 0 8px}
input{width:100%;padding:14px 13px;border:1px solid #354665;border-radius:11px;
background:#0b1324;color:white;outline:none;font-size:15px;margin-bottom:17px}
input:focus{border-color:#83a5ff;box-shadow:0 0 0 3px #83a5ff20}
button{width:100%;border:0;border-radius:11px;padding:14px;background:linear-gradient(100deg,#527dff,#875dff);
color:white;font-weight:bold;font-size:14px;letter-spacing:1px;cursor:pointer}
button:disabled{opacity:.65;cursor:wait}
#status{margin-top:17px;padding:12px;border-radius:10px;background:#101d34;color:#b8c9e9;
font-size:13px;line-height:1.5;display:none;overflow-wrap:anywhere}
.note{font-size:11px;color:#7888a8;text-align:center;margin-top:17px;line-height:1.5}
</style>
</head>
<body>
<main class="panel">
  <div class="logo">HOWDIES • AUDIO</div>
  <h1>Bot Control</h1>
  <p class="sub">Enter your bot account details to start.</p>
  <form id="connectForm">
    <label for="bot_id">BOT ID</label>
    <input id="bot_id" name="bot_id" autocomplete="username" placeholder="Enter Bot ID" required>
    <label for="password">PASSWORD</label>
    <input id="password" name="password" type="password" autocomplete="current-password" placeholder="Enter password" required>
    <label for="room_name">ROOM NAME</label>
    <input id="room_name" name="room_name" autocomplete="off" placeholder="Enter room name" required>
    <button id="connectBtn" type="submit">CONNECT BOT</button>
  </form>
  <div id="status" role="status"></div>
  <p class="note">Room ID and login token are intended to be fetched automatically.<br>
  Credentials are sent only to this app's backend.</p>
</main>
<script>
const form=document.getElementById('connectForm');
const btn=document.getElementById('connectBtn');
const statusBox=document.getElementById('status');
form.addEventListener('submit',async e=>{
  e.preventDefault();
  btn.disabled=true;btn.textContent='CONNECTING…';
  statusBox.style.display='block';statusBox.textContent='Checking bot connection…';
  try{
    const response=await fetch('/api/connect',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({bot_id:form.bot_id.value.trim(),password:form.password.value,room_name:form.room_name.value.trim()})
    });
    const data=await response.json();
    statusBox.textContent=data.message||'Request completed.';
  }catch(err){statusBox.textContent='Could not contact the app. Please try again.';}
  finally{btn.disabled=false;btn.textContent='CONNECT BOT';form.password.value='';}
});
</script>
</body>
</html>
"""

@app.get("/")
def home():
    return render_template_string(PAGE)

@app.post("/api/connect")
def connect():
    data = request.get_json(silent=True) or {}
    bot_id = str(data.get("bot_id", "")).strip()
    password = str(data.get("password", ""))
    room_name = str(data.get("room_name", "")).strip()

    if not bot_id or not password or not room_name:
        return jsonify(ok=False, message="Bot ID, password aur room name teeno enter karo."), 400

    # Do not log or store the supplied password.
    if not HOWDIES_LOGIN_CONFIGURED:
        return jsonify(
            ok=False,
            message=("Panel ready hai, lekin Howdies automatic login abhi connect nahi hai. "
                     "Available protocol document mein login endpoint, token method aur "
                     "automatic room lookup/join method nahi diye gaye. Room name panel se backend ko "
                     "bheja ja raha hai, lekin actual Howdies login aur room join tabhi chalega "
                     "jab unka real API/WebSocket method milega.")
        ), 501

    return jsonify(ok=False, message="Howdies adapter abhi implement nahi hua."), 501

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
  
