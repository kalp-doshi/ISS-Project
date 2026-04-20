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

rooms = {}
player_room = {}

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
    print(f"[SQL UPDATE] {type} -> {uid}")

def update_elo(uid1, uid2, result):
    conn = mysql_pool.get_connection()
    cursor = conn.cursor(dictionary=True)

    # get ratings
    cursor.execute("SELECT uid, elo_rating FROM users WHERE uid IN (%s, %s)", (uid1, uid2))
    rows = cursor.fetchall()

    r = {row["uid"]: row["elo_rating"] for row in rows}

    R1 = r[uid1]
    R2 = r[uid2]

    # expected scores
    E1 = 1 / (1 + 10 ** ((R2 - R1) / 400))
    E2 = 1 / (1 + 10 ** ((R1 - R2) / 400))

    # actual scores
    if result == "draw":
        S1, S2 = 0.5, 0.5
    elif result == uid1:
        S1, S2 = 1, 0
    else:
        S1, S2 = 0, 1

    K = 32

    new_R1 = int(R1 + K * (S1 - E1))
    new_R2 = int(R2 + K * (S2 - E2))

    # update DB
    cursor.execute("UPDATE users SET elo_rating = %s WHERE uid = %s", (new_R1, uid1))
    cursor.execute("UPDATE users SET elo_rating = %s WHERE uid = %s", (new_R2, uid2))

    conn.commit()
    cursor.close()
    conn.close()

    return new_R1, new_R2

