# Introduction to Software Systems S26 
## Course Project: Identity-Verified Multiplayer Arena

# INSCRUCTIONS FOR USE

## Database schemas and instructions to initialize

creating databse in mysql:-

create a user and databse in the mysql terminal, grant the created user all permissions to edit and access the database the current code supports these names

user="issprojectuser",
password="kalpdiddy",
database="students"

now create this table

CREATE TABLE users (
    uid VARCHAR(255) PRIMARY KEY,
    name VARCHAR(255),
    elo_rating INT DEFAULT 1200,
    is_online BOOLEAN DEFAULT FALSE
);

mongodb server needs to be running, no additional set up is required since the database is created by the code itself


Initialising:-

run scraper.py, this will initialise both databases, it can take upwards of 20 mins.

## Starting the server

First start the mysql and mongodb server through the terminal

Now run uv run backend.py, the uvicorn comand and websocket commands are handled by the websocket script

It will take around 4 mins for the cache to build, no logins will be possible during this time

when the cache is finished building, the website will begin normal operation

## Compromises made

One session per user:
A user cannot be logged in from two tabs or devices simultaneously. Attempting to log in while already online will return a failed response.

ELO is always updated on disconnect:
If a player disconnects mid-game (e.g. closes the tab or loses connection), it is treated as a forfeit. The opponent receives a win and ELO is updated accordingly in the database. There is no provision to reconnect to the game and continue playing.

Challenge system:
when a player has sent a challenge to another player, or both are playing a game, both players are blocked from sending and recieveing any more challeneges from other players, they will recieve an alert saying that the user is unavailable, when a user has sent a challenge to another user but that user then disconnects, there is no notification to the challenging user, he just has to cancel


Signing off, 
The Anti Social Network....