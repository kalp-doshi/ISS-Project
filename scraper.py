import csv
import requests
import pymysql
from pymongo import MongoClient
from datetime import datetime, timezone

#connectinng to mysql

conn=pymysql.connect(
    host="localhost",
    user="issprojectuser",
    password="kalpdiddy",
    database="students"
)
cursor=conn.cursor()

#connecting to mongodb

mongo_client = MongoClient("mongodb://localhost:27017/")
mongo_db = mongo_client["game_db"]
collection = mongo_db["profile_images"]

#mongo db upsert function

def upsert_mongo(uid, image_data, content_type):
    try:
        collection.update_one(
            {"uid": uid},
            {
                "$set": {
                    "uid": uid,
                    "image": image_data,
                    "content_type": content_type,
                    "updated_at": datetime.now(timezone.utc)
                }
            },
            upsert=True
        )
        print(f" Inserted/Updated: {uid}")

    except Exception as e:
        print(f" MongoDB error for {uid}: {e}")

#reading csv file

with open("batch_data.csv","r",encoding="utf-8") as f:
    reader=csv.DictReader(f)
    for row in reader:
        uid=row["uid"]
        name=row["name"]
        base_url=row["website_url"]

        if not base_url.startswith("http"):
            base_url = "https://" + base_url

        image_url = base_url.rstrip("/") + "/images/pfp.jpg"

        try:
            res = requests.get(image_url, timeout=5)

            if res.status_code == 200 and "image" in res.headers.get("Content-Type", ""):
                
                #inserting into mysql
                cursor.execute(
                    """
                    INSERT into users (uid,name)
                    VALUES(%s,%s)
                    ON DUPLICATE KEY UPDATE name=%s
                    """,
                    (uid,name,name)
                )

                image_data = res.content
                content_type = res.headers.get("Content-Type")
                print(f" Image fetched: {uid}")

                upsert_mongo(uid, image_data, content_type)
                print(f"Done: {uid}")

        except Exception as e:
            print(f" Error fetching {uid}: {e}")
            

conn.commit()

cursor.close()
conn.close()
mongo_client.close()
