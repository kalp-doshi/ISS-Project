from pymongo import MongoClient
from datetime import datetime, timezone
import csv
import requests

# MongoDB setup
mongo_client = MongoClient("mongodb://localhost:27017/")
mongo_db = mongo_client["game_db"]
collection = mongo_db["profile_images"]

# Your friend's function (slightly improved with print)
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
        print(f"✅ Inserted/Updated: {uid}")

    except Exception as e:
        print(f"❌ MongoDB error for {uid}: {e}")


# Read CSV and process
with open("batch_data.csv", "r", encoding="utf-8") as file:
    reader = csv.DictReader(file)

    for row in reader:
        uid = row["uid"]
        website = row["website_url"]

        # fix URL
        if not website.startswith("http"):
            website = "https://" + website

        image_url = website + "/images/pfp.jpg"

        try:
            res = requests.get(image_url, timeout=5)

            if res.status_code == 200 and "image" in res.headers.get("Content-Type", ""):
                image_data = res.content
                content_type = res.headers.get("Content-Type")
                print(f"✅ Image fetched: {uid}")
            else:
                image_data = None
                content_type = None
                print(f"❌ Not an image: {uid}")

        except Exception as e:
            print(f"⚠️ Error fetching {uid}: {e}")
            image_data = None
            content_type = None

        # store in MongoDB
        upsert_mongo(uid, image_data, content_type)

print("🚀 Done processing all records")