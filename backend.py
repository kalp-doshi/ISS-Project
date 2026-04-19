import base64
import logging
import mysql.connector
from mysql.connector import pooling
from pymongo import MongoClient
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import asyncio
import uuid
import json

from fastapi import WebSocket, WebSocketDisconnect

from utils.facial_recognition_module import find_closest_match
from utils.facial_recognition_module import build_encodings_cache

app = FastAPI()


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


mongo_client = MongoClient("mongodb://localhost:27017/")
mongo_db = mongo_client["game_db"]
mongo_collection = mongo_db["profile_images"]

db_config = {
    "host": "localhost",
    "user": "issprojectuser",
    "password": "kalpdiddy",
    "database": "students"
}
mysql_pool = mysql.connector.pooling.MySQLConnectionPool(
    pool_name="phase2_pool",
    pool_size=5,
    **db_config
)

class LoginRequest(BaseModel):
    image: str

processing_done = False
cache = None
db_images_dict = {}

sessions = {}

def update_sql(type, uid):
    conn = mysql_pool.get_connection()
    cursor = conn.cursor()
    if type == "online":
        cursor.execute("UPDATE users SET is_online = TRUE WHERE uid = %s", (uid,))
    if type == "offline":
        cursor.execute("UPDATE users SET is_online = FALSE WHERE uid = %s", (uid,))
    conn.commit()
    cursor.close()
    conn.close()


#websocket manager

class ConnectionManager:
    def __init__(self):
        self.active_connections = {}
    async def connect(self, uid: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[uid] = websocket
    def disconnect(self, uid: str):
        self.active_connections.pop(uid, None)
    async def broadcast_lobby(self):
        users = list(self.active_connections.keys())

        message = {
            "type": "lobby_update",
            "users": users
        }

        for ws in self.active_connections.values():
            await ws.send_json(message)
    async def send_to(self, uid: str, message: dict):
        if uid in self.active_connections:
            await self.active_connections[uid].send_json(message)

manager = ConnectionManager()

@app.websocket("/ws/lobby/{uid}")
async def lobby(websocket: WebSocket, uid: str):
    await manager.connect(uid, websocket)

    update_sql("online", uid)

    #broadcast updated lobby
    await manager.broadcast_lobby()

    try:
        while True:
            # keep connection alive
            data = await websocket.receive_text()
            message = json.loads(data)
            print(f"[MESSAGE FROM {uid}] {message}")
            if message["type"] == "user_logout":
                manager.disconnect(uid)
                update_sql("offline", uid)
                #broadcast updated lobby again
                await manager.broadcast_lobby()

            if message["type"] == "challenge":
                target_uid = message["to"]
                if target_uid not in manager.active_connections:
                    await websocket.send_json({
                        "type": "error",
                        "message": "User not online"
                    })
                    continue
                print(f"{uid} challenged {target_uid}")
                # send to target user
                await manager.send_to(target_uid, {
                    "type": "challenge_received",
                    "from": uid
                })

    except WebSocketDisconnect:
        #remove user
        manager.disconnect(uid)
        update_sql("offline", uid)
        #broadcast updated lobby again
        await manager.broadcast_lobby()

#caching of facial recognition on startup

@app.on_event("startup")
async def startup_event():
    global cache, processing_done, db_images_dict

    def build():
        global cache, processing_done, db_images_dict

        db_images_dict = {}
        for doc in mongo_collection.find({}, {"uid": 1, "image": 1}):
            if doc.get("image"):
                db_images_dict[doc["uid"]] = doc["image"]

        cache = build_encodings_cache(db_images_dict)

        processing_done = True

    asyncio.create_task(asyncio.to_thread(build))


#http login attempt code

@app.post("/login")
async def login(data: LoginRequest):

    global sessions

    try:
       
        if not processing_done:
            return {"status": "failed", "message": "Please wait, cache is building"}

        login_image_data = base64.b64decode(data.image)
      
        if not db_images_dict:
            return {"status": "failed", "message": "No player profiles found in MongoDB."}

        matched_uid = find_closest_match(login_image_data, cache)
        
        if not matched_uid:
            return {"status": "failed", "message": "Face not recognized."}

        conn = mysql_pool.get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
           
            cursor.execute("SELECT name, elo_rating, is_online FROM users WHERE uid = %s", (matched_uid,))
            player = cursor.fetchone()

            if not player:
                return {"status": "failed", "message": "Image matched, but UID not found in MySQL."}

            if player["is_online"]:
                return {"status": "failed", "message" : f"User {matched_uid} is already logged in"}

            cursor.execute(
                "UPDATE users SET is_online = TRUE WHERE uid = %s",
                (matched_uid,)
            )
            conn.commit()

            session_id = str(uuid.uuid4())
            sessions[session_id] = matched_uid

            return {
                "status": "success",
                "uid": matched_uid,
                "session_id": session_id,
                "name": player["name"],
                "elo_rating": player["elo_rating"],
                "message": f"Welcome back, {player['name']}!"
            }
        finally:
            cursor.close()
            conn.close()

    except Exception as e:
        logging.error(f"Login Error: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)