def check_winner(board):
    wins = [
        [0,1,2], [3,4,5], [6,7,8],  
        [0,3,6], [1,4,7], [2,5,8],  
        [0,4,8], [2,4,6]           
    ]

    for a,b,c in wins:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]

    if "" not in board:
        return "draw"

    return None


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

        #get the users entire metadata
        conn = mysql_pool.get_connection()
        cursor = conn.cursor(dictionary=True)

        names = []
        elos = []


        for u in users:
            cursor.execute("SELECT name, elo_rating, is_online FROM users WHERE uid = %s", (u,))
            p = cursor.fetchone()
            names.append(p["name"])
            elos.append(p["elo_rating"])
        
        cursor.close()
        conn.close()

        message = {
            "type": "lobby_update",
            "users": users,
            "names": names,
            "elo": elos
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
                if uid in player_room:
                    room_id = player_room[uid]
                    room = rooms.get(room_id)

                    if room:
                        players = room["players"]
                        other = [p for p in players if p != uid][0]

                        #send forfeit win
                        await manager.send_to(other, {
                            "type": "opponent_quit",
                            "result": "forfeit"
                        })
                        r1,r2 = update_elo(other, uid, other)
                        await manager.send_to(uid, {
                            "type": "elo_update",
                            "new_rating": r2,
                            "opp_rating": r1
                        })
                        await manager.send_to(other, {
                            "type": "elo_update",
                            "new_rating": r1,
                            "opp_rating": r2
                        })
                        # cleanup
                        del rooms[room_id]
                        del player_room[uid]
                        del player_room[other]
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
            if message["type"] == "challenge_cancelled":
                target_uid = message["to"]
                await manager.send_to(target_uid,{
                    "type": "challenge_take_back",
                    "from": uid
                })
            if message["type"] == "challenge_response":
                target_uid = message["to"]
                accepted = message["accepted"]

                if accepted:
                    room_id = str(uuid.uuid4())

                    rooms[room_id] = {
                        "players": [uid, target_uid],
                        "board": [""] * 9,
                        "turn": uid
                    }

                    player_room[uid] = room_id
                    player_room[target_uid] = room_id

                    conn = mysql_pool.get_connection()
                    cursor = conn.cursor(dictionary=True)

                    names = []
                    elos = []


                    for u in rooms[room_id]["players"]:
                        cursor.execute("SELECT name, elo_rating, is_online FROM users WHERE uid = %s", (u,))
                        p = cursor.fetchone()
                        names.append(p["name"])
                        elos.append(p["elo_rating"])

                    cursor.close()
                    conn.close()

                    # notify BOTH users
                    await manager.send_to(target_uid, {
                        "type": "match_start",
                        "room_id": room_id,
                        "oppuid": uid,
                        "oppname": names[0],
                        "oppelo_rating": elos[0],
                        "starter": rooms[room_id]["turn"]
                    })

                    await websocket.send_json({
                        "type": "match_start",
                        "room_id": room_id,
                        "oppuid": target_uid,
                        "oppname": names[1],
                        "oppelo_rating": elos[1],
                        "starter": rooms[room_id]["turn"]
                    })
                else:
                    await manager.send_to(target_uid, {
                        "type": "challenge_result",
                        "from": uid,
                        "accepted": accepted,
                        "message": message["message"]
                    })


            if message["type"] == "move":
                room_id = message["room_id"]
                cell_id = message["cell"]

                if room_id not in rooms:
                    continue

                room = rooms[room_id]

                if uid not in room["players"]:
                    continue
                if room["turn"] != uid:
                    continue
                if not (0 <= cell_id <= 8):
                    continue
                if room["board"][cell_id] != "":
                    continue
                
                player_index = room["players"].index(uid)
                symbol = "X" if player_index == 0 else "O"

                room["board"][cell_id] = symbol

                result = check_winner(room["board"])

                if result is None:
                    # switch turn
                    other = [p for p in room["players"] if p != uid][0]
                    room["turn"] = other
                else:
                    room["turn"] = None
                    room["result"] = result

                for player in room["players"]:
                    await manager.send_to(player, {
                        "type": "board_update",
                        "board": room["board"],
                        "turn": room["turn"],
                        "result": result
                    })
                
                print(f"BOARD UPDATE:")
                print(f"BOARD STATE:{room["board"]}")
                print(f"BOARD TURN:{room["turn"]}")
                print(f"BOARD RESULT:{result}")

                if result is not None:
                    players = room["players"]

                    if result == "draw":
                        r1,r2 = update_elo(players[0], players[1], "draw")
                        await manager.send_to(players[0], {
                            "type": "elo_update",
                            "new_rating": r1,
                            "opp_rating": r2
                        })
                        await manager.send_to(players[1], {
                            "type": "elo_update",
                            "new_rating": r2,
                            "opp_rating": r1
                        })
                    
                    else:
                        winner_uid = players[0] if result == "X" else players[1]
                        r1,r2 = update_elo(players[0], players[1], winner_uid)
                        await manager.send_to(players[0], {
                            "type": "elo_update",
                            "new_rating": r1,
                            "opp_rating": r2
                        })
                        await manager.send_to(players[1], {
                            "type": "elo_update",
                            "new_rating": r2,
                            "opp_rating": r1
                        })

                    await manager.broadcast_lobby()
                    del rooms[room_id]
                    del player_room[players[0]]
                    del player_room[players[1]]
            
            if message["type"] == "quit_game":
                print(f"[QUIT_GAME] uid={uid}")
                print(f"[QUIT_GAME] player_room={player_room}")
                print(f"[QUIT_GAME] rooms={list(rooms.keys())}")
                if uid in player_room:
                    room_id = player_room[uid]
                    room = rooms.get(room_id)
                    print(f"[QUIT_GAME] room_id={room_id}, room found={room is not None}")

                    if room:
                        players = room["players"]
                        other = [p for p in players if p != uid][0]
                        print(f"[QUIT_GAME] other={other}, other in active_connections={other in manager.active_connections}")

                        #send forfeit win
                        await manager.send_to(other, {
                            "type": "opponent_quit",
                            "result": "forfeit"
                        })
                        r1,r2 = update_elo(other, uid, other)
                        await manager.send_to(other, {
                            "type": "elo_update",
                            "new_rating": r1,
                            "opp_rating": r2
                        })
                        await manager.send_to(uid, {
                            "type": "elo_update",
                            "new_rating": r2,
                            "opp_rating": r1
                        })
                        # cleanup
                        del rooms[room_id]
                        del player_room[uid]
                        del player_room[other]
                        await manager.broadcast_lobby()
                    else:
                        print(f"[QUIT_GAME] uid not in player_room, bailing")


    except WebSocketDisconnect:
        #remove user
        print(f"[DISCONNECTED] {uid}")
    finally:
        manager.disconnect(uid)
        update_sql("offline", uid)
        if uid in player_room:
            room_id = player_room[uid]
            room = rooms.get(room_id)

            if room:
                players = room["players"]
                other = [p for p in players if p != uid][0]

                #send forfeit win
                await manager.send_to(other, {
                    "type": "opponent_quit",
                    "result": "forfeit"
                })
                r1,r2 = update_elo(other, uid, other)
                await manager.send_to(other, {
                    "type": "elo_update",
                    "new_rating": r1,
                    "opp_rating": r2
                })
                # cleanup
                del rooms[room_id]
                del player_room[uid]
                del player_room[other]
        await manager.broadcast_lobby()

#caching of facial recognition on startup

@app.on_event("startup")
async def startup_event():
    conn = mysql_pool.get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET is_online = FALSE;")
    conn.commit()
    cursor.close()
    conn.close()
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

#debugging code
#i = 0
#sample_uids = ["2025101088", "2025101153", "2025101152", "2025101158", "2025101148"]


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

        #global i
        #matched_uid = sample_uids[i]
        #i += 1
        #if i == 5:
        #    i = 0
        
        conn = mysql_pool.get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
           
            cursor.execute("SELECT name, elo_rating, is_online FROM users WHERE uid = %s", (matched_uid,))
            player = cursor.fetchone()

            if not player:
                return {"status": "failed", "message": "Image matched, but UID not found in MySQL."}

            if player["is_online"]:
                return {"status": "failed", "message": "User is already logged in from another session"}

            cursor.execute(
                "UPDATE users SET is_online = TRUE WHERE uid = %s",
                (matched_uid,)
            )
            conn.commit()
            print(f"[SQL UPDATE] online -> {matched_uid}")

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


#upload leaderboard
@app.get("/leaderboard")
def leaderboard():
    conn = mysql_pool.get_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT uid, name, elo_rating FROM users ORDER BY elo_rating DESC")
    players = cursor.fetchall()

    cursor.close()
    conn.close()

    return players

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)