
from flask import Flask, request, jsonify, render_template_string
import requests
import os

app = Flask(__name__)

LOGIN_URL = "https://api.howdies.app/api/login"
WS_URL = "wss://app.howdies.app/howdies?token="

PAGE = r"""
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Howdies Audio Bot</title>
<style>
*{box-sizing:border-box}
body{
 margin:0;min-height:100vh;display:grid;place-items:center;
 padding:18px;background:radial-gradient(circle at top,#263b68,#080d18);
 font-family:Arial;color:#fff
}
.panel{
 width:min(100%,410px);padding:27px;border-radius:22px;
 background:#101a30;border:1px solid #344568;
 box-shadow:0 22px 70px #0008
}
.logo{font-size:12px;letter-spacing:4px;color:#8daeff;font-weight:bold}
h1{font-size:27px;margin:12px 0 7px}
.sub{font-size:13px;color:#9eacc8;margin-bottom:24px}
label{display:block;font-size:12px;color:#c5d0e7;margin-bottom:8px}
input{
 width:100%;padding:14px;margin-bottom:17px;
 border:1px solid #354665;border-radius:11px;
 background:#0b1324;color:white;font-size:15px;outline:none
}
input:focus{border-color:#83a5ff}
button{
 width:100%;padding:14px;border:0;border-radius:11px;
 background:linear-gradient(100deg,#527dff,#875dff);
 color:white;font-weight:bold;letter-spacing:1px
}
button:disabled{opacity:.6}
#status{
 display:none;margin-top:17px;padding:13px;border-radius:10px;
 background:#101d34;color:#c6d6f5;font-size:13px;line-height:1.6;
 overflow-wrap:anywhere
}
</style>
</head>
<body>
<main class="panel">
 <div class="logo">HOWDIES • AUDIO</div>
 <h1>Bot Control</h1>
 <p class="sub">Connect your bot to a live audio room.</p>

 <form id="form">
  <label>BOT ID</label>
  <input id="bot" placeholder="Enter Bot ID" required>

  <label>PASSWORD</label>
  <input id="pass" type="password" placeholder="Enter password" required>

  <label>ROOM NAME</label>
  <input id="room" placeholder="Enter room name" required>

  <label>ROOM PASSWORD (OPTIONAL)</label>
  <input id="roompass" type="password" placeholder="Room password">

  <button id="connect">CONNECT BOT</button>
 </form>

 <div id="status"></div>
</main>

<script>
const form=document.getElementById("form");
const btn=document.getElementById("connect");
const statusBox=document.getElementById("status");

function show(message){
 statusBox.style.display="block";
 statusBox.textContent=message;
}

form.addEventListener("submit",async e=>{
 e.preventDefault();

 btn.disabled=true;
 btn.textContent="CONNECTING...";
 show("Connecting to Howdies...");

 try{
  const response=await fetch("/api/login",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({
    username:document.getElementById("bot").value.trim(),
    password:document.getElementById("pass").value
   })
  });

  const data=await response.json();

  if(!response.ok || !data.ok){
   throw new Error(data.message || "Login failed");
  }

  if(!data.token){
   throw new Error("Login response mein token nahi mila.");
  }

  show("Login successful. WebSocket connection is being started.");

  const ws=new WebSocket(
   "wss://app.howdies.app/howdies?token="+
   encodeURIComponent(data.token)
  );

  ws.onopen=()=>{
   ws.send(JSON.stringify({
    handler:"login",
    username:document.getElementById("bot").value.trim(),
    password:document.getElementById("pass").value
   }));

   show("WebSocket connected. Authenticating bot...");
  };

  ws.onmessage=event=>{
   let msg;

   try{msg=JSON.parse(event.data)}
   catch(e){return}

   console.log("Howdies response:",msg);

   if(msg.error || msg.success===false){
    show("Howdies error: "+(msg.message || msg.error || "Request failed"));
    return;
   }

   const generatedId=
    data.generated_id ||
    data.user_id ||
    msg.id ||
    msg.userId;

   if(!window.roomRequestSent && generatedId &&
      (msg.handler==="login" ||
       msg.type==="login-success" ||
       msg.handler==="login-success")){

    window.roomRequestSent=true;

    ws.send(JSON.stringify({
     handler:"joinchatroom",
     id:generatedId,
     name:document.getElementById("room").value.trim(),
     roomPassword:document.getElementById("roompass").value
    }));

    show("Login confirmed. Requesting room...");
   }

   if(msg.handler==="joinchatroom" ||
      msg.type==="joinchatroom-success" ||
      msg.type==="room-joined"){

    const roomId=
     msg.roomid ||
     msg.roomId ||
     msg.data?.roomid ||
     msg.data?.roomId;

    if(roomId){
     show("Chatroom joined. Room ID: "+roomId+
          ". Audio-room connection is the next step.");
    }else{
     show("Room response received. Room ID field was not identified. Check browser console.");
    }
   }

   if(msg.handler==="audioroom" && msg.type==="error"){
    show("Audio error: "+(msg.data?.message || "Unknown error"));
   }
  };

  ws.onerror=()=>{
   show("WebSocket connection error.");
   btn.disabled=false;
   btn.textContent="CONNECT BOT";
  };

  ws.onclose=()=>{
   btn.disabled=false;
   btn.textContent="CONNECT BOT";
  };

  document.getElementById("pass").value="";

 }catch(error){
  show(error.message);
  btn.disabled=false;
  btn.textContent="CONNECT BOT";
 }
});
</script>
</main>
</body>
</html>
"""

@app.get("/")
def home():
    return render_template_string(PAGE)


@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}

    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    if not username or not password:
        return jsonify(
            ok=False,
            message="Bot ID aur password enter karo."
        ), 400

    try:
        response = requests.post(
            LOGIN_URL,
            json={
                "username": username,
                "password": password
            },
            timeout=20
        )

        try:
            result = response.json()
        except ValueError:
            return jsonify(
                ok=False,
                message="Howdies API ne JSON response nahi diya."
            ), 502

        if not response.ok:
            return jsonify(
                ok=False,
                message=result.get("message", "Howdies login failed.")
            ), 401

        def find_value(obj, keys):
            if isinstance(obj, dict):
                for key in keys:
                    if obj.get(key) not in (None, ""):
                        return obj[key]

                for value in obj.values():
                    found = find_value(value, keys)
                    if found not in (None, ""):
                        return found

            return None

        token = find_value(
            result,
            ["token", "accessToken", "access_token", "authToken"]
        )

        generated_id = find_value(
            result,
            ["id", "userId", "userID", "generatedId"]
        )

        if not token:
            return jsonify(
                ok=False,
                message="Login hua, lekin token response field nahi mila. API response format check karna hoga."
            ), 502

        return jsonify(
            ok=True,
            token=token,
            generated_id=generated_id
        )

    except requests.RequestException:
        return jsonify(
            ok=False,
            message="Howdies API se connection nahi ho saka."
        ), 502


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
    
