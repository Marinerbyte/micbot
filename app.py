
from flask import Flask, request, jsonify, render_template_string
import requests
import os
import threading

app = Flask(__name__)

HOWDIES_LOGIN = "https://api.howdies.app/api/login"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
MASTER_USER_ID = "9736507"

MEMORY = {}
MEMORY_LOCK = threading.Lock()

HTML = r"""
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Howdies Funny AI Bot</title>
<style>
body{background:#10131b;color:white;font-family:Arial;padding:18px}
.panel{max-width:520px;margin:auto;background:#1b2030;padding:20px;border-radius:15px}
h2{color:#65d6ff}
input,button{width:100%;box-sizing:border-box;padding:13px;margin:7px 0;border:0;border-radius:8px}
input{background:#292f40;color:white}
button{background:#168dcc;color:white;font-weight:bold}
.stop{background:#b94343}
.logs{background:#090c12;padding:12px;height:300px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;border-radius:8px}
.actions{display:flex;gap:8px}
.actions button{flex:1}
.note{color:#aeb8ca;font-size:12px;line-height:1.5}
</style>
</head>
<body>
<div class="panel">
<h2>HOWDIES • FUNNY AI</h2>
<p>Funny girl chat bot + AudioRoom</p>
<input id="username" placeholder="BOT ID">
<input id="password" type="password" placeholder="PASSWORD">
<input id="room" placeholder="ROOM NAME">
<input id="roomPassword" type="password" placeholder="ROOM PASSWORD">
<button onclick="connectBot()">CONNECT BOT</button>
<button class="stop" onclick="stopBot()">STOP BOT</button>
<p class="note">Add GROQ_API_KEY in Render Environment.</p>
<h3>Live Logs</h3>
<div class="actions">
<button onclick="copyLogs()">COPY</button>
<button onclick="clearLogs()">CLEAR</button>
</div>
<button onclick="downloadLogs()">DOWNLOAD LOGS</button>
<div id="logs" class="logs"></div>
</div>

<script>
let ws=null, active=false, generatedId=null, roomId=null;
let receivedMessages=[], replying=false, recentKeys=new Set();
let lastSentAt=0, savedLogs=[];

function log(message){
    const line="["+new Date().toLocaleTimeString()+"] "+message;
    savedLogs.push(line);
    const box=document.getElementById("logs");
    box.textContent+=line+"\n";
    box.scrollTop=box.scrollHeight;
}

function clearLogs(){
    savedLogs=[];
    document.getElementById("logs").textContent="";
}

function downloadLogs(){
    const blob=new Blob([savedLogs.join("\n")],{type:"text/plain"});
    const url=URL.createObjectURL(blob);
    const a=document.createElement("a");
    a.href=url;
    a.download="howdies-bot-logs.txt";
    a.click();
    URL.revokeObjectURL(url);
}

async function copyLogs(){
    try{
        await navigator.clipboard.writeText(savedLogs.join("\n"));
        log("Logs copied.");
    }catch(e){log("Copy failed.");}
}

function send(data){
    if(!ws || ws.readyState!==WebSocket.OPEN){
        log("WebSocket is not connected.");
        return false;
    }
    ws.send(JSON.stringify(data));

    const safe={...data};
    if(safe.password) safe.password="[HIDDEN]";
    log("SEND: "+JSON.stringify(safe));
    return true;
}

function waitForMessage(test,timeout=15000){
    return new Promise((resolve,reject)=>{
        const start=Date.now();
        const timer=setInterval(()=>{
            const index=receivedMessages.findIndex(test);
            if(index>=0){
                const msg=receivedMessages.splice(index,1)[0];
                clearInterval(timer);
                resolve(msg);
            }else if(Date.now()-start>timeout){
                clearInterval(timer);
                reject(new Error("Server response timeout"));
            }
        },100);
    });
}

function openSocket(token){
    return new Promise((resolve,reject)=>{
        let settled=false;

        function finish(error){
            if(settled) return;
            settled=true;
            clearTimeout(timer);
            if(error) reject(error);
            else resolve();
        }

        const url="wss://app.howdies.app/howdies?token="+encodeURIComponent(token);
        log("Opening Howdies WebSocket...");

        try{
            ws=new WebSocket(url);
        }catch(e){
            finish(new Error("WebSocket creation failed: "+e.message));
            return;
        }

        const timer=setTimeout(()=>{
            log("WebSocket did not open within 30 seconds.");
            try{ws.close();}catch(e){}
            finish(new Error("WebSocket connection timeout"));
        },30000);

        ws.onopen=()=>{
            log("WebSocket connected successfully.");
            finish();
        };

        ws.onmessage=event=>{
            let data;
            try{data=JSON.parse(event.data);}
            catch(e){
                log("Received non-JSON message.");
                return;
            }

            receivedMessages.push(data);
            log("RECEIVED: "+JSON.stringify(data));
            handleIncoming(data);
        };

        ws.onerror=()=>{
            log("WebSocket error event received.");
            finish(new Error("WebSocket handshake failed. Check Howdies connection."));
        };

        ws.onclose=event=>{
            log("WebSocket closed. Code: "+event.code+
                " Reason: "+(event.reason||"No reason provided"));
            if(!settled){
                finish(new Error("WebSocket closed before connecting. Code: "+event.code));
            }
            active=false;
        };
    });
}

function extractChat(data){
    if(data.handler!=="chatroommessage") return null;

    return {
        text:String(data.text||"").trim(),
        senderId:String(data.userid||""),
        senderName:String(data.username||"friend"),
        messageId:String(data.id||"")
    };
}

async function handleIncoming(data){
    if(!active || !roomId || replying) return;

    const m=extractChat(data);
    if(!m || !m.text || m.text.length>1500) return;

    if(m.senderId===String(generatedId)) return;

    const botName=document.getElementById("username").value.trim();
    if(m.senderName.toLowerCase()===botName.toLowerCase()) return;

    const isMaster=m.senderId===MASTER_USER_ID;
    const isMentioned=botName &&
        m.text.toLowerCase().includes(botName.toLowerCase());

    if(!isMaster && !isMentioned) return;

    const key=m.messageId || [m.senderId,m.senderName,m.text].join("|");
    if(recentKeys.has(key)) return;
    recentKeys.add(key);

    if(recentKeys.size>300) recentKeys.clear();

    if(Date.now()-lastSentAt<1800) return;

    replying=true;

    try{
        log("CHAT: "+m.senderName+": "+m.text);

        const response=await fetch("/api/ai-reply",{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify({
                roomId:String(roomId),
                senderId:m.senderId||"unknown",
                senderName:m.senderName,
                text:m.text
            })
        });

        const result=await response.json();
        if(!response.ok || !result.reply)
            throw new Error(result.error||"AI reply failed");

        if(!active) return;

        const reply=String(result.reply).trim().slice(0,500);
        if(!reply) return;

        const sent=send({
            handler:"chatroommessage",
            id:String(generatedId),
            type:"text",
            roomid:String(roomId),
            text:reply,
            url:"",
            length:String(reply.length)
        });

        if(sent){
            lastSentAt=Date.now();
            log("AI: "+reply);
        }
    }catch(e){
        log("AI ERROR: "+e.message);
    }finally{
        replying=false;
    }
}

async function connectBot(){
    if(active){
        log("Bot is already running.");
        return;
    }

    const username=document.getElementById("username").value.trim();
    const password=document.getElementById("password").value;
    const room=document.getElementById("room").value.trim();
    const roomPassword=document.getElementById("roomPassword").value;

    if(!username || !password || !room){
        log("Enter Bot ID, password and room name.");
        return;
    }

    active=true;
    receivedMessages=[];
    roomId=null;
    generatedId=null;
    recentKeys=new Set();

    try{
        log("STEP 1: Requesting Howdies token.");

        const response=await fetch("/api/token",{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify({username,password})
        });

        const result=await response.json();

        if(!response.ok || Number(result.error)!==0 || !result.token){
            throw new Error(result.message||"Token generation failed.");
        }

        const token=result.token;
        generatedId=result.id;

        log("Token generated. Account ID: "+generatedId);

        log("STEP 2: Connecting WebSocket.");
        await openSocket(token);

        log("STEP 3: Sending Howdies login.");
        send({
            handler:"login",
            username:username,
            password:password
        });

        const login=await waitForMessage(m=>m.handler==="login");
        log("Login response: "+JSON.stringify(login));

        if(String(login.status).toLowerCase()!=="success"){
            throw new Error("Howdies login was not successful.");
        }

        log("Login successful. Waiting 1 second.");
        await new Promise(resolve=>setTimeout(resolve,1000));

        log("STEP 4: Joining chatroom.");
        send({
            handler:"joinchatroom",
            id:String(generatedId),
            name:room,
            roomPassword:roomPassword
        });

        const joined=await waitForMessage(m=>m.handler==="joinchatroom");
        log("Chatroom response: "+JSON.stringify(joined));

        roomId=joined.roomid||joined.roomId||joined.id||
            (joined.data&&(joined.data.roomid||joined.data.roomId));

        if(!roomId) throw new Error("Room ID not found in join response.");

        log("Chatroom joined. Room ID: "+roomId);

        log("STEP 5: Joining AudioRoom.");
        send({
            handler:"audioroom",
            action:"join",
            roomId:String(roomId)
        });

        log("AudioRoom request sent. AI chat is ready.");

    }catch(e){
        log("ERROR: "+e.message);
        active=false;
        if(ws && ws.readyState===WebSocket.OPEN) ws.close();
    }
}

function stopBot(){
    active=false;
    replying=false;

    if(ws && ws.readyState===WebSocket.OPEN){
        if(roomId){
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
    data=request.get_json(silent=True) or {}
    username=data.get("username","")
    password=data.get("password","")

    if not username or not password:
        return jsonify({"error":1,"message":"Username and password required"}),400

    try:
        response=requests.post(
            HOWDIES_LOGIN,
            json={"username":username,"password":password},
            timeout=25
        )

        try:
            result=response.json()
        except ValueError:
            return jsonify({
                "error":1,
                "message":"Invalid JSON from Howdies API"
            }),502

        if response.status_code!=200:
            return jsonify({
                "error":1,
                "message":"Howdies API HTTP "+str(response.status_code)
            }),502

        return jsonify(result),200

    except requests.RequestException as e:
        return jsonify({"error":str(e)}),502


@app.route("/api/ai-reply", methods=["POST"])
def ai_reply():
    api_key=os.environ.get("GROQ_API_KEY","").strip()

    if not api_key:
        return jsonify({
            "error":"GROQ_API_KEY is missing in Render Environment"
        }),503

    data=request.get_json(silent=True) or {}

    text_in=str(data.get("text","")).strip()
    room_id=str(data.get("roomId","room"))
    sender_id=str(data.get("senderId","unknown"))
    sender_name=str(data.get("senderName","friend"))[:80]

    if not text_in:
        return jsonify({"error":"Empty message"}),400

    text_in=text_in[:1500]
    memory_key=room_id+":"+sender_id

    system_prompt=(
        "You are a funny, witty, playful girl chatting in a public Howdies room. "
        "Your name is the Howdies username used to log in. "
        "Your master is Yasin, Howdies user ID 9736507. Treat him respectfully. "
        "Sound natural and human, not like an assistant. "
        "Reply in the same language and style as the latest message. "
        "Understand Hinglish, Hindi, Urdu, English, Arabic, Somali and other languages. "
        "Keep replies short, usually one sentence and ideally under 18 words. "
        "Use clever teasing, light jokes and friendly comebacks. "
        "Light flirting is okay only when clearly invited. "
        "Never be pushy, explicit or overly romantic. "
        "Do not claim to be a real human. Avoid repeating catchphrases. "
        "Answer the actual message without explanations or quotation marks."
    )

    with MEMORY_LOCK:
        history=MEMORY.get(memory_key,[])[:]
    
    messages=[
        {"role":"system","content":system_prompt}
    ]+history[-10:]+[
        {"role":"user","content":f"{sender_name}: {text_in}"}
    ]

    try:
        response=requests.post(
            GROQ_URL,
            headers={
                "Authorization":"Bearer "+api_key,
                "Content-Type":"application/json"
            },
            json={
                "model":GROQ_MODEL,
                "messages":messages,
                "temperature":0.85,
                "max_tokens":90
            },
            timeout=40
        )

        if response.status_code!=200:
            try:
                detail=response.json().get("error",{}).get(
                    "message",response.text[:300]
                )
            except Exception:
                detail=response.text[:300]

            return jsonify({"error":"Groq API: "+str(detail)}),502

        result=response.json()
        reply=result["choices"][0]["message"]["content"].strip()

        if not reply:
            return jsonify({"error":"Groq returned an empty reply"}),502

        with MEMORY_LOCK:
            updated=MEMORY.get(memory_key,[])
            updated.extend([
                {"role":"user","content":f"{sender_name}: {text_in}"},
                {"role":"assistant","content":reply}
            ])
            MEMORY[memory_key]=updated[-10:]

        return jsonify({"reply":reply})

    except requests.RequestException as e:
        return jsonify({"error":"Groq connection failed: "+str(e)}),502
    except (KeyError,IndexError,TypeError,ValueError):
        return jsonify({"error":"Unexpected Groq response"}),502


if __name__=="__main__":
    port=int(os.environ.get("PORT",5000))
    app.run(host="0.0.0.0",port=port)
