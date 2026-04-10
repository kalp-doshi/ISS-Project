import csv
import mysql.connector

conn = mysql.connector.connect(
    host="localhost",
    user="pythonuser",
    password="babdi@6359",
    database="metadata"
)

cursor = conn.cursor()
print("Table Connected")
#connected to database database

with open("batch_data.csv","r") as bd:
    reader = csv.DictReader(bd)

    for row in reader:
        uid = row['uid']
        name = row['name']
        website = row['website_url']

        print("INSERTED: ",uid,name,website)
        cursor.execute("INSERT INTO users (uid, name) VALUES (%s, %s)",(uid, name))
    conn.commit()

print("INSERTIONS SUCCESFUL")
