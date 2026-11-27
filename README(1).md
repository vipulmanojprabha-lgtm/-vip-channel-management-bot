# VIP Channel Management Bot

A Telegram bot with admin-controlled join-request welcome messages, leave messages,
inline Panel/Register/Contact buttons, editable channel settings, and a Render `/health` endpoint.

## Files

- `main.py` - complete bot in one Python file
- `requirements.txt` - Python dependencies
- `.env.example` - environment variable example (never put a real token here)
- `.gitignore` - prevents secrets and local database files from being committed

## 1. Create the Telegram bot

1. Open `@BotFather` in Telegram and create a bot.
2. Copy its token.
3. Keep the token private.

## 2. Upload to GitHub

Upload all four files to the root of a new GitHub repository.
Do not upload a real `.env` file or your real bot token.

## 3. Create a Render Web Service

- New + -> Web Service
- Connect your GitHub repository
- Runtime: Python
- Build Command: `pip install -r requirements.txt`
- Start Command: `python main.py`

Add these Render Environment Variables:

- `BOT_TOKEN` = your BotFather token
- `OWNER_ID` = your numeric Telegram user ID (default in this project: `6054005253`)
- `DATABASE_PATH` = `bot_data.sqlite3`

Render supplies `PORT` automatically. Do not manually set it unless required.

## 4. Set up the bot in Telegram

1. Open your bot and press `/start` as the owner.
2. Send `/settings`.
3. Set Main Channel ID first. For a public channel use `@channelusername`.
   For a private channel, use its numeric ID such as `-1001234567890`.
4. Set Welcome Message, Leave Message, Panel Link, Register Link, and Contact Link.
5. Optionally edit the inline button names.

Message placeholders:
- `{first_name}`
- `{username}`
- `{user_id}`

## 5. Add bot to your channel

Make the bot an administrator in the target channel.
It needs permission to invite users / manage invite links to receive join requests.
It must be an administrator to receive channel member status updates.
In BotFather, ensure group privacy is not relevant; these are channel updates.

For join requests, use an invite link that has join requests enabled.
The bot must be an administrator in that channel.

## Important Telegram DM limitation

Telegram bots cannot start a private conversation with a user.
A user must open the bot and press `/start` before the bot can DM them.
Therefore, if a person submits a channel join request but has never started the bot,
the welcome DM cannot be delivered. Likewise, the leave DM cannot be delivered to
a person who has not started the bot or has blocked the bot.

## Render health check

The app responds at:
- `/`
- `/health`

After deployment, your Render service URL should return JSON similar to:
`{"status":"ok","service":"VIP Channel Management Bot"}`

Use `https://YOUR-SERVICE.onrender.com/health` for an UptimeRobot HTTP(s) monitor.

## Database persistence warning

On Render free web services, the local filesystem is ephemeral. SQLite settings can
be lost after a restart/redeploy. For persistent SQLite storage, attach a Render
Persistent Disk (paid plans/features may apply), mount it at `/var/data`, and set:

`DATABASE_PATH=/var/data/bot_data.sqlite3`

## Admin commands

- `/start`
- `/settings`
- `/id`
- `/addadmin USER_ID`
- `/deladmin USER_ID`
- `/admins`
- `/cancel`
