import mysql.connector

conn = mysql.connector.connect(
    host="localhost",
    user="pythonuser",
    password="babdi@6359",
    database="metadata"
)

print("Connected successfully!")


cursor = conn.cursor()

cursor.execute("""
CREATE TABLE users (
    uid VARCHAR(255) PRIMARY KEY,
    name VARCHAR(255),
    elo_rating INT DEFAULT 1200,
    is_online BOOLEAN DEFAULT FALSE
)
""")

print("Table created!")