import csv
import requests
import pymysql

conn=pymysql.connect(
    host="localhost",
    user="root",
    password="Divyansh@07",
    database="students"
)
cursor=conn.cursor()
with open("batch_data.csv","r") as f:
    reader=csv.DictReader(f)
    for row in reader:
        uid=row["uid"]
        name=row["name"]
        base_url=row["website_url"]

        if not base_url.startswith("http"):
            base_url = "https://" + base_url

        image_url = base_url.rstrip("/") + "/images/pfp.jpg"

        try:
            response=requests.get(image_url,timeout=5)

            if response.status_code==200:
                image_data=response.content

                cursor.execute(
                    """
                    INSERT into users (uid,name)
                    VALUES(%s,%s)
                    ON DUPLICATE KEY UPDATE name=%s
                    """,
                    (uid,name,name)
                )
                print(f"Done: {uid}")
            else:
                print(f"Failed (status {response.status_code}): {uid}")
        except Exception as e:
             print(f"Error: {e}")

conn.commit()

cursor.close()
conn.close()
