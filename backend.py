import base64
import logging
import mysql.connector
from mysql.connector import pooling
from pymongo import MongoClient
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from utils.facial_recognition_module import find_closest_match

app = FastAPI()


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


mongo_client = MongoClient("mongodb://localhost:27017/")
mongo_db = mongo_client["players_db"]
mongo_collection = mongo_db["profile_images"]

db_config = {
    "host": "localhost",
    "user": "root",
    "password": "Divyansh@07",
    "database": "students"
}
mysql_pool = mysql.connector.pooling.MySQLConnectionPool(
    pool_name="phase2_pool",
    pool_size=5,
    **db_config
)

class LoginRequest(BaseModel):
    image: str

@app.post("/login")
async def login(data: LoginRequest):
    try:
       
        login_image_data = base64.b64decode(data.image)

  
        db_images_dict = {}
        for doc in mongo_collection.find({}, {"uid": 1, "image": 1}):
            if doc.get("image"):
                db_images_dict[doc["uid"]] = doc["image"]

        if not db_images_dict:
            return {"status": "failed", "message": "No player profiles found in MongoDB."}

      
        matched_uid = find_closest_match(login_image_data, db_images_dict)
        
        if not matched_uid:
            return {"status": "failed", "message": "Face not recognized."}

        conn = mysql_pool.get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
           
            cursor.execute("SELECT name, elo_rating FROM users WHERE uid = %s", (matched_uid,))
            player = cursor.fetchone()

            if not player:
                return {"status": "failed", "message": "Image matched, but UID not found in MySQL."}

            cursor.execute(
                "UPDATE users SET is_online = TRUE WHERE uid = %s",
                (matched_uid,)
            )
            conn.commit()

            return {
                "status": "success",
                "uid": matched_uid,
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