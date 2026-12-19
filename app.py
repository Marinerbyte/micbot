
from flask import Flask, request, jsonify, render_template_string
import requests
import os
import logging

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

LOGIN_URL = "https://api.howdies.app/api/login"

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
 margin:0;padding:18px;background:#090f1d;color:#fff;
 font-family:Arial,sans-serif
}
.panel{
 max-width:650px;margin:20px auto;padding:22px;
 background:#131f35;border:1px solid #304363;
 border-radius:18px
}
h1{margin:8px 0 5px}
.sub{color:#9caecc;font-size:13px}
label{display:block;margin:16px 0 7px;font-size:12px;color:#bdcbed}
input{
 width:100%;padding:13px;border-radius:9px;
 border:1px solid #35496b;background:#091426;color:white
}
button{
 padding:13px;border:0;border-radius:9px;
 background:#637cff;color:white;font-weight:bold;
 cursor:pointer
}
.actions{display:flex;gap:10px;margin-top:18px}
.actions button{flex:1}
#stop{background:#3a4b66}
#status{
 padding:12px;background:#091426;
 border-radius:9px;margin-top:15px;font-size:13px
}
#logs{
 background:#070c16;border:1px solid #263651;
 border-radius:10px;padding:12px;height:280px;
 overflow:auto;font:12px/1.7 monospace;
 overflow-wrap:anywhere
}
.log{border-bottom:1px solid #19253a;padding:3px}
.ok{color:#80e8a9}
.bad{color:#ff8d8d}
.warn{color:#ffd17b}
.head{display:flex;justify-content:space-between;align-items:center}
.head button{padding:8px;background:#344662}
</style>
</head>
<body>

<div class="panel">
 <div style="color:#91aaff;letter-spacing:3px;font-size:11px">
 HOWDIES • AUDIO
 </div>
 <h1>Bot Control</h1>
 <p class="sub">Connect your Howdies bot account.</p>

 <form id="form">
  <label>BOT ID</label>
  <input id="bot" required placeholder="Enter Bot ID">

  <label>PASSWORD</label>
  <input id="password" type="password" required placeholder="Enter Password">

  <label>ROOM NAME</label>
  <input id="room" required placeholder="Enter Room Name">

  <label>ROOM PASSWORD</label>
  <input id="roompass" type="password" placeholder="Optional">

  <div class="actions">
   <button id="connect">CONNECT BOT</button>
   <button id="stop" type="button" disabled>STOP</button>
  </div>
 </form>

 <div id="status">Disconnected</div>
</div>

<div class="panel">
 <div class="head">
  <b>LIVE LOGS</b>
  <div>
   <button id="copy" type="button">COPY</button>
   <button id="clear" type="button">CLEAR</button>
  </div>
 </div>
 <br>
 <div id="logs"></div>
</div>

<script>
const $=id=>document.getElementById(id);

let ws=null;
let roomId=null;
let generatedId=null;
let running=false;
let messages=[];
let logs=[];

function log(message,type=""){
 const time=new Date().toLocaleTimeString();
 const line="["+time+"] "+message;
 logs.push(line);

 const div=document.createElement("div");
 div.className="log "+type;
 div.textContent=line;

 $("logs").appendChild(div);
 $("logs").scrollTop=$("logs").scrollHeight;
}

function status(message){
 $("status").textContent=message;
}

function safe(obj){
 return JSON.stringify(obj,(key,value)=>{
  if(/password|token/i.test(key)) return "[HIDDEN]";
  return value;
 });
}

function findValue(obj,keys,depth=0){
 if(!obj || typeof obj!=="object" || depth>5) return null;

 for(const key of keys){
  if(obj[key]!==undefined && obj[key]!==null && obj[key]!==""){
   return obj[key];
  }
 }

 for(const value of Object.values(obj)){
  if(value && typeof value==="object"){
   const found=findValue(value,keys,depth+1);
   if(found!==null) return found;
  }
 }
 return null;
}

function send(payload){
 if(!ws || ws.readyState!==WebSocket.OPEN){
  throw Error("WebSocket is not connected");
 }
 ws.send(JSON.stringify(payload));
 log("SEND: "+safe(payload));
}

function waitMessage(test,timeout=12000){
 return new Promise((resolve,reject)=>{
  const start=Date.now();

  const timer=setInterval(()=>{
   const found=messages.find(test);

   if(found){
    clearInterval(timer);
    resolve(found);
   }else if(Date.now()-start>timeout){
    clearInterval(timer);
    reject(Error("Server response timeout"));
   }
  },100);
 });
}

function onMessage(event){
 let data;

 try{
  data=JSON.parse(event.data);
 }catch{
  log("Invalid JSON received","warn");
  return;
 }

 messages.push(data);
 log("RECEIVED: "+safe(data));
}

async function connectBot(event){
 event.preventDefault();

 if(running) return;

 running=true;
 messages=[];
 logs=[];
 $("logs").innerHTML="";
 $("connect").disabled=true;
 $("stop").disabled=false;

 const username=$("bot").value.trim();
 const password=$("password").value;
 const roomName=$("room").value.trim();
 const roomPassword=$("roompass").value;

 try{

  // STEP 1: TOKEN GENERATION

  status("Generating token...");
  log("STEP 1: Requesting fresh Howdies token");

  const response=await fetch("/api/token",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({username,password})
  });

  const auth=await response.json();

  log("Token API HTTP "+response.status+": "+safe(auth),
      response.ok?"ok":"bad");

  if(!response.ok){
   throw Error(auth.message || auth.error || "Token API rejected login");
  }

  const token=findValue(auth,[
   "token","accessToken","access_token","authToken","jwt"
  ]);

  generatedId=findValue(auth,[
   "generatedId","GeneratedID","userId","user_id","id"
  ]);

  if(!token){
   throw Error("Token field not found in API response");
  }

  log("Fresh token generated successfully","ok");

  // STEP 2: WEBSOCKET

  status("Connecting WebSocket...");
  log("STEP 2: Connecting with generated token");

  ws=new WebSocket(
   "wss://app.howdies.app/howdies?token="+encodeURIComponent(token)
  );

  await new Promise((resolve,reject)=>{
   const timeout=setTimeout(
    ()=>reject(Error("WebSocket connection timeout")),15000
   );

   ws.onopen=()=>{
    clearTimeout(timeout);
    resolve();
   };

   ws.onerror=()=>{
    clearTimeout(timeout);
    reject(Error("WebSocket connection failed"));
   };
  });

  log("WebSocket connected","ok");
  ws.onmessage=onMessage;

  ws.onclose=(event)=>{
   log("WebSocket closed: "+event.code+" "+event.reason,"warn");
   status("Disconnected");
   running=false;
   $("connect").disabled=false;
   $("stop").disabled=true;
  };

  // STEP 3: LOGIN PAYLOAD

  status("Sending login payload...");
  log("STEP 3: Sending WebSocket login");

  send({
   handler:"login",
   username:username,
   password:password
  });

  const loginResponse=await waitMessage(data=>{
   const s=JSON.stringify(data).toLowerCase();

   return (
    data.type==="login-success" ||
    data.type==="login_success" ||
    data.handler==="login" ||
    data.action==="login"
   ) && !/error|fail|invalid|unauthor/.test(s);

  });

  log("Login response received: "+safe(loginResponse),"ok");

  if(!generatedId){
   generatedId=findValue(loginResponse,[
    "generatedId","GeneratedID","userId","user_id","id"
   ]);
  }

  if(!generatedId){
   throw Error("GeneratedID missing in login response");
  }

  // EXACT ONE SECOND WAIT

  status("Login successful. Waiting 1 second...");
  log("Login successful. Waiting exactly 1 second");

  await new Promise(resolve=>setTimeout(resolve,1000));

  // STEP 4: JOIN CHATROOM

  status("Joining chatroom...");
  log("STEP 4: Sending room join payload");

  send({
   handler:"joinchatroom",
   id:String(generatedId),
   name:roomName,
   roomPassword:roomPassword
  });

  const roomResponse=await waitMessage(data=>{
   const s=JSON.stringify(data).toLowerCase();

   return (
    data.type==="chatroom-joined" ||
    data.type==="joinchatroom-success" ||
    data.handler==="joinchatroom" ||
    data.action==="joinchatroom"
   ) && !/error|fail|invalid|not found/.test(s);

  });

  log("Room response: "+safe(roomResponse),"ok");

  roomId=findValue(roomResponse,[
   "roomId","roomid","chatroomId","chatRoomId"
  ]);

  if(!roomId){
   throw Error("Room ID not found in room response");
  }

  log("Chatroom joined. Room ID: "+roomId,"ok");
  status("Chatroom joined. Room ID: "+roomId);

  // STEP 5: AUDIO ROOM SIGNALING JOIN

  status("Joining audio room...");
  log("STEP 5: Sending AudioRoom join");

  send({
   handler:"audioroom",
   action:"join",
   roomId:String(roomId)
  });

  log("AudioRoom join request sent","ok");
  log("Waiting for transport-created response");

  const transport=await waitMessage(data=>
   data.handler==="audioroom" &&
   data.type==="transport-created"
  ,15000);

  log("Audio transport response received","ok");

  status("Audio transport created. Media setup still required.");

  log("This version does not yet complete mediasoup microphone publishing","warn");

 }catch(error){

  log("ERROR: "+error.message,"bad");
  status("Failed: "+error.message);

  running=false;
  $("connect").disabled=false;
  $("stop").disabled=true;
 }
}

async function stopBot(){

 try{
  if(ws && ws.readyState===WebSocket.OPEN){
   if(roomId){
    send({
     handler:"audioroom",
     action:"leave",
     roomId:String(roomId)
    });
   }
   ws.close();
  }
 }catch(error){
  log("Stop error: "+error.message,"bad");
 }

 running=false;
 roomId=null;
 status("Disconnected");
 $("connect").disabled=false;
 $("stop").disabled=true;
 log("Bot stopped");
}

$("form").addEventListener("submit",connectBot);
$("stop").addEventListener("click",stopBot);

$("clear").onclick=()=>{
 $("logs").innerHTML="";
 logs=[];
};

$("copy").onclick=async()=>{
 try{
  await navigator.clipboard.writeText(logs.join("\n"));
  log("Logs copied","ok");
 }catch(error){
  log("Copy failed: "+error.message,"bad");
 }
};
</script>
</body>
</html>
"""

@app.get("/")
def home():
    return render_template_string(PAGE)


@app.post("/api/token")
def token():
    data = request.get_json(silent=True) or {}

    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    if not username or not password:
        return jsonify(message="Bot ID and password required"), 400

    try:
        response = requests.post(
            LOGIN_URL,
            json={
                "username": username,
                "password": password
            },
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json"
            },
            timeout=20
        )

        try:
            result = response.json()
        except ValueError:
            result = {
                "message": "Howdies returned non-JSON response",
                "response": response.text[:1000]
            }

        app.logger.info(
            "Howdies token API HTTP status: %s",
            response.status_code
        )

        return jsonify(result), response.status_code

    except requests.RequestException as error:
        app.logger.error(
            "Howdies API connection error: %s",
            type(error).__name__
        )

        return jsonify(
            message="Could not connect to Howdies API",
            error=type(error).__name__
        ), 502


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
    
