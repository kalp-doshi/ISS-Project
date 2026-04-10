from pymongo import MongoClient
import csv

# connect to MongoDB
client = MongoClient("mongodb://localhost:27017/")
db = client["my_database"]
collection = db["profile_images"]

with open("batch_data.csv", "r", encoding="utf-8") as file:
    reader = csv.DictReader(file)

    for row in reader:
        uid = row["uid"]
        name = row["name"]
        website = row["website_url"]

        # ensure proper URL format
        if not website.startswith("http"):
            website = "https://" + website

        # construct image URL
        image_url = website + "/images/pfp.jpg"

        # insert or update (no duplicates)
        collection.update_one(
            {"uid": uid},
            {
                "$set": {
                    "uid": uid,
                    "name": name,
                    "website": website,
                    "image_url": image_url
                }
            },
            upsert=True
        )

        print("Inserted:", uid)

print("✅ Done inserting all records")